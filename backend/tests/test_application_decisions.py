"""HTTP commands using real independent transactions on the private PostgreSQL fixture."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import event, text

from test_auth import account
from test_properties import BASE, world

API = "/api/applications"
REQUEST = {"move_in_date": "2031-01-01", "occupants": 2}


@pytest.fixture(autouse=True)
def calendar(client, monkeypatch):
    from app.routers import applications
    monkeypatch.setattr(applications, "today", lambda: date(2031, 1, 1))


def apply(client, world, tenant=None, **changes):
    return client.post(f"{API}/{world.ids['LIVE']}", headers=(tenant or world.tenant).headers,
                       json={**REQUEST, **changes})


def submit(client, world, tenant=None):
    response = apply(client, world, tenant)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def decide(client, world, aid, status="APPROVED", **changes):
    return client.put(f"{API}/{aid}/status", headers=world.owner.headers,
                      json={"status": status, **changes})


def withdraw(client, tenant, aid, version=1):
    return client.put(f"{API}/{aid}/withdraw", headers=tenant.headers, json={"version": version})


def race(monkeypatch, first, second):
    """Hold the first property lock until PostgreSQL confirms the second session is waiting."""
    from app import property_policy
    from app.core.database import engine

    original = property_policy.lock_property
    locked, release, waiting = Event(), Event(), Event()
    pids = []

    def synchronized(db, pid):
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        if locked.is_set():
            waiting.set()
            return original(db, pid)
        listing = original(db, pid)
        locked.set()
        assert release.wait(15)
        return listing

    monkeypatch.setattr(property_policy, "lock_property", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(first)
        try:
            assert locked.wait(10)
            two = pool.submit(second)
            assert waiting.wait(10)
            assert len(set(pids)) == 2
            deadline = monotonic() + 5
            with engine.connect() as observer:
                while pids[0] not in observer.exec_driver_sql("SELECT pg_blocking_pids(%s)", (pids[1],)).scalar():
                    assert monotonic() < deadline, "Second writer did not wait for the property"
        finally:
            release.set()
        return one.result().status_code, two.result().status_code


def state():
    from app.core.database import SessionLocal
    from app.models import RentalApplication, Property, Rental, Notification

    with SessionLocal() as db:
        return {model.__tablename__: [tuple(getattr(obj, col.name) for col in model.__table__.columns)
                                      for obj in db.query(model).order_by(model.id)]
                for model in (RentalApplication, Property, Rental, Notification)}


def test_two_approvals(client, world, account, monkeypatch):
    from app.core.database import SessionLocal
    from app.models import RentalApplication, Property, Rental, Notification

    rival = account()
    a, b = submit(client, world), submit(client, world, rival)
    assert race(monkeypatch, lambda: decide(client, world, a), lambda: decide(client, world, b)) == (200, 409)
    with SessionLocal() as db:
        winner, loser = db.query(RentalApplication).order_by(RentalApplication.id).all()
        assert (winner.status, loser.status) == ("APPROVED", "REJECTED")
        assert winner.version == loser.version == 2
        assert winner.decided_at == loser.decided_at and winner.decided_at is not None
        assert loser.decision_reason == "OTHER_APPLICATION_APPROVED"
        rental = db.query(Rental).one()
        assert rental.application_id == a and rental.status == "RESERVED"
        assert rental.confirmed_at is None and rental.move_in_date == date(2031, 1, 1)
        prop = db.get(Property, world.ids["LIVE"])
        assert prop.status == "RENTED" and prop.rent == rental.agreed_rent
        notices = db.query(Notification).filter_by(type="APPLICATION_STATUS").all()
        assert sorted(n.user_id for n in notices) == sorted([world.tenant.id, rival.id])
        assert all(n.related_id == prop.id for n in notices)


@pytest.mark.parametrize("approval_first", [True, False])
def test_approval_and_creation(client, world, account, monkeypatch, approval_first):
    rival = account()
    aid = submit(client, world)
    def approve():
        return decide(client, world, aid)

    def create():
        return apply(client, world, rival)

    if approval_first:
        assert race(monkeypatch, approve, create) == (200, 404)
    else:
        assert race(monkeypatch, create, approve) == (201, 200)
    rows = client.get(API + "/me", headers=rival.headers).json()
    assert [a["status"] for a in rows] == ([] if approval_first else ["REJECTED"])
    assert len(state()["rentals"]) == 1


@pytest.mark.parametrize("other", ["REJECTED", "WITHDRAWN"])
@pytest.mark.parametrize("approval_first", [True, False])
def test_same_application_race(client, world, monkeypatch, other, approval_first):
    aid = submit(client, world)

    def approve():
        return decide(client, world, aid)

    def alternative():
        if other == "REJECTED":
            return decide(client, world, aid, other)
        return withdraw(client, world.tenant, aid)

    actions = (approve, alternative) if approval_first else (alternative, approve)
    assert race(monkeypatch, *actions) == (200, 409)
    assert client.get(f"{API}/{aid}", headers=world.tenant.headers).json()["status"] == (
        "APPROVED" if approval_first else other)
    assert len(state()["rentals"]) == int(approval_first)
    assert len(state()["notifications"]) == 2


def test_concurrent_duplicates(client, world, monkeypatch):
    assert race(monkeypatch, lambda: apply(client, world), lambda: apply(client, world)) == (201, 409)
    snapshot = state()
    assert len(snapshot["rental_applications"]) == len(snapshot["notifications"]) == 1


def test_actor_transitions_and_reapplication(client, world, account):
    stranger = account()
    first = submit(client, world)
    assert withdraw(client, stranger, first).status_code == 403
    assert withdraw(client, world.owner, first).status_code == 403
    assert client.get(f"{API}/{first}", headers=stranger.headers).status_code == 404
    for status in ("PENDING", "WITHDRAWN"):
        assert decide(client, world, first, status).status_code == 422
    assert withdraw(client, world.tenant, first, 2).status_code == 409
    assert withdraw(client, world.tenant, first).json()["status"] == "WITHDRAWN"
    second = submit(client, world)
    assert decide(client, world, second, "REJECTED").status_code == 200
    third = submit(client, world)
    assert decide(client, world, third).status_code == 200
    before = state()
    for aid in (first, second, third):
        assert withdraw(client, world.tenant, aid, 2).status_code == 409
        for status in ("APPROVED", "REJECTED"):
            assert decide(client, world, aid, status, version=2).status_code == 409
    assert before == state()


def test_version_conflict_and_explicit_retry(client, world):
    from app.core.database import SessionLocal
    from app.models import RentalApplication

    aid = submit(client, world)
    with SessionLocal.begin() as db:
        db.get(RentalApplication, aid).occupants = 3
    before = state()
    assert decide(client, world, aid).status_code == 409
    assert decide(client, world, aid, version=1).status_code == 409
    assert withdraw(client, world.tenant, aid).status_code == 409
    assert state() == before
    detail = client.get(f"{API}/{aid}", headers=world.owner.headers).json()
    assert detail["version"] == 2 and "tenant_id" not in detail
    assert decide(client, world, aid, version=2).status_code == 200


def test_business_date_and_occupancy(client, world, monkeypatch):
    from app.routers import applications

    for number in (0, 16, False, 1.5):
        assert apply(client, world, occupants=number).status_code == 422
    assert apply(client, world, move_in_date="9999-12-31T23:59:59Z").status_code == 422
    assert apply(client, world, move_in_date="2030-12-31T18:59:59Z").status_code == 422
    receipt = apply(client, world, move_in_date="2030-12-31T19:00:00Z", occupants=15).json()
    assert receipt["move_in_date"].startswith("2031-01-01")
    monkeypatch.setattr(applications, "today", lambda: date(2031, 1, 2))
    before = state()
    assert decide(client, world, receipt["id"]).status_code == 409
    assert state() == before


def test_legacy_holds(client, world, account):
    from app.core.database import SessionLocal
    from app.models import LegacyRentalCase

    rival = account()
    aid = submit(client, world)
    with SessionLocal.begin() as db:
        for name in ("LIVE", "EXPIRED", "PENDING_REVIEW"):
            db.add(LegacyRentalCase(property_id=world.ids[name], issue="UNMATCHED_RENTED"))
    before = state()
    assert client.get(f"{BASE}/{world.ids['LIVE']}").status_code == 404
    assert apply(client, world, rival).status_code == 404
    assert decide(client, world, aid).status_code == 409
    assert client.put(f"{BASE}/{world.ids['EXPIRED']}/renew", headers=world.owner.headers).status_code == 409
    pending = world.ids["PENDING_REVIEW"]
    assert client.put(f"{BASE}/{pending}/approve", headers=world.admin.headers).status_code == 409
    assert client.put(f"/api/admin/properties/{pending}/status", headers=world.admin.headers,
                      json={"status": "PUBLISHED"}).status_code == 409
    assert state() == before
    with SessionLocal.begin() as db:
        case = db.query(LegacyRentalCase).filter_by(property_id=world.ids["LIVE"]).one()
        case.resolved_at = datetime.now(timezone.utc)
        case.resolved_by, case.evidence_ref = world.admin.id, "fixture"
    assert decide(client, world, aid).status_code == 200


@pytest.mark.parametrize("failure", ["notification", "rental", "validation", "commit"])
def test_rollback(client, world, account, monkeypatch, failure):
    from app import outbox
    from app.core.database import engine
    from app.routers import applications, notifications

    aid = submit(client, world)
    submit(client, world, account())
    before = state()
    push = AsyncMock()
    monkeypatch.setattr(notifications.manager, "send_personal_message", push)

    def fail(*args, **kwargs):
        raise RuntimeError("simulated private failure")

    def on_insert(conn, cursor, statement, *args):
        if statement.startswith(f"INSERT INTO {failure}s"):
            fail()

    if failure == "validation":
        monkeypatch.setattr(applications.schemas.ApplicationResponse, "model_validate", fail)
    hook = ("commit", fail) if failure == "commit" else ("before_cursor_execute", on_insert)
    event.listen(engine, *hook)
    try:
        result = decide(client, world, aid)
    finally:
        event.remove(engine, *hook)
    assert result.status_code == 500 and "private" not in result.text
    assert state() == before
    push.assert_not_awaited()
    outbox.send_email_sync.assert_not_called()


def test_delivery_after_commit(client, world, monkeypatch):
    from app.routers import notifications

    aid = submit(client, world)
    observed = []

    def broken(*args):
        snapshot = state()
        observed.append((len(snapshot["rentals"]), len(snapshot["notifications"])))
        raise OSError("simulated delivery failure")

    monkeypatch.setattr(notifications.manager, "send_personal_message", AsyncMock(side_effect=broken))
    monkeypatch.setattr("app.outbox.send_email_sync", Mock(side_effect=broken))
    assert decide(client, world, aid).status_code == 200
    assert observed == [(1, 2), (1, 2)]
    assert decide(client, world, aid).status_code == 409
    assert len(state()["notifications"]) == 2


def test_unmatched_approval_and_repeat_cycle(client, world, account):
    from app.core.database import SessionLocal
    from app.models import RentalApplication, LegacyRentalCase

    pid = world.ids["LIVE"]
    rival = account()
    aid = submit(client, world)
    with SessionLocal.begin() as db:
        old = RentalApplication(property_id=pid, tenant_id=rival.id, landlord_id=world.owner.id,
                                occupants=1, move_in_date=datetime(2020, 1, 1), status="APPROVED")
        db.add(old)
        db.flush()
        old_id = old.id
    assert decide(client, world, aid).status_code == 409
    assert apply(client, world, rival).status_code == 404
    assert client.put(f"{BASE}/{pid}/renew", headers=world.owner.headers).status_code == 409
    with SessionLocal.begin() as db:
        db.add(LegacyRentalCase(application_id=old_id, property_id=pid, issue="LEGACY_APPROVAL",
                                resolved_by=world.admin.id, evidence_ref="fixture",
                                resolved_at=datetime.now(timezone.utc)))
    assert decide(client, world, aid).status_code == 200
    with SessionLocal() as db:
        historical = db.get(RentalApplication, old_id)
        assert historical.status == "APPROVED" and historical.decided_at is None


def test_creation_notification_failure(client, world):
    from app.core.database import engine

    def fail(conn, cursor, statement, *args):
        if statement.startswith("INSERT INTO notifications"):
            raise RuntimeError("injected notification failure")

    before = state()
    event.listen(engine, "before_cursor_execute", fail)
    try:
        assert apply(client, world).status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", fail)
    assert state() == before


def test_approval_rechecks_applicant(client, world):
    from app.core.database import SessionLocal
    from app.models import User

    aid = submit(client, world)
    with SessionLocal.begin() as db:
        db.get(User, world.tenant.id).is_blocked = True
    before = state()
    assert decide(client, world, aid).status_code == 409
    assert state() == before


@pytest.mark.parametrize("change,expected", [("version", 409), ("hold", 409), ("expiry", 404)])
def test_waiting_approval_rechecks_committed_changes(client, world, monkeypatch, change, expected):
    from app import property_policy
    from app.core.database import SessionLocal
    from app.models import LegacyRentalCase, RentalApplication

    aid = submit(client, world)
    pid = world.ids["LIVE"]

    def write_first():
        with SessionLocal.begin() as db:
            listing = property_policy.lock_property(db, pid)
            if change == "version":
                db.get(RentalApplication, aid).occupants = 4
            elif change == "hold":
                db.add(LegacyRentalCase(property_id=pid, issue="UNMATCHED_RENTED"))
            else:
                listing.expires_at = datetime(2000, 1, 1)
        return SimpleNamespace(status_code=200)

    assert race(monkeypatch, write_first, lambda: decide(client, world, aid)) == (200, expected)
    snapshot = state()
    assert not snapshot["rentals"] and len(snapshot["notifications"]) == 1
    assert client.get(f"{API}/{aid}", headers=world.tenant.headers).json()["status"] == "PENDING"
