from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload
from typing import List, Literal
from pydantic import BaseModel
from .. import models, schemas
from ..core.database import get_db
from ..dependencies import get_current_user, revoke_sessions, oauth2_scheme
from ..property_policy import complete_filter, inventory_clear
from .. import property_lifecycle as lifecycle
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
@router.get("/properties/pending",
            response_model=List[schemas.VersionedManagedPropertyResponse | schemas.ManagedPropertyResponse])
def get_pending_properties(include_version: bool = False, db: Session = Depends(get_db),
                           admin: models.User = Depends(check_admin)):
    view = schemas.VersionedManagedPropertyResponse if include_version else schemas.ManagedPropertyResponse
    listings = db.query(models.Property).options(joinedload(models.Property.images)).filter(
        complete_filter(), inventory_clear(), models.Property.status == models.PropertyStatus.PENDING_REVIEW
    ).order_by(models.Property.created_at.desc()).all()
    return [view.model_validate(row) for row in listings]


# Schema for updating property status
class PropertyStatusUpdate(BaseModel):
    status: Literal[models.PropertyStatus.PUBLISHED, models.PropertyStatus.REJECTED]


def moderation_target(property_id: int, version: int | None = Query(None, ge=1),
                      db: Session = Depends(get_db), admin: models.User = Depends(check_admin),
                      token: str = Depends(oauth2_scheme)):
    return lifecycle.lock_for_write(db, property_id, admin.id, token, models.UserRole.ADMIN, version)


@router.put("/properties/{property_id}/status")
def update_property_status(
    status_update: PropertyStatusUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    listing: models.Property = Depends(moderation_target),
):
    result = lifecycle.moderate(db, listing, status_update.status, background_tasks)
    return {"message": f"Property '{result.title}' has been marked as {result.status}."}
