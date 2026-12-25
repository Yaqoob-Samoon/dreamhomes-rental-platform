"""Bilateral decisions on the reservation created by application approval."""
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, property_policy as policy, schemas
from ..core.database import get_db
from ..dependencies import get_current_user, oauth2_scheme
from .applications import KARACHI, command, lock_participants
from .notifications import deliver_notification, stage_notification

router = APIRouter()
Rental = models.Rental
Status = models.RentalStatus


def utcnow():
    return datetime.now(timezone.utc)


def participant_filter(actor):
    if actor.role == models.UserRole.TENANT:
        return Rental.tenant_id == actor.id
    if actor.role == models.UserRole.LANDLORD:
        return Rental.landlord_id == actor.id
    raise HTTPException(403, "Participant access required")


def visible(db, actor, rental_id):
    row = db.query(Rental).filter(Rental.id == rental_id, participant_filter(actor)).one_or_none()
    if row is None:
        raise HTTPException(404, "Rental not found")
    return row


@router.get("/me", response_model=list[schemas.RentalResponse])
def my_rentals(db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    return db.query(Rental).filter(participant_filter(actor)).order_by(Rental.id.desc()).all()


@router.get("/{rental_id}", response_model=schemas.RentalResponse)
def rental_detail(rental_id: int, db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    return visible(db, actor, rental_id)


def locked_rental(db, token, actor, rental_id, version, property_id=None):
    ref = visible(db, actor, rental_id)
    if property_id is not None and ref.property_id != property_id:
        raise HTTPException(404, "Rental not found")
    identity = (ref.tenant_id, ref.landlord_id, ref.property_id)
    listing, _ = lock_participants(db, token, actor, *identity)
    # Active rentals are expected here. Lock cases then rentals in ID order,
    # retaining both the unresolved-case and unmatched-approval checks.
    if not policy.lock_inventory(db, listing.id, check_active=False):
        raise HTTPException(409, "Rental requires reconciliation")
    db.refresh(ref)
    if identity != (ref.tenant_id, ref.landlord_id, ref.property_id) or ref.version != version:
        raise HTTPException(409, "Rental changed. Refresh before continuing.")
    if ref.status in (Status.RESERVED, Status.CONFIRMED) and listing.status != models.PropertyStatus.RENTED:
        raise HTTPException(409, "Inconsistent rental inventory")
    return ref, listing


def commit_notice(db, tasks, result, recipient, kind, message, pid):
    notice = stage_notification(db, recipient, kind, message, pid)
    db.flush()
    payload = schemas.NotificationResponse.model_validate(notice).model_dump(mode="json")
    db.commit()
    tasks.add_task(deliver_notification, recipient, payload)
    return result


def transition(db, tasks, token, actor, rental_id, data, action):
    with command(db, "Rental"):
        row, listing = locked_rental(db, token, actor, rental_id, data.version)
        required = Status.CONFIRMED if action == "complete" else Status.RESERVED
        if row.status != required:
            raise HTTPException(409, "Invalid rental transition")
        tenant = actor.id == row.tenant_id
        recipient = row.landlord_id if tenant else row.tenant_id
        now = utcnow()
        if action == "cancel":
            row.status = Status.CANCELLED
            row.cancelled_at = now
            row.cancellation_reason = data.reason
            message = "Reservation cancelled."
        else:
            confirming = action == "confirm"
            if confirming and now.astimezone(KARACHI).date() < row.move_in_date:
                raise HTTPException(409, "Move-in date has not arrived")
            field = "confirmed_at" if confirming else "completed_at"
            personal = ("tenant_" if tenant else "landlord_") + field
            if getattr(row, personal) is not None:
                raise HTTPException(409, "Already acknowledged")
            setattr(row, personal, now)
            if getattr(row, "tenant_" + field) and getattr(row, "landlord_" + field):
                setattr(row, field, now)
                row.status = Status.CONFIRMED if confirming else Status.COMPLETED
                message = "Rental confirmed." if confirming else "Rental completed."
            else:
                message = "Move-in confirmation requested." if confirming else "Completion acknowledgment requested."

        if row.status in (Status.CANCELLED, Status.COMPLETED):
            listing.status = models.PropertyStatus.DRAFT
        db.flush()
        result = schemas.RentalResponse.model_validate(row)
        return commit_notice(db, tasks, result, recipient, "RENTAL_STATUS",
                             f"Property #{listing.id}: {message}", listing.id)


@router.put("/{rental_id}/confirm", response_model=schemas.RentalResponse)
def confirm(rental_id: int, data: schemas.RentalVersion, tasks: BackgroundTasks,
            db: Session = Depends(get_db), actor: models.User = Depends(get_current_user),
            token: str = Depends(oauth2_scheme)):
    return transition(db, tasks, token, actor, rental_id, data, "confirm")


@router.put("/{rental_id}/cancel", response_model=schemas.RentalResponse)
def cancel(rental_id: int, data: schemas.RentalCancellation, tasks: BackgroundTasks,
           db: Session = Depends(get_db), actor: models.User = Depends(get_current_user),
           token: str = Depends(oauth2_scheme)):
    return transition(db, tasks, token, actor, rental_id, data, "cancel")


@router.put("/{rental_id}/complete", response_model=schemas.RentalResponse)
def complete(rental_id: int, data: schemas.RentalVersion, tasks: BackgroundTasks,
             db: Session = Depends(get_db), actor: models.User = Depends(get_current_user),
             token: str = Depends(oauth2_scheme)):
    return transition(db, tasks, token, actor, rental_id, data, "complete")
