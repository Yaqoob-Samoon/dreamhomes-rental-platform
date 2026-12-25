"""Policy checks use only the disposable cluster initialized by client."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

BASE = "/api/properties"
FIELDS = dict(title="Apartment", description="Sunny", property_type="Apartment",
              location="Central", city="Karachi", rent=50000, bedrooms=2,
              bathrooms=1, area=900)
APPLICATION = {"move_in_date": "2030-01-01T00:00:00", "occupants": 2}
REVIEW = {"rating": 5, "comment": "Great"}
HIDDEN = ["DRAFT", "PENDING_REVIEW", "REJECTED", "SUSPENDED", "RENTED",
          "ARCHIVED", "EXPIRED", "OVERDUE"]


@pytest.fixture
def world(client, monkeypatch):
    from app import models
    from app.core.database import SessionLocal
    from app.core.security import create_access_token

    monkeypatch.setattr("app.outbox.send_email_sync", Mock(return_value=True))
    with SessionLocal() as db:
        def actor(name, role):
            email = f"{name}@example.com"
            user = models.User(name=name, email=email, role=role, is_verified=True)
            db.add(user)
            db.flush()
            token = create_access_token({"sub": email, "role": role})
            return SimpleNamespace(id=user.id, token=token,
                                   headers={"Authorization": f"Bearer {token}"})

        owner = actor("owner", "LANDLORD")
        tenant = actor("renter", "TENANT")
        other = actor("other", "LANDLORD")
        admin = actor("moderator", "ADMIN")
        ids = {}
        for state in [*HIDDEN, "LEGACY", "LIVE"]:
            days = {"LIVE": 1, "OVERDUE": -1}.get(state)
            listing = models.Property(
                **FIELDS, landlord_id=owner.id,
                status="PUBLISHED" if state in ("LIVE", "LEGACY", "OVERDUE") else state,
                expires_at=datetime.utcnow() + timedelta(days=days) if days else None,
            )
            db.add(listing)
            db.flush()
            ids[state] = listing.id
        db.commit()
    return SimpleNamespace(owner=owner, tenant=tenant, other=other, admin=admin, ids=ids)


def ids(response):
    assert response.status_code == 200
    return {p["id"] for p in response.json()}


@pytest.mark.parametrize("state", HIDDEN)
def test_hidden_listing(client, world, state):
    pid = world.ids[state]
    path = f"{BASE}/{pid}"
    for headers in ({}, world.tenant.headers, world.other.headers):
        assert client.get(path, headers=headers).status_code == 404
        assert client.get(path + "/reviews", headers=headers).status_code == 404
    assert client.get(f"{BASE}/me/managed/{pid}", headers=world.owner.headers).status_code == 200
    for url, body in [(path + "/favorite", None), (path + "/reviews", dict(REVIEW, rental_id=1, version=1)),
                      (path + "/inquire", {"message": "Hello"}),
                      (f"/api/applications/{pid}", APPLICATION)]:
        assert client.post(url, json=body, headers=world.tenant.headers).status_code == 404


def test_discovery(client, world):
    visible = {world.ids["LIVE"], world.ids["LEGACY"]}
    assert ids(client.get(BASE + "/?city=Karachi")) == visible
    for pid in visible:
        assert client.get(f"{BASE}/{pid}").status_code == 200
        assert client.get(f"{BASE}/{pid}/reviews").status_code == 200
    assert ids(client.get(BASE + "/me/managed", headers=world.owner.headers)) == set(world.ids.values())
    assert ids(client.get(BASE + "/me/managed", headers=world.other.headers)) == set()
    for body in [{"message": "Karachi"}, {"message": "best", "context_ids": [world.ids["DRAFT"]]}]:
        res = client.post(BASE + "/assistant/chat", json=body)
        assert res.status_code == 200
        assert {p["id"] for p in res.json()["properties"]} <= visible


@pytest.mark.parametrize("who,code", [("other", 403), ("tenant", 403), ("admin", 403), (None, 401)])
def test_management_denied(client, world, who, code):
    headers = getattr(world, who).headers if who else {}
    pid = world.ids["DRAFT"]
    path = f"{BASE}/{pid}"
    for method, url, kwargs in [
        ("GET", f"{BASE}/me/managed/{pid}", {}),
        ("PUT", path, {"json": {"rent": 42}}), ("DELETE", path, {}),
        ("POST", path + "/images", {"files": {"files": ("a.jpg", b"test")}}),
        ("DELETE", path + "/images/1", {}), ("PUT", path + "/submit", {}),
        ("PUT", f"{BASE}/{world.ids['EXPIRED']}/renew", {}),
    ]:
        assert client.request(method, url, headers=headers, **kwargs).status_code == code, url


def test_owner_edits_images_and_deletes(client, world, monkeypatch):
    headers = world.owner.headers
    path = f"{BASE}/{world.ids['DRAFT']}"
    assert client.put(path, headers=headers, json={"rent": 42}).json()["rent"] == 42
    upload = Mock(return_value={"secure_url": "https://example.com/test.jpg"})
    monkeypatch.setattr("cloudinary.uploader.upload", upload)
    result = client.post(path + "/images", headers=headers, files={"files": ("a.jpg", b"test")})
    assert result.status_code == 201
    upload.assert_called_once()
    image = result.json()["images"][0]["id"]
    wrong = f"{BASE}/{world.ids['LIVE']}/images/{image}"
    assert client.delete(wrong, headers=headers).status_code == 404
    assert client.delete(f"{path}/images/{image}", headers=headers).status_code == 204
    assert client.delete(path, headers=headers).status_code == 204
    assert client.get(f"{BASE}/me/managed/{world.ids['DRAFT']}", headers=headers).status_code == 404


@pytest.mark.parametrize("field,value", [("status", "PUBLISHED"), ("landlord_id", 999),
                                         ("expires_at", None), ("published_at", None)])
def test_protected_fields(client, world, field, value):
    headers = world.owner.headers
    path = f"{BASE}/{world.ids['DRAFT']}"
    assert client.put(path, headers=headers, json={field: value, "rent": 1}).status_code == 422
    assert client.post(BASE + "/", headers=headers, json={**FIELDS, field: value}).status_code == 422
    assert client.get(path).status_code == 404


def test_lifecycle(client, world):
    owner, admin = world.owner.headers, world.admin.headers
    created = client.post(BASE + "/", headers=owner, json=FIELDS)
    assert created.status_code == 201
    pid = created.json()["id"]
    path = f"{BASE}/{pid}"
    status = f"/api/admin/properties/{pid}/status"
    assert client.put(path + "/approve", headers=admin).status_code == 400
    assert client.put(path + "/renew", headers=owner).status_code == 400
    assert client.put(path + "/submit", headers=owner).status_code == 200
    assert client.put(path + "/submit", headers=owner).status_code == 400
    assert pid in ids(client.get("/api/admin/properties/pending", headers=admin))
    assert client.put(path + "/approve", headers=owner).status_code == 403
    assert client.put(status, headers=admin, json={"status": "RENTED"}).status_code == 422
    assert client.put(status, headers=admin, json={"status": "PUBLISHED"}).status_code == 200
    assert client.get(path).status_code == 200
    from app.core.database import SessionLocal
    from app.models import Property
    with SessionLocal() as db:
        listing = db.get(Property, pid)
        assert listing.expires_at - listing.published_at == timedelta(days=30)
    assert client.put(path + "/reject", headers=admin).status_code == 400
    assert client.put(f"{BASE}/{world.ids['EXPIRED']}/renew", headers=owner).status_code == 200


def test_historical_records_and_stale_favorites(client, world):
    from app.core.database import SessionLocal
    from app.models import Property

    tenant = world.tenant.headers
    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}"
    assert client.post(path + "/inquire", headers=tenant, json={"message": "Hi"}).status_code == 201
    assert client.post(path + "/reviews", headers=tenant, json=REVIEW).status_code == 422
    from app.models import Review
    with SessionLocal.begin() as db:
        db.add(Review(property_id=pid, tenant_id=world.tenant.id, **REVIEW))
    assert client.get(path + "/reviews").json()[0]["verification"] == "LEGACY_UNVERIFIED"
    assert client.post(path + "/favorite", headers=tenant).status_code == 200
    assert ids(client.get(BASE + "/recommendations/me", headers=tenant)) == {world.ids["LEGACY"]}
    app = client.post(f"/api/applications/{pid}", headers=tenant, json=APPLICATION)
    assert app.status_code == 201
    with SessionLocal() as db:
        db.get(Property, pid).status = "RENTED"
        db.commit()
    assert ids(client.get(BASE + "/me/favorites", headers=tenant)) == set()
    assert ids(client.get(BASE + "/recommendations/me", headers=tenant)) == {world.ids["LEGACY"]}
    assert client.post(path + "/favorite", headers=tenant).json()["is_favorite"] is False
    assert ids(client.get("/api/applications/me", headers=tenant)) == {app.json()["id"]}
    assert ids(client.get("/api/applications/managed", headers=world.owner.headers)) == {app.json()["id"]}
    assert ids(client.get("/api/applications/managed", headers=world.other.headers)) == set()


def test_roles_and_blocked_accounts(client, world):
    pid = world.ids["LIVE"]
    for headers, code in [({}, 401), (world.other.headers, 403)]:
        for path, data in [(f"/api/applications/{pid}", APPLICATION),
                           (f"{BASE}/{pid}/reviews", REVIEW), (f"{BASE}/{pid}/inquire", {"message": "Hi"})]:
            assert client.post(path, headers=headers, json=data).status_code == code
    for actor in [world.owner, world.tenant]:
        assert client.put(f"/api/admin/users/{actor.id}/block", headers=world.admin.headers).status_code == 200
    assert client.put(f"{BASE}/{pid}", headers=world.owner.headers, json={"rent": 42}).status_code == 403
    assert client.post(f"{BASE}/{pid}/favorite", headers=world.tenant.headers).status_code == 403
    assert client.post(f"/api/applications/{pid}", headers=world.tenant.headers, json=APPLICATION).status_code == 403


def test_property_chat_requires_owner_and_preserves_thread(client, world):
    from app.core.database import SessionLocal
    from app.models import Property

    pid, owner, tenant = world.ids["LIVE"], world.owner, world.tenant
    with client.websocket_connect("/api/chat/ws", params={"token": tenant.token}) as socket:
        for listing, recipient in [(world.ids["DRAFT"], owner), (pid, world.other),
                                   (world.ids["OVERDUE"], owner), (999999, owner)]:
            socket.send_json({"property_id": listing, "receiver_id": recipient.id, "message": "invalid"})
            assert socket.receive_json() == {"type": "property_unavailable"}
        socket.send_json({"property_id": pid, "receiver_id": owner.id, "message": "first"})
        assert socket.receive_json()["property_id"] == pid

    with SessionLocal() as db:
        db.get(Property, pid).status = "EXPIRED"
        db.commit()
    with client.websocket_connect("/api/chat/ws", params={"token": owner.token}) as socket:
        socket.send_json({"property_id": pid, "receiver_id": tenant.id, "message": "reply"})
        assert socket.receive_json()["message"] == "reply"
    with client.websocket_connect("/api/chat/ws", params={"token": world.other.token}) as socket:
        socket.send_json({"property_id": pid, "receiver_id": owner.id, "message": "unrelated"})
        assert socket.receive_json() == {"type": "property_unavailable"}
    history = f"/api/chat/history/{owner.id}"
    assert [m["message"] for m in client.get(history, headers=tenant.headers).json()] == ["first", "reply"]
    assert client.get(history, headers=world.other.headers).json() == []
    assert client.delete(f"{BASE}/{pid}", headers=owner.headers).status_code == 409


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_moderation_access(client, world, decision):
    pid = world.ids["PENDING_REVIEW"]
    path = f"{BASE}/{pid}/{decision}"
    assert client.put(path).status_code == 401
    assert client.put(path, headers=world.tenant.headers).status_code == 403
    assert client.put(path, headers=world.owner.headers).status_code == 403
    assert client.put(path, headers=world.admin.headers).status_code == 200
    expected = 200 if decision == "approve" else 404
    assert client.get(f"{BASE}/{pid}").status_code == expected


def test_approval_requires_current_available_listing(client, world):
    from app.core.database import SessionLocal
    from app.models import Property

    pid = world.ids["LIVE"]
    app = client.post(f"/api/applications/{pid}", headers=world.tenant.headers, json=APPLICATION)
    path = f"/api/applications/{app.json()['id']}/status"
    decision = {"status": "APPROVED"}
    assert client.put(path, headers=world.other.headers, json=decision).status_code == 403
    with SessionLocal() as db:
        db.get(Property, pid).status = "EXPIRED"
        db.commit()
    assert client.put(path, headers=world.owner.headers, json=decision).status_code == 404
    assert client.delete(f"{BASE}/{pid}", headers=world.owner.headers).status_code == 409
    assert client.get("/api/applications/me", headers=world.tenant.headers).json()[0]["status"] == "PENDING"
    assert client.put(f"{BASE}/{pid}/renew", headers=world.owner.headers).status_code == 200
    assert client.put(path, headers=world.owner.headers, json=decision).status_code == 200
    assert client.get(f"{BASE}/{pid}").status_code == 404
    assert client.get("/api/applications/me", headers=world.tenant.headers).json()[0]["status"] == "APPROVED"


def test_anonymous_and_role_limits(client, world):
    pid = world.ids["LIVE"]
    assert client.post(f"{BASE}/{pid}/favorite").status_code == 401
    assert client.get(f"{BASE}/me/favorites").status_code == 401
    assert client.get(f"{BASE}/recommendations/me").status_code == 401
    assert client.get(f"{BASE}/recommendations/me", headers=world.owner.headers).status_code == 403
    assert client.post(BASE + "/", headers=world.tenant.headers, json=FIELDS).status_code == 403
    assert client.get("/api/admin/properties/pending", headers=world.owner.headers).status_code == 403
    assert client.get(f"{BASE}/me/managed/{pid}", headers=world.other.headers).status_code == 403
    assert client.get(f"{BASE}/me/managed/{pid}", headers=world.owner.headers).json()["title"] == FIELDS["title"]


def test_expiry_cutoff(client, world, monkeypatch):
    from app import property_policy
    from app.core.database import SessionLocal
    from app.models import Property

    pid = world.ids["LIVE"]
    with SessionLocal() as db:
        cutoff = db.get(Property, pid).expires_at
    clock = Mock()
    clock.utcnow.return_value = cutoff
    monkeypatch.setattr(property_policy, "datetime", clock)
    assert client.get(f"{BASE}/{pid}").status_code == 404
    assert ids(client.get(BASE + "/")) == {world.ids["LEGACY"]}


def test_signed_in_favorites_and_listing_isolation(client, world):
    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}/favorite"
    assert client.post(path, headers=world.other.headers).json()["is_favorite"] is True
    assert ids(client.get(BASE + "/me/favorites", headers=world.other.headers)) == {pid}
    assert ids(client.get(BASE + "/me/favorites", headers=world.tenant.headers)) == set()
    assert client.post(path, headers=world.other.headers).json()["is_favorite"] is False
