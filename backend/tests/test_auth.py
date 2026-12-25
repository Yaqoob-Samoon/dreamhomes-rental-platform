"""Authentication regressions. Import app modules only after client setup."""

from dataclasses import dataclass, field
import secrets
from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect


@dataclass
class Account:
    id: int
    email: str
    password: str = field(repr=False)
    token: str = field(repr=False)

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.token}"}


def login(client, email, password):
    return client.post("/api/auth/login", data={"username": email, "password": password})


@pytest.fixture
def account(client):
    from app.core.database import SessionLocal
    from app.core.security import get_password_hash
    from app.models import User

    def create(role="TENANT"):
        email = f"{uuid4().hex}@example.com"
        password = secrets.token_urlsafe(20)
        with SessionLocal() as db:
            user = User(name="Member", email=email, password_hash=get_password_hash(password),
                        role=role, is_verified=True)
            db.add(user)
            db.commit()
            user_id = user.id
        response = login(client, email, password)
        assert response.status_code == 200
        return Account(user_id, email, password, response.json()["access_token"])

    return create


@pytest.fixture
def admin(account):
    return account("ADMIN")


def toggle(client, admin, user):
    response = client.put(f"/api/admin/users/{user.id}/block", headers=admin.headers)
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("role", ["TENANT", "LANDLORD", "ADMIN", "admin", "OWNER", None])
def test_public_roles(client, monkeypatch, role):
    from app.routers import auth
    from app.core.database import SessionLocal
    from app.models import User

    mailbox = {}
    monkeypatch.setattr(auth, "send_otp_email", mailbox.__setitem__)
    email = f"{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(20)
    res = client.post("/api/auth/register", json={
        "name": "Member", "email": email, "password": password, "role": role,
    })
    if role in ("TENANT", "LANDLORD"):
        assert res.status_code == 201
        assert res.json()["role"] == role
        assert "is_blocked" not in res.json()
        assert email in mailbox
        assert login(client, email, password).json()["detail"] == "NOT_VERIFIED"
    else:
        assert res.status_code == 422
        assert not mailbox
        with SessionLocal() as db:
            assert db.query(User).filter_by(email=email).first() is None


def test_admin_status_and_permissions(client, account, admin):
    member = account("LANDLORD")
    path = f"/api/admin/users/{member.id}/block"
    assert client.put(path, headers=member.headers).status_code == 403
    assert client.get("/api/admin/users", headers=member.headers).status_code == 403
    assert client.put(f"/api/admin/users/{admin.id}/block", headers=admin.headers).status_code == 403
    for expected in (False, True, False):
        users = client.get("/api/admin/users", headers=admin.headers)
        assert users.status_code == 200
        row = next(u for u in users.json() if u["id"] == member.id)
        assert row["is_blocked"] is expected
        assert "password_hash" not in row
        assert toggle(client, admin, member)["is_blocked"] is not expected


def test_blocked_login_and_existing_sessions(client, account, admin):
    member = account()
    toggle(client, admin, member)
    assert login(client, member.email, "incorrect").status_code == 401
    denied = login(client, member.email, member.password)
    assert denied.status_code == 403
    assert denied.json()["detail"] == "ACCOUNT_BLOCKED"
    for method, path in [
        ("GET", "/auth/users/me"), ("GET", "/properties/me/favorites"),
        ("GET", "/chat/inbox"), ("GET", "/chat/notifications/unread"),
        ("GET", f"/chat/history/{admin.id}"), ("PUT", f"/chat/mark-read/{admin.id}"),
        ("GET", "/notifications/"),
    ]:
        res = client.request(method, "/api" + path, headers=member.headers)
        assert res.status_code == 403, path
        assert res.json()["detail"] == "ACCOUNT_BLOCKED"


def test_unblocking_requires_new_login(client, account, admin):
    member = account()
    toggle(client, admin, member)
    toggle(client, admin, member)
    old = client.get("/api/auth/users/me", headers=member.headers)
    assert old.status_code == 401
    assert old.headers["www-authenticate"] == "Bearer"
    fresh = login(client, member.email, member.password)
    assert fresh.status_code == 200
    headers = {"Authorization": "Bearer " + fresh.json()["access_token"]}
    assert client.get("/api/auth/users/me", headers=headers).status_code == 200


def test_legacy_admin_session(client, admin):
    from app.core.security import create_access_token

    token = create_access_token({"sub": admin.email, "role": "ADMIN"})
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_invalid_bearer(client):
    for path in ("/api/auth/users/me", "/api/chat/notifications/unread", "/api/chat/inbox"):
        res = client.get(path, headers={"Authorization": "Bearer invalid"})
        assert res.status_code == 401
        assert res.headers["www-authenticate"] == "Bearer"


def connect(client, token):
    return client.websocket_connect("/api/chat/ws", params={"token": token})


def test_blocked_socket_handshake(client, admin, account):
    member = account()
    toggle(client, admin, member)
    with pytest.raises(WebSocketDisconnect) as exc:
        with connect(client, member.token):
            pytest.fail("Blocked account connected")
    assert exc.value.code == 1008


def test_live_sockets_and_reconnect(client, admin, account):
    member = account()
    with connect(client, member.token) as first, connect(client, member.token) as second:
        assert toggle(client, admin, member)["is_blocked"]
        for socket in (first, second):
            with pytest.raises(WebSocketDisconnect) as exc:
                socket.receive_json()
            assert exc.value.code == 1008
    toggle(client, admin, member)
    with pytest.raises(WebSocketDisconnect):
        with connect(client, member.token):
            pytest.fail("Revoked token connected")
    token = login(client, member.email, member.password).json()["access_token"]
    with connect(client, token) as socket:
        socket.send_json({"receiver_id": admin.id, "message": "hello"})
        assert socket.receive_json()["sender_id"] == member.id
    history = client.get(f"/api/chat/history/{member.id}", headers=admin.headers)
    assert [msg["message"] for msg in history.json()] == ["hello"]


def test_public_review_minimizes_identity(client, account):
    from app.core.database import SessionLocal
    from app.models import Property, Review

    tenant = account()
    owner = account("LANDLORD")
    with SessionLocal() as db:
        listing = Property(landlord_id=owner.id, title="Review test", status="PUBLISHED",
                           description="Sunny", property_type="Apartment", city="Karachi",
                           location="Central", bedrooms=2, bathrooms=1, area=900, rent=50000)
        db.add(listing)
        db.flush()
        property_id = listing.id
        db.add(Review(tenant_id=tenant.id, property_id=property_id, rating=5, comment="Good"))
        db.commit()
    reviews = client.get(f"/api/properties/{property_id}/reviews")
    assert reviews.status_code == 200
    assert reviews.json()[0]["tenant"] == {"name": "Member"}


@pytest.mark.parametrize("traffic", ["idle", "sending", "receiving"])
def test_socket_observes_external_block(client, account, monkeypatch, traffic):
    """Simulate another worker committing a block without local callbacks."""
    from app.core.database import SessionLocal
    from app.models import Message, User
    from app.routers import chat

    member = account()
    peer = account("LANDLORD")
    monkeypatch.setattr(chat, "IDLE_CHECK_SECONDS", 0.1 if traffic == "idle" else 30)
    with connect(client, member.token) as socket, connect(client, peer.token) as other:
        with SessionLocal() as db:
            db.get(User, member.id).is_blocked = True
            db.commit()
        if traffic == "sending":
            socket.send_json({"receiver_id": peer.id, "message": "must not persist"})
        elif traffic == "receiving":
            other.send_json({"receiver_id": member.id, "message": "no live delivery"})
            assert other.receive_json()["sender_id"] == peer.id
        with pytest.raises(WebSocketDisconnect) as exc:
            socket.receive_json()
        assert exc.value.code == 1008
    with SessionLocal() as db:
        assert db.query(Message).filter_by(sender_id=member.id).count() == 0


def test_preexisting_block_and_repeat_revocation(client, account, admin):
    from app.core.database import SessionLocal
    from app.core.security import create_access_token
    from app.models import User

    member = account()
    legacy = create_access_token({"sub": member.email, "role": "TENANT"})
    with SessionLocal() as db:
        db.get(User, member.id).is_blocked = True
        db.commit()
    assert toggle(client, admin, member)["is_blocked"] is False
    path = "/api/auth/users/me"
    assert client.get(path, headers={"Authorization": f"Bearer {legacy}"}).status_code == 401
    token = login(client, member.email, member.password).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(path, headers=headers).status_code == 200
    toggle(client, admin, member)
    toggle(client, admin, member)
    assert client.get(path, headers=headers).status_code == 401
