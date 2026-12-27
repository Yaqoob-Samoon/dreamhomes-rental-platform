"""Wire contracts. Import the application only after the isolated client starts."""
import logging
from unittest.mock import Mock

import pytest

from test_properties import APPLICATION, BASE, REVIEW, world


PUBLIC = set("id title description property_type location city rent bedrooms bathrooms "
             "area parking furnished landlord_id status images".split())
MANAGED = PUBLIC | {"created_at", "updated_at", "published_at", "expires_at"}
REGISTRATION = dict(name="Tester", email="tester@example.com", password="synthetic-only")


@pytest.fixture
def listing(world):
    from app.core.database import SessionLocal
    from app.models import PropertyImage, User

    with SessionLocal() as db:
        user = db.get(User, world.tenant.id)
        user.phone = "private-phone"
        user.password_hash = "private-hash"
        user.verification_token = "private-otp"
        user.reset_password_token = "private-reset"
        pid = world.ids["LIVE"]
        db.add(PropertyImage(property_id=pid, image_url="https://example.com/image"))
        db.commit()
    return pid


def test_registration_receipt(client, monkeypatch):
    monkeypatch.setattr("app.routers.auth.send_otp_email", Mock())
    response = client.post("/api/auth/register", json=REGISTRATION)
    assert response.status_code == 201
    assert response.json() == {"role": "TENANT"}


def test_account_views(client, world, listing):
    profile = client.get("/api/auth/users/me", headers=world.tenant.headers).json()
    assert set(profile) == {"id", "name", "role", "email", "phone", "is_verified", "created_at"}
    assert profile["phone"] == "private-phone"
    users = client.get("/api/admin/users", headers=world.admin.headers).json()
    assert len(users) == 4
    for user in users:
        assert set(user) == {"id", "name", "role", "email", "is_blocked"}
    assert client.get("/api/admin/users", headers=world.tenant.headers).status_code == 403


def test_discovery_contract(client, world, listing):
    path = f"{BASE}/{listing}"
    tenant = world.tenant.headers
    detail = client.get(path).json()
    assert set(detail) == PUBLIC
    assert detail["landlord_id"] == world.owner.id
    assert detail["images"] == [{"image_url": "https://example.com/image"}]
    assistant = client.post(BASE + "/assistant/chat", json={
        "message": "best", "context_ids": [listing],
    }).json()
    assert set(assistant) == {"reply", "properties"}
    recommendations = client.get(BASE + "/recommendations/me", headers=tenant).json()
    assert client.post(path + "/favorite", headers=tenant).status_code == 200
    for rows in [client.get(BASE + "/").json(), assistant["properties"], recommendations,
                 client.get(BASE + "/me/favorites", headers=tenant).json()]:
        assert detail in rows
        assert all(set(row) == PUBLIC for row in rows)


def test_management_contract(client, world, listing):
    path = BASE + "/me/managed"
    item = client.get(f"{path}/{listing}", headers=world.owner.headers).json()
    assert set(item) == MANAGED
    assert set(item["images"][0]) == {"id", "image_url"}
    assert item in client.get(path, headers=world.owner.headers).json()
    pending = client.get("/api/admin/properties/pending", headers=world.admin.headers).json()
    assert len(pending) == 1 and set(pending[0]) == MANAGED


@pytest.fixture
def completed_review(world, listing):
    from datetime import datetime, timezone
    from app.core.database import SessionLocal
    from app.models import Rental, RentalApplication

    when = datetime(2020, 1, 1, tzinfo=timezone.utc)
    parties = dict(property_id=listing, tenant_id=world.tenant.id, landlord_id=world.owner.id)
    with SessionLocal.begin() as db:
        app = RentalApplication(**parties, status="APPROVED", move_in_date=when.replace(tzinfo=None), occupants=1)
        db.add(app)
        db.flush()
        rental = Rental(**parties, application_id=app.id, status="COMPLETED", agreed_rent=45000,
                        move_in_date=when.date(), tenant_confirmed_at=when, landlord_confirmed_at=when,
                        confirmed_at=when, tenant_completed_at=when, landlord_completed_at=when, completed_at=when)
        db.add(rental)
        db.flush()
        return dict(REVIEW, rental_id=rental.id, version=rental.version)


def test_public_reviewer(client, world, listing, completed_review):
    path = f"{BASE}/{listing}/reviews"
    posted = client.post(path, headers=world.tenant.headers, json=completed_review).json()
    assert set(posted) == {"id", "property_id", "rating", "comment", "created_at", "tenant", "is_mine", "verification"}
    assert posted["verification"] == "VERIFIED"
    assert posted["tenant"] == {"name": "renter"}
    assert posted["is_mine"] is True
    assert client.get(path, headers=world.tenant.headers).json() == [posted]
    for headers in [{}, world.other.headers, {"Authorization": "Bearer invalid"}]:
        response = client.get(path, headers=headers)
        assert response.json() == [dict(posted, is_mine=False)]
        assert "no-store" in response.headers["cache-control"]


def test_historical_application_contract(client, world, listing):
    from app.core.database import SessionLocal
    from app.models import Property

    path = "/api/applications"
    receipt = client.post(f"{path}/{listing}", headers=world.tenant.headers,
                          json=dict(APPLICATION, message="Private application")).json()
    assert set(receipt) == {"id", "property_id", "move_in_date", "occupants", "message",
                            "status", "created_at", "updated_at"}
    with SessionLocal() as db:
        db.get(Property, listing).status = "RENTED"
        db.commit()
    assert client.get(path + "/me", headers=world.tenant.headers).json() == [receipt]
    assert client.get(path + "/managed", headers=world.owner.headers).json() == [receipt]
    assert client.get(path + "/managed", headers=world.other.headers).json() == []


def test_conversation_contract(client, world, listing):
    sender, peer = world.tenant, world.owner
    with client.websocket_connect(f"/api/chat/ws?token={sender.token}") as socket:
        socket.send_json({"message": "Private", "receiver_id": peer.id, "property_id": listing})
        message = socket.receive_json()
    assert set(message) == {"id", "sender_id", "receiver_id", "property_id", "message",
                            "created_at", "is_read"}
    path = f"/api/chat/history/{sender.id}"
    assert client.get(path, headers=peer.headers).json() == [message]
    assert client.get(path, headers=world.other.headers).json() == []
    assert client.get("/api/chat/inbox", headers=peer.headers).json() == [{
        "other_user_id": sender.id, "other_user_name": "renter", "last_message": "Private",
        "property_id": listing, "unread_count": 1,
    }]
    assert client.get("/api/chat/inbox", headers=world.other.headers).json() == []


def test_notification_contract(client, world, listing, completed_review):
    with client.websocket_connect(f"/api/chat/ws?token={world.owner.token}") as socket:
        response = client.post(f"{BASE}/{listing}/reviews", headers=world.tenant.headers, json=completed_review)
        assert response.status_code == 201
        event = socket.receive_json()
    path = "/api/notifications/"
    notice, = client.get(path, headers=world.owner.headers).json()
    assert set(notice) == {"id", "type", "message", "related_id", "is_read", "created_at"}
    assert event == {"type": "new_notification", "notification": notice}
    assert notice["related_id"] == listing and "renter" not in notice["message"]
    client.put(f"{path}{notice['id']}/read", headers=world.other.headers)
    assert client.get(path, headers=world.other.headers).json() == []
    assert client.get(path, headers=world.owner.headers).json()[0]["is_read"] is False


def test_validation_does_not_echo_inputs(client):
    response = client.post("/api/auth/register", json={"password": ["private-input"]})
    assert response.status_code == 422
    assert "private-input" not in response.text
    assert all(set(item) == {"loc", "msg", "type"} for item in response.json()["detail"])


def test_internal_failure(client, monkeypatch, caplog):
    monkeypatch.setattr("app.routers.auth.get_password_hash",
                        Mock(side_effect=RuntimeError("private-input")))
    with caplog.at_level(logging.ERROR):
        response = client.post("/api/auth/register", json=REGISTRATION)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "RuntimeError" in caplog.text and "private-input" not in caplog.text


def test_rejected_fields_are_private(client, world):
    response = client.post(BASE + "/", json={"private-key": "private-value"},
                           headers=world.owner.headers)
    assert response.status_code == 422
    assert "private-" not in response.text


def test_access_logs_exclude_query(client):
    for name in ("uvicorn.access", "uvicorn.error"):
        record = logging.LogRecord(name, logging.INFO, "", 1, "%s %s",
                                   ("GET", "/api/chat/ws?token=private-token"), None)
        assert logging.getLogger(name).filter(record)
        assert record.getMessage() == "GET /api/chat/ws"


def test_email_error_logging(client, monkeypatch, caplog):
    from app.core.email import send_email_sync

    monkeypatch.setenv("SMTP_USER", "synthetic")
    monkeypatch.setenv("SMTP_PASS", "test-only")
    monkeypatch.setattr("smtplib.SMTP", Mock(side_effect=OSError("private-error")))
    with caplog.at_level(logging.ERROR):
        send_email_sync("private@example.com", "Test", "private-content")
    assert "OSError" in caplog.text and "private" not in caplog.text


def test_malformed_chat(client, world):
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(f"/api/chat/ws?token={world.tenant.token}") as socket:
        socket.send_text("private-invalid-json")
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008
        assert not closed.value.reason


def test_legacy_null_review_comment_is_preserved(client, world, listing):
    from app.core.database import SessionLocal
    from app.models import Review

    with SessionLocal.begin() as db:
        row = Review(property_id=listing, tenant_id=world.tenant.id, rating=4,
                     comment=None, verification="LEGACY_UNVERIFIED")
        db.add(row)
        db.flush()
        review_id = row.id

    response = client.get(f"{BASE}/{listing}/reviews")
    assert response.status_code == 200
    posted, = response.json()
    assert posted["id"] == review_id
    assert posted["comment"] is None
    assert posted["rating"] == 4
    assert posted["verification"] == "LEGACY_UNVERIFIED"
    assert posted["tenant"] == {"name": "renter"}
    assert not posted["is_mine"]
    assert client.get(f"{BASE}/{listing}").status_code == 200
    with SessionLocal() as db:
        assert db.get(Review, review_id).comment is None


def test_new_review_requires_text_comment(client, world, listing, completed_review):
    response = client.post(f"{BASE}/{listing}/reviews", headers=world.tenant.headers,
                           json=dict(completed_review, comment=None))
    assert response.status_code == 422
