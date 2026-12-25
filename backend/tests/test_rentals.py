"""Participant commands against the isolated PostgreSQL cluster."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from test_application_decisions import calendar, decide, race, state, submit
from test_auth import account
from test_properties import BASE, REVIEW, world
from test_property_integrity import snapshot

API = "/api/rentals"
MIDNIGHT = datetime(2030, 12, 31, 19, tzinfo=timezone.utc)


def reserve(client, world):
    assert decide(client, world, submit(client, world)).status_code == 200
    return client.get(API + "/me", headers=world.tenant.headers).json()[0]["id"]


@pytest.fixture
def rid(client, world, monkeypatch):
    monkeypatch.setattr("app.routers.rentals.utcnow", lambda: MIDNIGHT)
    return reserve(client, world)


def act(client, actor, rid, action, version, **kw):
    return client.put(f"{API}/{rid}/{action}", headers=actor.headers, json=dict(version=version, **kw))


def review(client, world, rid, version=3, actor=None, **kw):
    return client.post(f"{BASE}/{world.ids['LIVE']}/reviews", headers=(actor or world.tenant).headers,
                       json={**REVIEW, "rental_id": rid, "version": version, **kw})


def confirm(client, world, rid):
    assert act(client, world.owner, rid, "confirm", 1).json()["status"] == "RESERVED"
    assert act(client, world.tenant, rid, "confirm", 2).json()["status"] == "CONFIRMED"


def relist(client, world):
    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}"
    assert snapshot(pid)["status"] == "DRAFT"
    assert client.get(path).status_code == 404
    assert client.put(path + "/renew", headers=world.owner.headers).status_code == 400
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 400
    assert client.put(path + "/submit", headers=world.owner.headers).status_code == 200
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200


def test_participant_privacy(client, world, rid, account):
    path = f"{API}/{rid}"
    assert client.get(path).status_code == 401
    for actor in (world.tenant, world.owner):
        detail = client.get(path, headers=actor.headers)
        assert detail.headers["cache-control"] == "no-store"
        assert client.get(API + "/me", headers=actor.headers).json() == [detail.json()]
        assert detail.json()["agreed_rent"] == "50000.00"
        assert detail.json()["move_in_date"] == "2031-01-01"
        assert not {"tenant_id", "landlord_id", "email", "phone", "tenant", "landlord"} & detail.json().keys()
    outsider = account()
    for actor in (outsider, world.other):
        assert client.get(API + "/me", headers=actor.headers).json() == []
        assert client.get(path, headers=actor.headers).status_code == 404
        for action in ("confirm", "complete", "cancel"):
            kw = {"reason": "no"} if action == "cancel" else {}
            assert act(client, actor, rid, action, 1, **kw).status_code == 404
    assert client.get(path, headers=world.admin.headers).status_code == 403
    assert act(client, world.admin, rid, "confirm", 1).status_code == 403
    assert review(client, world, rid, 1, outsider).status_code == 404
    assert review(client, world, rid, 1, world.owner).status_code == 403
    assert client.put(f"/api/admin/users/{world.tenant.id}/block", headers=world.admin.headers).status_code == 200
    assert act(client, world.tenant, rid, "confirm", 1).status_code == 403
    assert client.get(path, headers=world.tenant.headers).status_code == 403


def test_boundary_and_versions(client, world, rid, monkeypatch):
    before = state()
    with monkeypatch.context() as patch:
        patch.setattr("app.routers.rentals.utcnow", lambda: MIDNIGHT - timedelta(microseconds=1))
        for actor in (world.owner, world.tenant):
            assert act(client, actor, rid, "confirm", 1).status_code == 409
    assert act(client, world.tenant, rid, "complete", 1).status_code == 409
    assert review(client, world, rid, 1).status_code == 409
    assert act(client, world.owner, rid, "confirm", True).status_code == 422
    assert client.put(f"{API}/{rid}/confirm", headers=world.owner.headers, json={}).status_code == 422
    assert state() == before
    result = act(client, world.tenant, rid, "confirm", 1).json()
    assert result["tenant_confirmed_at"] and result["confirmed_at"] is None and result["version"] == 2
    assert act(client, world.tenant, rid, "confirm", 2).status_code == 409
    assert act(client, world.owner, rid, "confirm", 1).status_code == 409
    assert act(client, world.owner, rid, "confirm", 2).json()["status"] == "CONFIRMED"
    assert act(client, world.tenant, rid, "cancel", 3, reason="no").status_code == 409
    assert review(client, world, rid, 2).status_code == 409


@pytest.mark.parametrize("by_owner", [True, False])
def test_cancel(client, world, rid, by_owner):
    actor = world.owner if by_owner else world.tenant
    for kw in ({}, {"reason": " \t "}, {"reason": "x\x00"}, {"reason": "x" * 1001}):
        assert act(client, actor, rid, "cancel", 1, **kw).status_code == 422
    result = act(client, actor, rid, "cancel", 1, reason="  private  ").json()
    assert result["cancellation_reason"] == "private" and result["status"] == "CANCELLED"
    assert result["version"] == 2 and result["cancelled_at"] and not result["confirmed_at"]
    assert "private" not in str(state()["notifications"])
    before = state()
    for action in ("confirm", "complete", "cancel"):
        kw = {"reason": "again"} if action == "cancel" else {}
        assert act(client, actor, rid, action, 2, **kw).status_code == 409
    assert review(client, world, rid, 2).status_code == 409
    assert state() == before
    relist(client, world)


def test_repeat_cycles_and_legacy(client, world, rid):
    from app.models import Review
    from app.core.database import SessionLocal
    pid = world.ids["LIVE"]
    with SessionLocal.begin() as db:
        db.add(Review(property_id=pid, tenant_id=world.tenant.id, **REVIEW))
    confirm(client, world, rid)
    assert act(client, world.tenant, rid, "complete", 3).json()["status"] == "CONFIRMED"
    assert act(client, world.tenant, rid, "complete", 4).status_code == 409
    assert snapshot(pid)["status"] == "RENTED"
    result = act(client, world.owner, rid, "complete", 4).json()
    assert result["status"] == "COMPLETED" and result["version"] == 5
    assert result["completed_at"] and result["tenant_completed_at"] and result["landlord_completed_at"]
    relist(client, world)
    path = f"{BASE}/{pid}"
    assert client.put(path, headers=world.owner.headers, json={"rent": 60000}).status_code == 200
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200
    second = reserve(client, world)
    assert second != rid
    assert review(client, world, rid, 5).status_code == 201
    assert client.get(f"{API}/{rid}", headers=world.owner.headers).json() == result
    confirm(client, world, second)
    assert review(client, world, second).status_code == 201
    assert client.get(path + "/reviews").status_code == 404
    assert act(client, world.owner, second, "complete", 3).status_code == 200
    assert act(client, world.tenant, second, "complete", 4).status_code == 200
    relist(client, world)
    assert sorted(r["verification"] for r in client.get(path + "/reviews").json()) == [
        "LEGACY_UNVERIFIED", "VERIFIED", "VERIFIED"]
    before = state()
    assert act(client, world.owner, rid, "complete", 5).status_code == 409
    assert act(client, world.owner, rid, "cancel", 5, reason="no").status_code == 409
    assert act(client, world.owner, rid, "confirm", 5).status_code == 409
    assert state() == before


@pytest.mark.parametrize("action", ["confirm", "complete"])
def test_concurrent_acknowledgments(client, world, rid, monkeypatch, action):
    version = 1
    if action == "complete":
        confirm(client, world, rid)
        version = 3
    assert race(monkeypatch, lambda: act(client, world.tenant, rid, action, version),
                lambda: act(client, world.owner, rid, action, version)) == (200, 409)
    result = act(client, world.owner, rid, action, version + 1).json()
    assert result["status"] == ("CONFIRMED" if action == "confirm" else "COMPLETED")
    assert result["version"] == version + 2


@pytest.mark.parametrize("cancel_first", [True, False])
def test_cancel_vs_confirmation(client, world, rid, monkeypatch, cancel_first):
    assert act(client, world.owner, rid, "confirm", 1).status_code == 200

    def cancel():
        return act(client, world.owner, rid, "cancel", 2, reason="changed plans")

    def finish():
        return act(client, world.tenant, rid, "confirm", 2)

    commands = (cancel, finish) if cancel_first else (finish, cancel)
    assert race(monkeypatch, *commands) == (200, 409)
    result = client.get(f"{API}/{rid}", headers=world.tenant.headers).json()
    assert result["status"] == ("CANCELLED" if cancel_first else "CONFIRMED")
    assert snapshot(world.ids["LIVE"])["status"] == ("DRAFT" if cancel_first else "RENTED")


def test_duplicate_reviews(client, world, rid, monkeypatch):
    from app.models import Review
    from app.core.database import SessionLocal
    confirm(client, world, rid)
    assert race(monkeypatch, lambda: review(client, world, rid), lambda: review(client, world, rid)) == (201, 409)
    with SessionLocal() as db:
        assert db.query(Review).one().rental_id == rid
    assert review(client, world, rid, comment="x\x00").status_code == 422
    for i in (0, 6, True):
        assert review(client, world, rid, rating=i).status_code == 422
    for changes, code in [({}, "23505"), ({"tenant_id": world.other.id}, "23503"),
                          ({"property_id": world.ids["LEGACY"]}, "23503")]:
        values = dict(property_id=world.ids["LIVE"], tenant_id=world.tenant.id, rental_id=rid,
                      verification="VERIFIED", **REVIEW)
        with pytest.raises(IntegrityError) as err, SessionLocal.begin() as db:
            if changes:
                db.query(Review).filter_by(rental_id=rid).update(changes)
            else:
                db.add(Review(**values))
        assert err.value.orig.pgcode == code


def test_hold(client, world, rid):
    from app.models import LegacyRentalCase
    from app.core.database import SessionLocal
    confirm(client, world, rid)
    with SessionLocal.begin() as db:
        db.add(LegacyRentalCase(property_id=world.ids["LIVE"], issue="UNMATCHED_RENTED"))
    before = state()
    assert review(client, world, rid).status_code == 409
    assert act(client, world.tenant, rid, "complete", 3).status_code == 409
    assert state() == before


@pytest.mark.parametrize("action", ["cancel", "complete", "review"])
@pytest.mark.parametrize("failure", ["insert", "commit", "delivery"])
def test_failure_boundaries(client, world, rid, monkeypatch, action, failure):
    from app.core.database import SessionLocal, engine
    from app.models import Review
    from app.routers import notifications
    if action != "cancel":
        confirm(client, world, rid)
    if action == "complete":
        assert act(client, world.owner, rid, "complete", 3).status_code == 200
    before = state()
    observed = []

    def broken(*args):
        observed.append(state())
        raise OSError("offline")

    monkeypatch.setattr(notifications.manager, "send_personal_message", AsyncMock(side_effect=broken))

    def fail(conn, *args):
        if failure == "commit" or args[1].startswith("INSERT INTO notifications"):
            raise RuntimeError("injected failure")

    hook = ("commit" if failure == "commit" else "before_cursor_execute", fail)
    if failure != "delivery":
        event.listen(engine, *hook)
    try:
        if action == "review":
            response = review(client, world, rid)
        elif action == "cancel":
            response = act(client, world.owner, rid, action, 1, reason="private")
        else:
            response = act(client, world.tenant, rid, action, 4)
    finally:
        if failure != "delivery":
            event.remove(engine, *hook)
    with SessionLocal() as db:
        assert db.query(Review).count() == int(action == "review" and failure == "delivery")
    if failure == "delivery":
        assert response.status_code in (200, 201)
        assert observed == [state()]
        assert len(state()["notifications"]) == len(before["notifications"]) + 1
    else:
        assert response.status_code == 500
        assert state() == before and observed == []


@pytest.mark.parametrize("review_first", [True, False])
def test_review_vs_final_completion(client, world, rid, monkeypatch, review_first):
    confirm(client, world, rid)
    assert act(client, world.owner, rid, "complete", 3).status_code == 200

    def write():
        return review(client, world, rid, 4)

    def complete():
        return act(client, world.tenant, rid, "complete", 4)

    if review_first:
        assert race(monkeypatch, write, complete) == (201, 200)
    else:
        assert race(monkeypatch, complete, write) == (200, 409)
        assert review(client, world, rid, 5).status_code == 201
    assert review(client, world, rid, 5).status_code == 409
    assert snapshot(world.ids["LIVE"])["status"] == "DRAFT"


def test_review_binding_and_revocation(client, world, rid):
    from app.core.database import SessionLocal
    from app.dependencies import revoke_sessions
    from app.models import User

    confirm(client, world, rid)
    before = state()
    path = f"{BASE}/{world.ids['LEGACY']}/reviews"
    assert client.post(path, headers=world.tenant.headers, json=dict(REVIEW, rental_id=rid, version=3)).status_code == 404
    assert review(client, world, rid, tenant_id=world.other.id).status_code == 422
    with SessionLocal.begin() as db:
        db.query(User).filter_by(id=world.tenant.id).with_for_update().one()
        revoke_sessions(db, world.tenant.id)
    assert review(client, world, rid).status_code == 401
    assert act(client, world.tenant, rid, "complete", 3).status_code == 401
    assert state() == before
