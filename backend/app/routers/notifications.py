from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
import logging

from .. import models, schemas
from ..core.database import get_db
from ..dependencies import get_current_user
from .chat import manager  # Aap ke chat router se WebSocket manager import kiya gaya hai

router = APIRouter()

# Helper Function for Internal Use
async def create_notification(db: Session, user_id: int, type: str, message: str, related_id: int = None):
    notif = models.Notification(
        user_id=user_id, 
        type=type, 
        message=message, 
        related_id=related_id
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    # WebSocket Real-Time Push
    # send_json encodes the envelope once. Reuse the HTTP payload inside it.
    ws_payload = {
        "type": "new_notification",
        "notification": schemas.NotificationResponse.model_validate(notif).model_dump(mode="json"),
    }

    # Manager call to push event to the connected user
    try:
        await manager.send_personal_message(ws_payload, user_id)
    except Exception as e:
        logging.getLogger(__name__).warning("Notification delivery failed (%s)", type(e).__name__)

    return notif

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