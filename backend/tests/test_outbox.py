"""Delivery tests use only disposable PostgreSQL, local ASGI and fake transports."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from sqlalchemy import event, func
from sqlalchemy.exc import IntegrityError

from test_application_decisions import calendar, decide, state, submit
from test_properties import world
from test_rental_schema import ATOMIC, OUTBOX, PHASE1, migrate, schema


def enqueue(db, uid, email=False):
    from app.routers.notifications import stage_notification
    notice = stage_notification(db, uid, "APPLICATION_STATUS", "Synthetic event", 1,
                                email_subject="Application Approved" if email else None)
    db.flush()
    return notice.id


def jobs():
    from app.core.database import SessionLocal
    from app.outbox import Job
    with SessionLocal() as db:
        return {(j.notification_id, j.channel): (j.status, j.attempts)
                for j in db.query(Job).all()}


def due(notification_id):
    from app.core.database import SessionLocal
    from app.outbox import Job
    with SessionLocal.begin() as db:
        db.query(Job).filter_by(notification_id=notification_id).update(
            {Job.available_at: func.clock_timestamp() - timedelta(seconds=1)},
            synchronize_session=False)


def test_migration_rolls_back_and_never_replays(schema):
    run = schema.exec_driver_sql
    with schema.begin():
        run(PHASE1)
    migrate(schema)
    with schema.begin():
        run(ATOMIC)
        run("INSERT INTO users(id, role) VALUES (1, 'TENANT')")
        run("INSERT INTO notifications(id,user_id,message) VALUES (7,1,'historical')")
        original = run("SELECT * FROM notifications").one()
    with pytest.raises(IntegrityError), schema.begin():
        run(OUTBOX)
        run("INSERT INTO notification_deliveries(notification_id,channel,recipient_id) VALUES (7,'INVALID',1)")
    with schema.begin():
        assert run("SELECT to_regclass('notification_deliveries')").scalar() is None
        run(OUTBOX)
        assert run("SELECT * FROM notifications").one() == original
        assert run("SELECT count(*) FROM notification_deliveries").scalar() == 0
        run("INSERT INTO notifications(id,user_id,message) VALUES (8,1,'new')")
        run("""INSERT INTO notification_deliveries(notification_id,channel,recipient_id,status,attempts)
               VALUES (8,'WEBSOCKET',1,'SENT',2)""")
    with schema.begin():
        run(OUTBOX)
        assert run("SELECT notification_id,status,attempts FROM notification_deliveries").all() == [(8, "SENT", 2)]
        with pytest.raises(IntegrityError), schema.begin_nested():
            run("INSERT INTO notification_deliveries(notification_id,channel,recipient_id) VALUES (8,'WEBSOCKET',1)")


def test_uncommitted_jobs_invisible(world):
    from app import outbox
    from app.core.database import SessionLocal
    with SessionLocal() as db:
        enqueue(db, world.tenant.id, email=True)
        assert outbox.claim_one() is None
        db.rollback()
    assert not jobs() and not state()["notifications"]


def test_job_insert_failure_aborts_approval(client, world):
    from app.core.database import engine
    aid = submit(client, world)
    before = state(), jobs()

    def inject(conn, cursor, sql, *args):
        if sql.startswith("INSERT INTO notification_deliveries"):
            raise RuntimeError("synthetic failure")

    event.listen(engine, "before_cursor_execute", inject)
    try:
        assert decide(client, world, aid).status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", inject)
    assert (state(), jobs()) == before


def test_concurrent_skip_locked_and_duplicate_poll(world, monkeypatch):
    from app import outbox
    from app.core.database import SessionLocal
    with SessionLocal.begin() as db:
        ids = [enqueue(db, world.tenant.id) for _ in range(3)]
    start = Barrier(2)
    sent = []

    async def send(uid, payload):
        sent.append((uid, payload["id"]))
        await asyncio.to_thread(start.wait, 5)
        return True

    monkeypatch.setattr(outbox, "deliver_notification", send)
    with SessionLocal.begin() as blocker:
        blocker.query(outbox.Job).filter_by(notification_id=ids[0]).with_for_update().one()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(asyncio.run, outbox.dispatch()) for _ in range(2)]
            for future in futures:
                future.result(timeout=10)
        assert jobs()[(ids[0], "WEBSOCKET")] == ("PENDING", 0)
        assert sorted(sent) == [(world.tenant.id, i) for i in ids[1:]]
        assert all(jobs()[(i, "WEBSOCKET")] == ("SENT", 1) for i in ids[1:])
    push = AsyncMock(return_value=True)
    monkeypatch.setattr(outbox, "deliver_notification", push)
    asyncio.run(outbox.dispatch())
    asyncio.run(outbox.dispatch())
    push.assert_awaited_once()
    assert push.await_args.args[1]["id"] == ids[0]


def test_lease_recovery_and_fencing(world, monkeypatch):
    from app import outbox
    from app.core.database import SessionLocal
    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id)
    first = outbox.claim_one()
    assert outbox.claim_one() is None
    due(nid)
    second = outbox.claim_one()
    assert second.attempt == 2
    assert not outbox.settle(first, "SENT")
    assert outbox.load_delivery(first) is None
    assert jobs()[(nid, "WEBSOCKET")] == ("LEASED", 2)
    push = AsyncMock(return_value=True)
    monkeypatch.setattr(outbox, "deliver_notification", push)
    asyncio.run(outbox.process(second))
    asyncio.run(outbox.process(second))
    push.assert_awaited_once()
    assert jobs()[(nid, "WEBSOCKET")] == ("SENT", 2)


def test_crash_on_last_attempt(world):
    from app import outbox
    from app.core.database import SessionLocal
    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id)
    for i in range(outbox.MAX_ATTEMPTS):
        assert outbox.claim_one().attempt == i + 1
        due(nid)
    asyncio.run(outbox.dispatch())
    assert outbox.claim_one() is None
    assert jobs()[(nid, "WEBSOCKET")] == ("FAILED", outbox.MAX_ATTEMPTS)


@pytest.mark.parametrize("channel", ["WEBSOCKET", "EMAIL"])
def test_backoff_and_exhaustion(client, world, monkeypatch, channel, caplog):
    from app import outbox
    from app.core.database import SessionLocal
    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id, email=True)
    push = AsyncMock(return_value=True)
    smtp = Mock(return_value=True)
    failing = push if channel == "WEBSOCKET" else smtp
    failing.side_effect = OSError("sensitive-error")
    monkeypatch.setattr(outbox, "deliver_notification", push)
    monkeypatch.setattr(outbox, "send_email_sync", smtp)
    for attempt in range(1, outbox.MAX_ATTEMPTS + 1):
        with SessionLocal() as db:
            before = db.scalar(func.clock_timestamp())
        asyncio.run(outbox.dispatch())
        if attempt < outbox.MAX_ATTEMPTS:
            assert jobs()[(nid, channel)] == ("PENDING", attempt)
            with SessionLocal() as db:
                after = db.scalar(func.clock_timestamp())
                delay = timedelta(seconds=30 * 2 ** (attempt - 1))
                assert before + delay <= db.get(outbox.Job, (nid, channel)).available_at <= after + delay
            assert outbox.claim_one() is None
        due(nid)
    asyncio.run(outbox.dispatch())
    assert jobs()[(nid, channel)] == ("FAILED", outbox.MAX_ATTEMPTS)
    assert failing.call_count == outbox.MAX_ATTEMPTS
    assert (smtp if failing is push else push).call_count == 1
    assert "sensitive-error" not in caplog.text
    assert client.get("/api/notifications/", headers=world.tenant.headers).json()[0]["id"] == nid
    assert client.get("/api/notifications/", headers=world.owner.headers).json() == []


def test_crash_after_send_reuses_ids(world, monkeypatch):
    from app import outbox
    from app.core.database import SessionLocal
    from app.main import poll_notifications
    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id, email=True)
    push = AsyncMock(return_value=True)
    smtp = Mock(return_value=True)
    monkeypatch.setattr(outbox, "deliver_notification", push)
    monkeypatch.setattr(outbox, "send_email_sync", smtp)
    with monkeypatch.context() as patch:
        patch.setattr(outbox, "settle", lambda *a: False)
        asyncio.run(outbox.dispatch())
    assert set(jobs().values()) == {("LEASED", 1)}
    due(nid)

    async def poll():
        await asyncio.to_thread(poll_notifications, asyncio.get_running_loop())

    asyncio.run(poll())
    assert set(jobs().values()) == {("SENT", 2)}
    assert [call.args[1]["id"] for call in push.await_args_list] == [nid, nid]
    assert [call.args[3] for call in smtp.call_args_list] == [f"notification-{nid}-email"] * 2


@pytest.mark.parametrize("change", ["blocked", "unverified", "reassigned"])
def test_recheck_before_delivery(world, monkeypatch, change):
    from app import outbox, models
    from app.core.database import SessionLocal
    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id, email=True)
    with SessionLocal.begin() as db:
        if change == "reassigned":
            db.get(models.Notification, nid).user_id = world.other.id
        elif change == "blocked":
            db.get(models.User, world.tenant.id).is_blocked = True
        else:
            db.get(models.User, world.tenant.id).is_verified = False
    push = AsyncMock()
    monkeypatch.setattr(outbox, "deliver_notification", push)
    asyncio.run(outbox.dispatch())
    push.assert_not_awaited()
    outbox.send_email_sync.assert_not_called()
    assert set(jobs().values()) == {("SKIPPED", 1)}


def test_live_decision_channels_and_recovery(client, world, monkeypatch):
    from app import outbox
    monkeypatch.setattr(outbox, "deliver_notification", AsyncMock(return_value=False))
    outbox.send_email_sync.return_value = False
    aid = submit(client, world)
    assert decide(client, world, aid).status_code == 200
    tenant_notice, = client.get("/api/notifications/", headers=world.tenant.headers).json()
    nid = tenant_notice["id"]
    assert len(jobs()) == 3
    assert jobs()[(nid, "EMAIL")] == jobs()[(nid, "WEBSOCKET")] == ("PENDING", 1)
    due(nid)
    outbox.send_email_sync.return_value = True
    outbox.deliver_notification.return_value = True
    asyncio.run(outbox.dispatch())
    assert jobs()[(nid, "EMAIL")] == jobs()[(nid, "WEBSOCKET")] == ("SENT", 2)
    assert outbox.send_email_sync.call_args.args[1:3] == ("Application Approved", tenant_notice["message"])


def test_smtp_identifier_and_failure(client, monkeypatch):
    from app.core.email import send_email_sync
    smtp = MagicMock()
    monkeypatch.setenv("SMTP_USER", "synthetic@example.org")
    monkeypatch.setenv("SMTP_PASS", "synthetic")
    monkeypatch.setattr("smtplib.SMTP", smtp)
    send = smtp.return_value.__enter__.return_value.send_message
    send.return_value = {}
    assert send_email_sync("test@example.org", "test", "body", "notification-1-email")
    assert send.call_args.kwargs["to_addrs"] == ["test@example.org"]
    assert send.call_args.args[0]["Message-ID"] == "<notification-1-email@dreamhomes.invalid>"
    send.return_value = {"test@example.org": (550, b"refused")}
    assert not send_email_sync("test@example.org", "test", "body")


def test_missed_wakeup_and_historical_notice(client, world, monkeypatch):
    from app import outbox, models
    from app.core.database import SessionLocal

    with SessionLocal.begin() as db:
        db.add(models.Notification(user_id=world.owner.id, type="NEW_APPLICATION", message="Historical"))
    with monkeypatch.context() as patch:
        patch.setattr(outbox, "dispatch", AsyncMock())
        submit(client, world)
    assert list(jobs().values()) == [("PENDING", 0)]
    nid, channel = next(iter(jobs()))
    assert channel == "WEBSOCKET"
    push = AsyncMock(return_value=True)
    monkeypatch.setattr(outbox, "deliver_notification", push)
    asyncio.run(outbox.dispatch())
    push.assert_awaited_once()
    assert push.await_args.args[1]["id"] == nid
    assert push.await_args.args[1]["message"] != "Historical"
    assert jobs() == {(nid, channel): ("SENT", 1)}


def test_no_local_socket_and_revoked_connection(client, world):
    from app import outbox, models
    from app.core.database import SessionLocal
    from app.dependencies import revoke_sessions

    with SessionLocal.begin() as db:
        nid = enqueue(db, world.tenant.id)
    asyncio.run(outbox.dispatch())
    assert jobs()[(nid, "WEBSOCKET")] == ("PENDING", 1)
    with client.websocket_connect(f"/api/chat/ws?token={world.tenant.token}") as socket:
        with SessionLocal.begin() as db:
            db.query(models.User).filter_by(id=world.tenant.id).with_for_update().one()
            revoke_sessions(db, world.tenant.id)
        due(nid)
        client.portal.call(outbox.dispatch)
        assert socket.receive()["type"] == "websocket.close"
    assert jobs()[(nid, "WEBSOCKET")] == ("PENDING", 2)
