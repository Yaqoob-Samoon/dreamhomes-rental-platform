"""Use the isolated PostgreSQL fixture and advance both clocks without sleeping."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_auth import account, admin, login, toggle

API = "/api/auth/"
EMAIL = "pending@example.com"


@pytest.fixture
def clock(client, monkeypatch):
    from app.core import rate_limits
    from app.routers import auth

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def advance(seconds):
        nonlocal now
        now += timedelta(seconds=seconds)

    monkeypatch.setattr(rate_limits, "database_now", lambda db: now)
    dates = Mock()
    dates.utcnow.side_effect = lambda: now.replace(tzinfo=None)
    monkeypatch.setattr(auth, "datetime", dates)
    return advance


@pytest.fixture
def mailbox(client, clock, monkeypatch):
    from app.routers import auth

    mail = SimpleNamespace(otp=Mock(), reset=Mock())
    monkeypatch.setattr(auth, "send_otp_email", mail.otp)
    monkeypatch.setattr(auth, "send_reset_password_email", mail.reset)
    assert client.post(API + "register", json={
        "name": "Pending", "email": EMAIL, "password": "synthetic",
    }).status_code == 201
    return mail


def request(client, path, email=EMAIL, **extra):
    return client.post(API + path, json={"email": email, **extra})


def limited(response, seconds):
    assert response.status_code == 429
    assert response.headers["retry-after"] == str(seconds)


def concurrent(count, action):
    ready = Barrier(count, timeout=10)

    def run(_):
        ready.wait()
        return action().status_code

    with ThreadPoolExecutor(max_workers=count) as pool:
        return sorted(pool.map(run, range(count)))


def test_login_window_success_and_admin_block(client, account, admin, clock, monkeypatch):
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models import User

    member = account()
    monkeypatch.setattr(settings, "LOGIN_FAILURE_LIMIT", 2)
    assert login(client, member.email, "wrong").status_code == 401
    assert login(client, member.email, member.password).status_code == 200
    assert login(client, member.email, "wrong").status_code == 401
    clock(10)
    assert login(client, member.email, "wrong").status_code == 401
    limited(login(client, member.email, member.password), 890)
    with SessionLocal() as db:
        assert db.get(User, member.id).is_blocked is False
    assert client.get(API + "users/me", headers=member.headers).status_code == 200
    assert toggle(client, admin, member)["is_blocked"]
    clock(890)
    assert login(client, member.email, member.password).json()["detail"] == "ACCOUNT_BLOCKED"


def test_concurrent_login_and_rolling_boundary(client, clock):
    from app.core.database import engine

    assert concurrent(8, lambda: login(client, EMAIL, "wrong")) == [401] * 5 + [429] * 3
    engine.dispose()  # Drop pooled connections. Restrictions must survive reconnects.
    clock(899.5)
    limited(login(client, EMAIL.upper(), "wrong"), 1)
    assert login(client, "another@example.com", "wrong").status_code == 401
    clock(0.5)
    assert login(client, EMAIL, "wrong").status_code == 401


def test_login_rolling_window_releases_only_expired_failures(client, clock, account, monkeypatch):
    from app.core.config import settings

    member = account()
    monkeypatch.setattr(settings, "LOGIN_FAILURE_LIMIT", 2)
    monkeypatch.setattr(settings, "LOGIN_WINDOW_SECONDS", 30)
    assert login(client, member.email, "wrong").status_code == 401
    clock(20)
    assert login(client, member.email, "wrong").status_code == 401
    limited(login(client, member.email, member.password), 10)
    clock(10)
    assert login(client, member.email, "wrong").status_code == 401
    limited(login(client, member.email, member.password), 20)
    clock(20)
    assert login(client, member.email, member.password).status_code == 200


def test_concurrent_verification(client, mailbox):
    assert concurrent(7, lambda: request(client, "verify-otp", otp="bad")) == [400] * 5 + [429] * 2
    limited(request(client, "verify-otp", otp=mailbox.otp.call_args.args[1]), 600)


def test_resend_and_recovery_cannot_clear_otp_failures(client, clock, mailbox):
    for _ in range(4):
        assert request(client, "verify-otp", otp="wrong").status_code == 400
    clock(30)
    assert request(client, "resend-otp").status_code == 200
    assert request(client, "verify-otp", otp="wrong").status_code == 400
    assert request(client, "forgot-password").status_code == 200
    assert login(client, EMAIL, "wrong").status_code == 401
    code = mailbox.otp.call_args.args[1]
    limited(request(client, "verify-otp", otp=code), 570)
    clock(570)
    assert request(client, "verify-otp", otp=code).status_code == 200
    # One failure was still in-window. Success cleared it, keeping other workflows.
    from app.core.database import SessionLocal
    from app.models import AuthAttempt
    with SessionLocal() as db:
        assert db.query(AuthAttempt).count() == 3


def test_resend_cooldown_and_hourly_window(client, clock, mailbox):
    assert concurrent(4, lambda: request(client, "resend-otp")) == [200, 429, 429, 429]
    clock(59)
    limited(request(client, "resend-otp"), 1)
    clock(1)
    for _ in range(4):
        assert request(client, "resend-otp").status_code == 200
        clock(60)
    limited(request(client, "resend-otp"), 3300)
    assert mailbox.otp.call_count == 6  # Registration plus five resends
    clock(3300)
    assert request(client, "resend-otp").status_code == 200
    limited(request(client, "resend-otp"), 60)


def test_recovery_privacy_and_limit(client, clock, mailbox):
    from app.core.database import SessionLocal
    from app.core.rate_limits import purge_expired_attempts
    from app.models import AuthAttempt, User

    for _ in range(4):
        for email in (EMAIL, "unknown@example.com"):
            response = request(client, "forgot-password", email)
            assert response.status_code == 200
            assert response.json() == {
                "message": "If that email is registered, a password reset link has been sent."
            }
            assert "retry-after" not in response.headers
    assert mailbox.reset.call_count == 3
    with SessionLocal() as db:
        assert db.query(User).one().reset_password_token == mailbox.reset.call_args.args[1]
        rows = db.query(AuthAttempt).all()
        assert len(rows) == 6 and len({row.bucket for row in rows}) == 2
        assert all(len(row.bucket) == 64 and "@" not in row.bucket for row in rows)
    clock(900)
    assert request(client, "forgot-password").status_code == 200
    assert mailbox.reset.call_count == 4
    purge_expired_attempts()
    with SessionLocal() as db:
        assert db.query(AuthAttempt).count() == 1


def test_concurrent_recovery(client, mailbox):
    assert concurrent(7, lambda: request(client, "forgot-password")) == [200] * 7
    assert mailbox.reset.call_count == 3


def test_upgrade(client, database_url):
    from sqlalchemy.orm import Session
    from app.core.database import engine
    from app.core.rate_limits import AttemptWindow

    assert engine.url == database_url
    sql = (Path(__file__).resolve().parents[1] / "migrations" / "002_auth_attempts.sql").read_text()
    with engine.connect() as conn, conn.begin() as transaction:
        run = conn.exec_driver_sql
        run("CREATE SCHEMA before_limits")
        run("SET LOCAL search_path = before_limits")
        run("CREATE TABLE users (LIKE public.users INCLUDING ALL)")
        run("INSERT INTO users (id, email, is_blocked, verification_token) "
            "VALUES (1, 'member@example.com', true, 'example')")
        before = run("SELECT * FROM users").all()
        run(sql)
        with Session(bind=conn) as db:
            AttemptWindow(db, "login", EMAIL, 1, 900).record()
            db.flush()
            run(sql)
            assert AttemptWindow(db, "login", EMAIL, 1, 900).retry_after > 0
            assert run("SELECT * FROM users").all() == before
        transaction.rollback()
