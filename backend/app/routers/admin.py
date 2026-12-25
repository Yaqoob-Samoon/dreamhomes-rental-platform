from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, timedelta
from typing import List, Literal
from pydantic import BaseModel
from .. import models, schemas
from ..core.database import get_db
from ..dependencies import get_current_user, revoke_sessions
from ..property_policy import complete_filter, pending_listing, require_clear_inventory
from .chat import manager

# Prefix aur Tags set kar rahe hain taake Swagger UI mein alag nazar aaye
router = APIRouter(
    prefix="/admin",
    tags=["Admin Moderation"]
)

# === Helper Dependency: Sirf Admin ko allow karne ke liye ===
def check_admin(current_user: models.User = Depends(get_current_user)):
    if current_user.role != models.UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Access Denied. Only Super Admins can perform this action."
        )
    return current_user

# === 1. GET ALL USERS (Platform ke sab users dekhne ke liye) ===
@router.get("/users", response_model=List[schemas.AdminUserResponse])
def get_all_users(db: Session = Depends(get_db), admin: models.User = Depends(check_admin)):
    return db.query(models.User).order_by(models.User.created_at.desc()).all()

# === 2. BLOCK / UNBLOCK USER ===
@router.put("/users/{user_id}/block")
def toggle_user_block(
    user_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: models.User = Depends(check_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).with_for_update().first()
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.role == models.UserRole.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot block another Admin")

    blocked = not user.is_blocked
    user.is_blocked = blocked
    # Revocation and account state change must commit together. Also invalidate
    # legacy tokens when unblocking an account blocked before versioning existed.
    if blocked or db.get(models.SessionVersion, user_id) is None:
        revoke_sessions(db, user_id)
    name = user.name
    db.commit()
    if blocked:
        background_tasks.add_task(manager.revalidate, user_id)
    action = "blocked" if blocked else "unblocked"
    return {"message": f"User '{name}' has been {action} successfully.", "is_blocked": blocked}


# === 3. GET PENDING PROPERTIES ===
@router.get("/properties/pending", response_model=List[schemas.ManagedPropertyResponse])
def get_pending_properties(db: Session = Depends(get_db), admin: models.User = Depends(check_admin)):
    # ✅ FIX: Use models.PropertyStatus.PENDING_REVIEW and joinedload for images
    return db.query(models.Property).options(joinedload(models.Property.images)).filter(
        complete_filter(), models.Property.status == models.PropertyStatus.PENDING_REVIEW
    ).order_by(models.Property.created_at.desc()).all()

# Schema for updating property status
class PropertyStatusUpdate(BaseModel):
    status: Literal[models.PropertyStatus.PUBLISHED, models.PropertyStatus.REJECTED]


def moderate(db: Session, property_id: int, decision: models.PropertyStatus):
    """Both admin APIs use the same pending-review gate and existing decisions."""
    listing = pending_listing(db, property_id)
    if decision == models.PropertyStatus.PUBLISHED:
        require_clear_inventory(db, property_id)
        listing.published_at = datetime.utcnow()
        listing.expires_at = listing.published_at + timedelta(days=30)
        event = "PROPERTY_APPROVED"
        message = f"Congratulations! Your property '{listing.title}' is now live and will expire in 30 days."
    elif decision == models.PropertyStatus.REJECTED:
        event = "PROPERTY_REJECTED"
        message = f"Your property '{listing.title}' was rejected by the admin. Please update the details."
    else:
        raise HTTPException(400, "Invalid moderation decision")
    listing.status = decision
    db.add(models.Notification(user_id=listing.landlord_id, type=event,
                               message=message, related_id=property_id))
    db.commit()
    return listing


@router.put("/properties/{property_id}/status")
def update_property_status(
    property_id: int,
    status_update: PropertyStatusUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(check_admin),
):
    listing = moderate(db, property_id, status_update.status)
    return {"message": f"Property '{listing.title}' has been marked as {listing.status.value}."}
