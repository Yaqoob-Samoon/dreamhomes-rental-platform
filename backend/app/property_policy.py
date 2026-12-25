"""Property access rules shared by HTTP handlers and authenticated chat."""
from datetime import datetime
from sys import float_info

from fastapi import Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import models, schemas
from .core.database import get_db
from .dependencies import get_current_user

Property = models.Property
Status = models.PropertyStatus


def complete_filter():
    """Exclude incomplete legacy rows before sorting, pagination and ranking."""
    required = (*schemas.ListingFields.model_fields, "created_at", "updated_at")
    return and_(
        *(getattr(Property, field).is_not(None) for field in required),
        Property.rent.between(-float_info.max, float_info.max),
        Property.area.between(-float_info.max, float_info.max),
        ~Property.images.any(models.PropertyImage.image_url.is_(None)),
    )


def managed_view(listing):
    """Validate after authorization, including proposed repairs before commit."""
    try:
        return schemas.ManagedPropertyResponse.model_validate(listing)
    except ValidationError:
        raise HTTPException(409, "Listing is incomplete and requires repair.") from None


def inventory_clear():
    """A resolved case clears only its own approval. Historical cycles may coexist."""
    case, rental, app = models.LegacyRentalCase, models.Rental, models.RentalApplication
    held = select(case.id).where(case.property_id == Property.id, case.resolved_at.is_(None))
    active = select(rental.id).where(rental.property_id == Property.id,
                                     rental.status.in_(["RESERVED", "CONFIRMED"]))
    unmatched = (select(app.id).outerjoin(rental, rental.application_id == app.id)
                 .outerjoin(case, and_(case.application_id == app.id, case.property_id == app.property_id))
                 .where(app.property_id == Property.id, app.status == "APPROVED",
                        rental.id.is_(None), case.resolved_at.is_(None)))
    return and_(~held.exists(), ~active.exists(), ~unmatched.exists())


def lock_property(db, property_id):
    listing = (db.query(Property).filter_by(id=property_id).populate_existing()
               .with_for_update().one_or_none())
    if listing is None:
        raise HTTPException(404, "Property not found")
    return listing


def require_clear_inventory(db, property_id):
    # Caller holds the property lock. Never lock application rows before these.
    for model in (models.LegacyRentalCase, models.Rental):
        db.query(model.id).filter_by(property_id=property_id).order_by(model.id).with_for_update().all()
    if not db.query(Property.id).filter(Property.id == property_id, inventory_clear()).first():
        raise HTTPException(409, "Property unavailable")


def public_filter():
    """Match the app's naive UTC timestamps. Legacy NULL dates have no known cutoff."""
    return complete_filter() & inventory_clear() & (Property.status == Status.PUBLISHED) & or_(
        Property.expires_at.is_(None), Property.expires_at > datetime.utcnow()
    )


def public_listings(db: Session):
    return db.query(Property).filter(public_filter())


def require_public(db: Session, property_id: int, *, writing=False):
    query = public_listings(db).filter(Property.id == property_id)
    if writing:
        query = query.with_for_update(read=True)
    listing = query.one_or_none()
    if listing is None:
        raise HTTPException(404, "Property not found or no longer available")
    return listing


def landlord(user: models.User = Depends(get_current_user)):
    if user.role != models.UserRole.LANDLORD:
        raise HTTPException(403, "Landlord access required")
    return user


def tenant(user: models.User = Depends(get_current_user)):
    if user.role != models.UserRole.TENANT:
        raise HTTPException(403, "Tenant access required")
    return user


def owned_listing(property_id: int, db: Session = Depends(get_db),
                  user: models.User = Depends(landlord)):
    listing = db.get(Property, property_id)
    if listing is None:
        raise HTTPException(404, "Property not found")
    if listing.landlord_id != user.id:
        raise HTTPException(403, "Only the listing owner can manage this property")
    return listing


def protect_history(db: Session, property_id: int):
    # Serialize with new interactions taking a shared property lock.
    locked = db.query(Property.id).filter_by(id=property_id).with_for_update().one_or_none()
    if locked is None:
        raise HTTPException(404, "Property not found")
    # Deletion would cascade or detach these records under the existing ORM.
    for record in (models.RentalApplication, models.Review, models.Inquiry, models.Message,
                   models.LegacyRentalCase):
        if db.query(record.id).filter(record.property_id == property_id).first() is not None:
            raise HTTPException(409, "This listing has linked history and cannot be deleted.")


def pending_listing(db: Session, property_id: int):
    listing = db.query(Property).filter_by(id=property_id).with_for_update().one_or_none()
    if listing is None:
        raise HTTPException(404, "Property not found")
    if listing.status != Status.PENDING_REVIEW:
        raise HTTPException(400, "Only pending listings can be moderated")
    managed_view(listing)
    return listing


def can_message(db: Session, property_id: int, sender_id: int, receiver_id: int):
    """An unavailable listing can only be discussed in an existing owner thread."""
    if sender_id == receiver_id:
        return False
    pair = (sender_id, receiver_id)
    row = db.query(Property.landlord_id, public_filter()).filter(
        Property.id == property_id, Property.landlord_id.in_(pair)
    ).with_for_update(read=True).one_or_none()
    if row is None:
        return False
    owner_id, public = row
    if public and receiver_id == owner_id:
        return True
    message = models.Message
    return db.query(message.id).filter(
        message.property_id == property_id,
        or_((message.sender_id == sender_id) & (message.receiver_id == receiver_id),
            (message.sender_id == receiver_id) & (message.receiver_id == sender_id)),
    ).first() is not None
