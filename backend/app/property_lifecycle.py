"""Property transitions share application locking and one commit per listing."""
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from . import models, property_policy as policy, schemas
from .core.database import get_db
from .dependencies import authenticate, oauth2_scheme
from .routers.notifications import deliver_notification, stage_notification

Status = models.PropertyStatus
EDIT_TARGET = {
    Status.DRAFT: Status.DRAFT,
    Status.REJECTED: Status.DRAFT,
    Status.EXPIRED: Status.DRAFT,
    Status.PUBLISHED: Status.PENDING_REVIEW,
    # The editor saves fields and images in separate requests. Keep both hidden.
    Status.PENDING_REVIEW: Status.PENDING_REVIEW,
}


def lock_for_write(db, property_id, actor_id, token, role, version):
    actor = (db.query(models.User).filter_by(id=actor_id).populate_existing()
             .with_for_update(read=True).one_or_none())
    listing = policy.lock_property(db, property_id)
    if actor is None or authenticate(token, db).id != actor_id or actor.role != role:
        raise HTTPException(403, "Access denied")
    if role == models.UserRole.LANDLORD and listing.landlord_id != actor_id:
        raise HTTPException(403, "Only the listing owner can manage this property")
    if version is not None and listing.version != version:
        raise HTTPException(409, "Listing changed. Refresh before continuing.")
    policy.require_clear_inventory(db, property_id)
    return listing


def owner_write(property_id: int, version: int | None = Query(None, ge=1),
                db: Session = Depends(get_db), owner: models.User = Depends(policy.landlord),
                token: str = Depends(oauth2_scheme)):
    return lock_for_write(db, property_id, owner.id, token, models.UserRole.LANDLORD, version)


def check_editable(listing):
    if listing.status not in EDIT_TARGET:
        raise HTTPException(400, "This listing cannot be edited")


def notify_admins(db, listing):
    admins = db.query(models.User.id).filter_by(role=models.UserRole.ADMIN).order_by(models.User.id)
    return [stage_notification(db, uid, "PROPERTY_REVIEW",
                               f"Listing #{listing.id} was submitted for review.", listing.id)
            for uid, in admins]


def material_edit(db, listing):
    """Called once per actual change, including an entire batch of images."""
    check_editable(listing)
    previous = listing.status
    listing.status = EDIT_TARGET[previous]
    # Image-only edits must also write the parent and increment its version.
    listing.updated_at = datetime.utcnow()
    notices = []
    if previous == Status.PUBLISHED:
        notices.extend(notify_admins(db, listing))

    app = models.RentalApplication
    pending = (db.query(app).filter_by(property_id=listing.id, status=models.ApplicationStatus.PENDING)
               .order_by(app.id).with_for_update().all())
    now = datetime.now(timezone.utc)
    for row in pending:
        row.status = models.ApplicationStatus.REJECTED
        row.decision_reason = "PROPERTY_TERMS_CHANGED"
        row.decided_at = now
        notices.append(stage_notification(
            db, row.tenant_id, "APPLICATION_STATUS",
            f"Your application for property #{listing.id} was rejected because the listing changed. "
            "You may apply again when it is available.", listing.id))
    return notices


def commit_change(db, listing, notices, tasks):
    db.flush()
    result = policy.managed_view(listing)
    deliveries = [(n.user_id, schemas.NotificationResponse.model_validate(n).model_dump(mode="json"))
                  for n in notices]
    db.commit()
    for uid, payload in deliveries:
        tasks.add_task(deliver_notification, uid, payload)
    return result


def submit(db, listing, tasks):
    if listing.status != Status.DRAFT:
        raise HTTPException(400, "Only drafts can be submitted for review")
    listing.status = Status.PENDING_REVIEW
    return commit_change(db, listing, notify_admins(db, listing), tasks)


def moderate(db, listing, decision, tasks):
    if listing.status != Status.PENDING_REVIEW:
        raise HTTPException(400, "Only pending listings can be moderated")
    if decision == Status.PUBLISHED:
        listing.published_at = datetime.utcnow()
        listing.expires_at = listing.published_at + timedelta(days=30)
        kind = "PROPERTY_APPROVED"
        message = f"Listing #{listing.id} was approved for 30 days."
    elif decision == Status.REJECTED:
        kind = "PROPERTY_REJECTED"
        message = f"Listing #{listing.id} was rejected. Correct it and resubmit for review."
    else:
        raise HTTPException(400, "Invalid moderation decision")
    listing.status = decision
    notice = stage_notification(db, listing.landlord_id, kind, message, listing.id)
    return commit_change(db, listing, [notice], tasks)


def renew(db, listing, tasks):
    if listing.status not in (Status.PUBLISHED, Status.EXPIRED):
        raise HTTPException(400, "Only published or expired properties can be renewed")
    listing.status = Status.PUBLISHED
    listing.expires_at = datetime.utcnow() + timedelta(days=30)
    notice = stage_notification(db, listing.landlord_id, "PROPERTY_RENEWED",
                                f"Listing #{listing.id} was renewed for 30 days.", listing.id)
    return commit_change(db, listing, [notice], tasks)


def expire_locked(db, property_id):
    """Run inside a transaction for one candidate. The scan may already be stale."""
    try:
        listing = policy.lock_property(db, property_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return None
        raise
    if (listing.status != Status.PUBLISHED or listing.expires_at is None
            or listing.expires_at > datetime.utcnow() or listing.landlord_id is None):
        return None
    if not policy.lock_inventory(db, property_id):
        return None
    listing.status = Status.EXPIRED
    notice = stage_notification(db, listing.landlord_id, "PROPERTY_EXPIRED",
                                f"Listing #{property_id} expired. You may renew it.", property_id)
    db.flush()
    return notice.user_id, schemas.NotificationResponse.model_validate(notice).model_dump(mode="json")
