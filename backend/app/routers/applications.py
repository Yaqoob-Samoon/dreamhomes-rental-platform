"""Application commands serialize on the property and publish only committed events."""
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas, property_policy as policy
from ..core.database import get_db
from ..core.email import send_email_sync
from ..dependencies import authenticate, get_current_user, oauth2_scheme
from .notifications import deliver_notification, stage_notification

router = APIRouter()
Application = models.RentalApplication
Status = models.ApplicationStatus
KARACHI = ZoneInfo("Asia/Karachi")


def today():
    return datetime.now(KARACHI).date()


@contextmanager
def command(db, resource="Application"):
    # Authentication already opened this request's transaction.
    try:
        yield
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"{resource} conflicts with current records") from None
    except DBAPIError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) in {"40001", "40P01", "55P03"}:
            raise HTTPException(503, f"Please retry the {resource.lower()} request") from None
        raise
    except Exception:
        db.rollback()
        raise


def lock_participants(db, token, actor, tenant_id, owner_id, property_id):
    users = (db.query(models.User).filter(models.User.id.in_([tenant_id, owner_id]))
             .order_by(models.User.id).populate_existing().with_for_update(read=True).all())
    listing = policy.lock_property(db, property_id)
    # Re-read the session version after waiting for locks, including a concurrent reset.
    current = authenticate(token, db)
    if current.id != actor.id or listing.landlord_id != owner_id:
        raise HTTPException(403, "Not authorized for this property")
    participants = {user.id: user for user in users}
    if (tenant_id not in participants or owner_id not in participants
            or participants[tenant_id].role != models.UserRole.TENANT
            or participants[owner_id].role != models.UserRole.LANDLORD):
        raise HTTPException(409, "Participants changed")
    return listing, participants[tenant_id]


def send_decision_email(address, subject, message):
    try:
        send_email_sync(address, subject, message)
    except Exception as exc:
        logging.getLogger(__name__).warning("Application email failed (%s)", type(exc).__name__)


def finish(db, tasks, app, notices, emails=()):
    db.flush()
    result = schemas.ApplicationResponse.model_validate(app)
    deliveries = [(n.user_id, schemas.NotificationResponse.model_validate(n).model_dump(mode="json"))
                  for n in notices]
    db.commit()
    # No expired ORM instances or open request transactions during delivery.
    for recipient, payload in deliveries:
        tasks.add_task(deliver_notification, recipient, payload)
    for email in emails:
        tasks.add_task(send_decision_email, *email)
    return result


@router.post("/{property_id}", response_model=schemas.ApplicationResponse, status_code=201)
def apply_for_property(
    property_id: int, application: schemas.ApplicationCreate, background_tasks: BackgroundTasks,
    db: Session = Depends(get_db), current_user: models.User = Depends(policy.tenant),
    token: str = Depends(oauth2_scheme),
):
    with command(db):
        owner_id = db.query(models.Property.landlord_id).filter_by(id=property_id).scalar()
        if owner_id is None:
            raise HTTPException(404, "Property not found")
        lock_participants(db, token, current_user, current_user.id, owner_id, property_id)
        policy.require_public(db, property_id)
        policy.require_clear_inventory(db, property_id)
        if db.query(Application.id).filter_by(property_id=property_id, tenant_id=current_user.id,
                                               status=Status.PENDING).first():
            raise HTTPException(409, "A pending application already exists")
        requested = application.move_in_date
        if requested.tzinfo is not None:
            try:
                requested = requested.astimezone(KARACHI)
            except OverflowError:
                raise HTTPException(422, "Invalid move-in date") from None
        if requested.date() < today():
            raise HTTPException(422, "Move-in date cannot be in the past")
        app = Application(tenant_id=current_user.id, landlord_id=owner_id, property_id=property_id,
                          move_in_date=datetime.combine(requested.date(), datetime.min.time()),
                          occupants=application.occupants, message=application.message)
        db.add(app)
        notice = stage_notification(db, owner_id, "NEW_APPLICATION",
                                    f"New rental application received for your property #{property_id}.",
                                    property_id)
        return finish(db, background_tasks, app, [notice])


@router.get("/me", response_model=list[schemas.ApplicationResponse])
def get_my_applications(db: Session = Depends(get_db), current_user: models.User = Depends(policy.tenant)):
    return db.query(Application).filter_by(tenant_id=current_user.id).order_by(Application.created_at.desc()).all()


@router.get("/managed", response_model=list[schemas.ApplicationResponse])
def get_received_applications(db: Session = Depends(get_db), current_user: models.User = Depends(policy.landlord)):
    return db.query(Application).filter_by(landlord_id=current_user.id).order_by(Application.created_at.desc()).all()


@router.get("/{application_id}", response_model=schemas.VersionedApplicationResponse)
def application_detail(application_id: int, db: Session = Depends(get_db),
                       current_user: models.User = Depends(get_current_user)):
    if current_user.role == models.UserRole.TENANT:
        participant = Application.tenant_id
    elif current_user.role == models.UserRole.LANDLORD:
        participant = Application.landlord_id
    else:
        raise HTTPException(403, "Participant access required")
    app = db.query(Application).filter(Application.id == application_id, participant == current_user.id).first()
    if app is None:
        raise HTTPException(404, "Application not found")
    return app


def decide(db, token, actor, application_id, version, decision, tasks):
    with command(db):
        ref = db.query(Application.property_id, Application.tenant_id, Application.landlord_id).filter_by(
            id=application_id).one_or_none()
        if ref is None:
            raise HTTPException(404, "Application not found")
        withdrawing = decision == Status.WITHDRAWN
        if actor.id != (ref.tenant_id if withdrawing else ref.landlord_id):
            raise HTTPException(403, "Not authorized for this application")

        pid = ref.property_id
        listing, tenant = lock_participants(db, token, actor, ref.tenant_id, ref.landlord_id, pid)
        approving = decision == Status.APPROVED
        if approving:
            policy.require_clear_inventory(db, pid)
        target = Application.id == application_id
        if approving:
            target = or_(target, Application.status == Status.PENDING)
        rows = (db.query(Application).filter(Application.property_id == pid, target)
                .order_by(Application.id).populate_existing().with_for_update().all())
        app = next((row for row in rows if row.id == application_id), None)
        if (app is None or app.tenant_id != ref.tenant_id or app.landlord_id != ref.landlord_id
                or app.status != Status.PENDING or app.version != version):
            raise HTTPException(409, "Application changed. Refresh before deciding.")

        if approving:
            policy.require_public(db, pid)
            if tenant.is_blocked or not tenant.is_verified:
                raise HTTPException(409, "Applicant unavailable")
            if app.move_in_date.date() < today():
                raise HTTPException(409, "Requested move-in date has passed")
            rent = Decimal(str(listing.rent))
            if not 0 < rent < 10**12 or rent != rent.quantize(Decimal("0.01")):
                raise HTTPException(409, "Listing requires a valid rent")
            if any(row.landlord_id != actor.id for row in rows):
                raise HTTPException(409, "Application ownership mismatch")

        now = datetime.now(timezone.utc)
        notices, emails = [], []
        recipients = dict(db.query(models.User.id, models.User.email).filter(
            models.User.id.in_([row.tenant_id for row in rows])).all())
        for row in rows:
            row.status = decision if row is app else Status.REJECTED
            row.decided_at = now
            row.decision_reason = ("OTHER_APPLICATION_APPROVED" if row is not app
                                   else "APPLICANT_WITHDRAWAL" if withdrawing else "LANDLORD_DECISION")
            if withdrawing:
                recipient = row.landlord_id
                message = f"An application for property #{pid} was withdrawn."
            else:
                recipient = row.tenant_id
                message = f"Your application for property #{pid} has been {row.status.value.lower()}."
                if recipients.get(recipient):
                    emails.append((recipients[recipient], f"Application {row.status.value.capitalize()}", message))
            notices.append(stage_notification(db, recipient, "APPLICATION_STATUS", message, pid))

        if approving:
            # Establish the approved composite FK target before inserting its reservation.
            db.flush()
            db.add(models.Rental(application_id=app.id, tenant_id=tenant.id, landlord_id=actor.id,
                                 property_id=pid, agreed_rent=rent, move_in_date=app.move_in_date.date()))
            listing.status = models.PropertyStatus.RENTED
        return finish(db, tasks, app, notices, emails)


@router.put("/{application_id}/status", response_model=schemas.ApplicationResponse)
def update_application_status(
    application_id: int, status_update: schemas.ApplicationUpdate, background_tasks: BackgroundTasks,
    db: Session = Depends(get_db), current_user: models.User = Depends(policy.landlord),
    token: str = Depends(oauth2_scheme),
):
    return decide(db, token, current_user, application_id, status_update.version,
                  status_update.status, background_tasks)


@router.put("/{application_id}/withdraw", response_model=schemas.ApplicationResponse)
def withdraw_application(
    application_id: int, withdrawal: schemas.ApplicationVersion, background_tasks: BackgroundTasks,
    db: Session = Depends(get_db), current_user: models.User = Depends(policy.tenant),
    token: str = Depends(oauth2_scheme),
):
    return decide(db, token, current_user, application_id, withdrawal.version,
                  Status.WITHDRAWN, background_tasks)
