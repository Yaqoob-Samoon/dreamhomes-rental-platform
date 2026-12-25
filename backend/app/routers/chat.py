import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketState

from .. import models, schemas
from ..core.database import SessionLocal, get_db
from ..dependencies import authenticate, get_current_user
from ..property_policy import can_message

router = APIRouter(prefix="/chat", tags=["Live Chat"])
IDLE_CHECK_SECONDS = 5


def socket_user_id(token: str) -> int:
    # Never hold a connection or a cached ORM account across socket events.
    with SessionLocal() as db:
        return authenticate(token, db).id


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[int, dict[WebSocket, str]] = {}

    async def connect(self, user_id, websocket, token):
        await websocket.accept()
        self.active_connections.setdefault(user_id, {})[websocket] = token

    def disconnect(self, user_id, websocket):
        sockets = self.active_connections.get(user_id)
        if sockets is not None:
            sockets.pop(websocket, None)
            if not sockets:
                del self.active_connections[user_id]

    async def close(self, user_id, websocket):
        self.disconnect(user_id, websocket)
        if websocket.application_state == WebSocketState.CONNECTED:
            try:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            except (WebSocketDisconnect, OSError):
                pass

    async def revalidate(self, user_id, message=None):
        # Recheck each socket immediately before delivery. The set can change
        # during the DB call, so only use sockets still registered afterward.
        delivered = False
        for socket, token in list(self.active_connections.get(user_id, {}).items()):
            try:
                authorized = await run_in_threadpool(socket_user_id, token) == user_id
            except HTTPException:
                authorized = False
            if not authorized:
                await self.close(user_id, socket)
            elif message is not None and socket in self.active_connections.get(user_id, {}):
                try:
                    await socket.send_json(message)
                    delivered = True
                except (WebSocketDisconnect, OSError):
                    self.disconnect(user_id, socket)
        return delivered

    async def send_personal_message(self, message, user_id):
        return await self.revalidate(user_id, message)


manager = ConnectionManager()


def save_message(token, sender_id, data):
    with SessionLocal() as db:
        sender = authenticate(token, db, lock=True)
        if sender.id != sender_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)
        if not data.get("receiver_id") or not data.get("message"):
            return None
        property_id = data.get("property_id")
        if property_id is not None and (
            type(property_id) is not int or type(data["receiver_id"]) is not int
            or not can_message(db, property_id, sender_id, data["receiver_id"])
        ):
            return {"type": "property_unavailable"}
        message = models.Message(
            sender_id=sender_id, receiver_id=data["receiver_id"],
            property_id=data.get("property_id"), message=data["message"], is_read=False,
        )
        db.add(message)
        db.flush()
        payload = schemas.MessageResponse.model_validate(message).model_dump(mode="json")
        db.commit()
        return payload


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = Query(...)):
    try:
        user_id = await run_in_threadpool(socket_user_id, token)
    except HTTPException:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(user_id, websocket, token)
    try:
        while websocket.application_state == WebSocketState.CONNECTED:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), IDLE_CHECK_SECONDS)
            except (ValueError, KeyError):
                await manager.close(user_id, websocket)
                break
            except asyncio.TimeoutError:
                # Covers expiration and blocks committed by another worker.
                if await run_in_threadpool(socket_user_id, token) != user_id:
                    await manager.close(user_id, websocket)
                    break
                continue
            if not isinstance(data, dict) or not isinstance(data.get("message"), str) or type(data.get("receiver_id")) is not int:
                await manager.close(user_id, websocket)
                break
            payload = await run_in_threadpool(save_message, token, user_id, data)
            if payload and payload.get("type") == "property_unavailable":
                await websocket.send_json(payload)
            elif payload:
                await manager.send_personal_message(payload, payload["receiver_id"])
                await manager.send_personal_message(payload, user_id)
    except HTTPException:
        await manager.close(user_id, websocket)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(user_id, websocket)


@router.get("/history/{receiver_id}", response_model=list[schemas.MessageResponse])
def get_chat_history(receiver_id: int, current_user: models.User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    current_user_id = current_user.id
    return db.query(models.Message).filter(
        ((models.Message.sender_id == current_user_id) & (models.Message.receiver_id == receiver_id)) |
        ((models.Message.sender_id == receiver_id) & (models.Message.receiver_id == current_user_id))
    ).order_by(models.Message.created_at.asc()).all()


@router.get("/notifications/unread")
def get_unread_count(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    count = db.query(models.Message).filter_by(receiver_id=current_user.id, is_read=False).count()
    return {"unread_count": count}


@router.put("/mark-read/{sender_id}")
def mark_messages_read(sender_id: int, current_user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    db.query(models.Message).filter_by(
        receiver_id=current_user.id, sender_id=sender_id, is_read=False,
    ).update({"is_read": True})
    db.commit()
    return {"status": "success"}


@router.get("/inbox", response_model=list[schemas.ConversationResponse])
def get_inbox(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Get all messages sent or received by current user
    messages = db.query(models.Message).filter(
        (models.Message.sender_id == current_user.id) |
        (models.Message.receiver_id == current_user.id)
    ).order_by(models.Message.created_at.desc()).all()

    conversations = {}
    for msg in messages:
        # Determine the other user in the conversation
        other_user_id = msg.receiver_id if msg.sender_id == current_user.id else msg.sender_id

        # Keep only the latest message per user
        if other_user_id not in conversations:
            other_user = db.query(models.User).filter(models.User.id == other_user_id).first()

            # Count unread messages from this specific user
            unread = db.query(models.Message).filter(
                models.Message.sender_id == other_user_id,
                models.Message.receiver_id == current_user.id,
                models.Message.is_read == False
            ).count()

            conversations[other_user_id] = {
                "other_user_id": other_user_id,
                "other_user_name": other_user.name if other_user else "Unknown User",
                "last_message": msg.message,
                "property_id": msg.property_id,
                "unread_count": unread
            }

    return list(conversations.values())
