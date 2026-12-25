"""Exercise real row locks via the Phase 2D PostgreSQL blocking observer."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event

from test_application_decisions import apply, calendar, decide, race, state, submit
from test_auth import account
from test_properties import BASE, world
from test_property_integrity import snapshot


def edit(client, world, **fields):
    return client.put(f"{BASE}/{world.ids['LIVE']}", headers=world.owner.headers, json=fields)


def expire(pid):
    from app.main import expire_property
    return SimpleNamespace(status_code=200 if expire_property(pid) else 204)


def due(pid):
    from app.core.database import SessionLocal
    from app.models import Property
    with SessionLocal.begin() as db:
        db.get(Property, pid).expires_at = datetime.utcnow() - timedelta(seconds=1)


def notices(pid, kind):
    from app.core.database import SessionLocal
    from app.models import Notification
    with SessionLocal() as db:
        rows = db.query(Notification).filter_by(related_id=pid, type=kind)
        return sorted(n.user_id for n in rows)


def test_correct_and_resubmit(client, world):
    pid = world.ids['PENDING_REVIEW']
    path = f"{BASE}/{pid}"
    owner, admin = world.owner.headers, world.admin.headers
    assert client.put(path + "/reject", headers=admin).status_code == 200
    assert client.put(path + "/submit", headers=owner).status_code == 400
    assert client.put(path, headers=owner, json={"title": "Apartment"}).json()["status"] == "REJECTED"
    assert client.put(path, headers=owner, json={"title": "Corrected"}).json()["status"] == "DRAFT"
    assert client.put(path + "/approve", headers=admin).status_code == 400
    assert client.put(path + "/submit", headers=owner).status_code == 200
    assert client.put(path + "/approve", headers=admin).status_code == 200
    assert client.get(path).json()["title"] == "Corrected"
    assert snapshot(pid)["version"] == 5
    for kind, actor in (("REJECTED", world.owner), ("REVIEW", world.admin), ("APPROVED", world.owner)):
        assert notices(pid, "PROPERTY_" + kind) == [actor.id]


def test_stale_moderation_and_edits(client, world):
    pid = world.ids["PENDING_REVIEW"]
    admin, owner = world.admin.headers, world.owner.headers
    queue = "/api/admin/properties/pending"
    assert "version" not in client.get(queue, headers=admin).json()[0]
    version = client.get(queue + "?include_version=true", headers=admin).json()[0]["version"]
    path = f"{BASE}/{pid}"
    assert client.put(path, params={"version": version}, headers=owner, json={"city": "New"}).status_code == 200
    before = state()
    assert client.put(path + "?version=1", headers=owner, json={"city": "Old"}).status_code == 409
    assert client.put(path + "/approve?version=1", headers=admin).status_code == 409
    route = f"/api/admin/properties/{pid}/status"
    assert client.put(route + "?version=1", headers=admin, json={"status": "PUBLISHED"}).status_code == 409
    assert state() == before
    assert client.get(f"{BASE}/me/managed/{pid}?include_version=true", headers=owner).json()["version"] == 2
    assert client.put(route + "?version=2", headers=admin, json={"status": "PUBLISHED"}).status_code == 200


@pytest.mark.parametrize("expired", [True, False])
def test_terms_changed(client, world, account, expired):
    from app.core.database import SessionLocal
    from app.models import RentalApplication

    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}"
    rival = account()
    submit(client, world)
    submit(client, world, rival)
    if expired:
        due(pid)
        assert expire(pid).status_code == 200
    before = state()
    assert edit(client, world, rent=50000).status_code == 200
    assert state() == before
    assert edit(client, world, rent=60000).json()["status"] == ("DRAFT" if expired else "PENDING_REVIEW")
    assert client.get(path).status_code == 404
    assert client.put(path + "/renew", headers=world.owner.headers).status_code == 400
    assert apply(client, world).status_code == 404
    with SessionLocal() as db:
        rows = db.query(RentalApplication).all()
        assert len(rows) == 2
        assert all(r.status == "REJECTED" and r.version == 2 and r.decided_at
                   and r.decision_reason == "PROPERTY_TERMS_CHANGED" for r in rows)
    assert notices(pid, "APPLICATION_STATUS") == sorted([world.tenant.id, rival.id])
    if expired:
        assert client.put(path + "/submit", headers=world.owner.headers).status_code == 200
    assert notices(pid, "PROPERTY_REVIEW") == [world.admin.id]
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200
    assert apply(client, world).status_code == 201


def test_images_are_material(client, world, monkeypatch):
    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}"
    submit(client, world)
    monkeypatch.setattr("cloudinary.uploader.upload", lambda *a, **k: {"secure_url": "https://example.org/p"})
    result = client.post(path + "/images", headers=world.owner.headers,
                         files=[("files", ("image.jpg", b"test"))] * 2)
    images = result.json()["images"]
    assert len(images) == 2 and snapshot(pid)["version"] == 2
    assert notices(pid, "APPLICATION_STATUS") == [world.tenant.id]
    assert client.get(path).status_code == 404
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200
    submit(client, world)
    assert client.delete(path + f"/images/{images[0]['id']}", headers=world.owner.headers).status_code == 204
    assert snapshot(pid)["version"] == 4 and client.get(path).status_code == 404
    assert notices(pid, "APPLICATION_STATUS") == [world.tenant.id] * 2


def test_upload_rechecks_after_external_io(client, world, monkeypatch):
    pid = world.ids["LIVE"]

    def upload(*args, **kwargs):
        due(pid)
        return {"secure_url": "https://example.org/p"}

    monkeypatch.setattr("cloudinary.uploader.upload", upload)
    result = client.post(f"{BASE}/{pid}/images", headers=world.owner.headers,
                         files={"files": ("image.jpg", b"test")})
    assert result.status_code == 409
    assert client.get(f"{BASE}/me/managed/{pid}", headers=world.owner.headers).json()["images"] == []


@pytest.mark.parametrize("renew_first", [True, False])
def test_expire_renew(client, world, monkeypatch, renew_first):
    pid = world.ids["LIVE"]
    aid = submit(client, world)
    due(pid)
    before = snapshot(pid)

    def renew():
        return client.put(f"{BASE}/{pid}/renew", headers=world.owner.headers)

    if renew_first:
        assert race(monkeypatch, renew, lambda: expire(pid)) == (200, 204)
    else:
        assert race(monkeypatch, lambda: expire(pid), renew) == (200, 200)
    assert notices(pid, "PROPERTY_EXPIRED") == ([] if renew_first else [world.owner.id])
    assert notices(pid, "PROPERTY_RENEWED") == [world.owner.id]
    assert snapshot(pid)["version"] == before["version"] + (1 if renew_first else 2)
    assert client.get(f"{BASE}/{pid}").status_code == 200
    assert decide(client, world, aid).status_code == 200


@pytest.mark.parametrize("approval_first", [True, False])
def test_expire_approval(client, world, monkeypatch, approval_first):
    from app import property_lifecycle
    pid = world.ids["LIVE"]
    aid = submit(client, world)

    def approve():
        return decide(client, world, aid)

    if approval_first:
        # The worker reaches the cutoff after approval obtains the listing.
        cutoff = snapshot(pid)["expires_at"]
        monkeypatch.setattr(property_lifecycle, "datetime", SimpleNamespace(utcnow=lambda: cutoff))
        assert race(monkeypatch, approve, lambda: expire(pid)) == (200, 204)
        assert snapshot(pid)["status"] == "RENTED" and len(state()["rentals"]) == 1
        assert notices(pid, "PROPERTY_EXPIRED") == []
    else:
        due(pid)
        assert race(monkeypatch, lambda: expire(pid), approve) == (200, 404)
        assert snapshot(pid)["status"] == "EXPIRED" and not state()["rentals"]
        assert notices(pid, "PROPERTY_EXPIRED") == [world.owner.id]


def test_two_schedulers(world, monkeypatch):
    from app.main import check_expired_properties
    pid = world.ids["OVERDUE"]

    def worker():
        check_expired_properties()
        return SimpleNamespace(status_code=200)

    assert race(monkeypatch, worker, worker) == (200, 200)
    assert notices(pid, "PROPERTY_EXPIRED") == [world.owner.id]
    assert snapshot(pid)["status"] == "EXPIRED" and snapshot(pid)["version"] == 2


@pytest.mark.parametrize("approval", [True, False])
@pytest.mark.parametrize("edit_first", [True, False])
def test_edit_vs_application(client, world, monkeypatch, approval, edit_first):
    pid = world.ids["LIVE"]
    aid = submit(client, world) if approval else None

    def action():
        return decide(client, world, aid) if approval else apply(client, world)

    def change():
        return edit(client, world, rent=70000)

    if edit_first:
        assert race(monkeypatch, change, action) == (200, 409 if approval else 404)
    elif approval:
        assert race(monkeypatch, action, change) == (200, 409)
        assert snapshot(pid)["status"] == "RENTED" and snapshot(pid)["rent"] == 50000
        assert client.put(f"{BASE}/{pid}/renew", headers=world.owner.headers).status_code == 409
        return
    else:
        assert race(monkeypatch, action, change) == (201, 200)
    assert snapshot(pid)["status"] == "PENDING_REVIEW" and not state()["rentals"]
    assert notices(pid, "APPLICATION_STATUS") == ([world.tenant.id] if approval or not edit_first else [])


@pytest.mark.parametrize("publish", [True, False])
def test_simultaneous_moderation(client, world, monkeypatch, publish):
    pid = world.ids["PENDING_REVIEW"]
    admin = world.admin.headers

    def approve():
        return client.put(f"{BASE}/{pid}/approve", headers=admin)

    def reject():
        return client.put(f"/api/admin/properties/{pid}/status", headers=admin, json={"status": "REJECTED"})

    assert race(monkeypatch, *((approve, reject) if publish else (reject, approve))) == (200, 400)
    assert snapshot(pid)["status"] == ("PUBLISHED" if publish else "REJECTED")
    assert len(state()["notifications"]) == 1


@pytest.mark.parametrize("hold_first", [True, False])
def test_legacy_hold_publication(client, world, monkeypatch, hold_first):
    from app import models, property_policy
    from app.core.database import SessionLocal
    pid = world.ids["PENDING_REVIEW"]
    path = f"{BASE}/{pid}"

    def hold():
        with SessionLocal.begin() as db:
            property_policy.lock_property(db, pid)
            db.add(models.LegacyRentalCase(property_id=pid, issue="UNMATCHED_RENTED"))
        return SimpleNamespace(status_code=200)

    def publish():
        return client.put(path + "/approve", headers=world.admin.headers)

    if hold_first:
        assert race(monkeypatch, hold, publish) == (200, 409)
        assert not state()["notifications"]
    else:
        assert race(monkeypatch, publish, hold) == (200, 200)
        due(pid)
        assert expire(pid).status_code == 204
    assert client.get(path).status_code == 404
    assert client.put(path, headers=world.owner.headers, json={"title": "Changed"}).status_code == 409
    assert client.put(path + "/renew", headers=world.owner.headers).status_code == 409


@pytest.mark.parametrize("scheduler", [True, False])
def test_notice_insert_rollback(client, world, monkeypatch, scheduler):
    from app.core.database import engine
    from app.routers import notifications
    pid = world.ids["LIVE"]
    submit(client, world)
    if scheduler:
        due(pid)
    before = state()
    push = AsyncMock()
    monkeypatch.setattr(notifications.manager, "send_personal_message", push)

    def fail(conn, cursor, statement, *args):
        if statement.startswith("INSERT INTO notifications"):
            raise RuntimeError("injected failure")

    event.listen(engine, "before_cursor_execute", fail)
    try:
        if scheduler:
            with pytest.raises(RuntimeError, match="injected failure"):
                expire(pid)
        else:
            assert edit(client, world, title="Changed").status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", fail)
    assert state() == before
    push.assert_not_awaited()


def test_delivery_failure_after_commit(client, world, monkeypatch):
    from app.routers import notifications
    submit(client, world)
    seen = []

    def fail(*args):
        seen.append(state())
        raise OSError("offline")

    monkeypatch.setattr(notifications.manager, "send_personal_message", AsyncMock(side_effect=fail))
    assert edit(client, world, title="Changed").status_code == 200
    assert len(state()["notifications"]) == 3
    assert seen == [state(), state()]


@pytest.mark.parametrize("status", ["RENTED", "SUSPENDED", "ARCHIVED"])
def test_restricted_listing(client, world, status):
    path = f"{BASE}/{world.ids[status]}"
    owner = world.owner.headers
    before = state()
    assert client.put(path, headers=owner, json={"rent": 1}).status_code == 400
    assert client.put(path + "/renew", headers=owner).status_code == 400
    assert client.put(path + "/submit", headers=owner).status_code == 400
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 400
    assert client.delete(path, headers=owner).status_code == 400
    assert state() == before


def test_active_rental_overrides_inconsistent_listing_status(client, world):
    from app.core.database import SessionLocal
    from app.models import Property
    pid = world.ids["LIVE"]
    assert decide(client, world, submit(client, world)).status_code == 200
    with SessionLocal.begin() as db:
        db.get(Property, pid).status = "PENDING_REVIEW"
    path = f"{BASE}/{pid}"
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 409
    queue = client.get("/api/admin/properties/pending", headers=world.admin.headers)
    assert pid not in [row["id"] for row in queue.json()]
    with SessionLocal.begin() as db:
        db.get(Property, pid).status = "PUBLISHED"
    due(pid)
    before = state()
    assert expire(pid).status_code == 204
    assert client.put(path + "/renew", headers=world.owner.headers).status_code == 409
    assert edit(client, world, rent=1).status_code == 409
    assert state() == before


def test_scheduler_push_after_commit(world, monkeypatch):
    import asyncio
    from app.main import check_expired_properties
    from app.routers import notifications
    pid = world.ids["OVERDUE"]
    seen = []

    delivered = asyncio.Event()

    def offline(payload, user_id):
        seen.append((snapshot(pid)["status"], notices(pid, "PROPERTY_EXPIRED"), user_id))
        delivered.set()
        raise OSError("offline")

    async def run():
        loop = asyncio.get_running_loop()
        await asyncio.to_thread(check_expired_properties, loop)
        await asyncio.to_thread(check_expired_properties, loop)
        await asyncio.wait_for(delivered.wait(), timeout=5)

    monkeypatch.setattr(notifications.manager, "send_personal_message", AsyncMock(side_effect=offline))
    asyncio.run(run())
    assert seen == [("EXPIRED", [world.owner.id], world.owner.id)]
