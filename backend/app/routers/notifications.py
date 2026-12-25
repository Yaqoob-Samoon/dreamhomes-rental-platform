from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
import logging

from .. import models, schemas
from ..core.database import get_db
from ..dependencies import get_current_user
from .chat import manager  # Aap ke chat router se WebSocket manager import kiya gaya hai

router = APIRouter()

def stage_notification(db: Session, user_id: int, kind: str, message: str, related_id: int):
    notice = models.Notification(user_id=user_id, type=kind, message=message, related_id=related_id)
    db.add(notice)
    return notice


async def deliver_notification(user_id: int, payload: dict):
    try:
        await manager.send_personal_message({"type": "new_notification", "notification": payload}, user_id)
    except Exception as exc:
        logging.getLogger(__name__).warning("Notification delivery failed (%s)", type(exc).__name__)


async def create_notification(db: Session, user_id: int, type: str, message: str, related_id: int = None):
    """Standalone review notification. Application commands own their transaction."""
    notice = stage_notification(db, user_id, type, message, related_id)
    db.flush()
    payload = schemas.NotificationResponse.model_validate(notice).model_dump(mode="json")
    db.commit()
    await deliver_notification(user_id, payload)
    return notice


@router.get("/", response_model=List[schemas.NotificationResponse])
def get_notifications(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    return db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id
    ).order_by(models.Notification.created_at.desc()).all()

@router.put("/{notif_id}/read")
def mark_notification_read(notif_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    notif = db.query(models.Notification).filter(
        models.Notification.id == notif_id, 
        models.Notification.user_id == current_user.id
    ).first()
    
    if notif:
        notif.is_read = True
        db.commit()
    return {"status": "success"}