"""Independent credential lifetimes on the isolated PostgreSQL fixture."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_auth import login

EMAIL = "member@example.com"
START = datetime(2026, 1, 1)
API = "/api/auth/"


def state():
    from app.core.database import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        return db.query(User).filter_by(email=EMAIL).one()


def verify(client, code):
    return client.post(API + "verify-otp", json={"email": EMAIL, "otp": code})


def reset(client, token):
    return client.post(API + "reset-password", json={"token": token, "new_password": "changed"})


@pytest.fixture
def pending(client, monkeypatch):
    from app.routers import auth

    clock = Mock()
    clock.utcnow.return_value = START
    monkeypatch.setattr(auth, "datetime", clock)
    otp, link = {}, {}
    monkeypatch.setattr(auth, "send_otp_email", otp.__setitem__)
    monkeypatch.setattr(auth, "send_reset_password_email", link.__setitem__)
    response = client.post(API + "register", json={
        "name": "Member", "email": EMAIL, "password": "original",
    })
    assert response.status_code == 201
    user = state()
    assert user.verification_expires == START + timedelta(minutes=10)
    assert user.reset_password_token is user.reset_password_expires is None
    assert client.post(API + "forgot-password", json={"email": EMAIL}).status_code == 200
    user = state()
    assert user.verification_expires == START + timedelta(minutes=10)
    assert user.reset_password_expires == START + timedelta(hours=1)
    return clock, otp, link


def test_resends_and_verification_keep_reset(client, pending):
    clock, otp, link = pending
    old_code, old_token = otp[EMAIL], link[EMAIL]
    clock.utcnow.return_value += timedelta(minutes=2)
    assert client.post(API + "resend-otp", json={"email": EMAIL}).status_code == 200
    assert state().reset_password_expires == START + timedelta(hours=1)
    assert verify(client, old_code).status_code == 400
    clock.utcnow.return_value += timedelta(minutes=1)
    assert client.post(API + "forgot-password", json={"email": EMAIL}).status_code == 200
    assert reset(client, old_token).status_code == 400
    assert state().verification_expires == START + timedelta(minutes=12)
    assert verify(client, otp[EMAIL]).status_code == 200
    user = state()
    assert user.is_verified and user.verification_token is user.verification_expires is None
    assert user.reset_password_expires == START + timedelta(minutes=63)
    assert verify(client, otp[EMAIL]).json() == {"message": "Account is already verified."}
    assert reset(client, link[EMAIL]).status_code == 200
    assert login(client, EMAIL, "changed").status_code == 200


def test_concurrent_reset_is_single_use_and_preserves_otp(client, pending):
    _, otp, link = pending
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(reset, client, link[EMAIL]) for _ in range(2)]
        assert sorted(job.result().status_code for job in jobs) == [200, 400]
    user = state()
    assert user.reset_password_token is user.reset_password_expires is None
    assert user.verification_expires == START + timedelta(minutes=10)
    assert reset(client, link[EMAIL]).status_code == 400
    assert login(client, EMAIL, "changed").json()["detail"] == "NOT_VERIFIED"
    assert verify(client, otp[EMAIL]).status_code == 200
    assert login(client, EMAIL, "original").status_code == 401
    assert login(client, EMAIL, "changed").status_code == 200


def test_otp_expiry_survives_reset(client, pending):
    clock, otp, link = pending
    clock.utcnow.return_value += timedelta(minutes=10)
    assert verify(client, otp[EMAIL]).status_code == 400
    assert reset(client, link[EMAIL]).status_code == 200
    assert verify(client, otp[EMAIL]).status_code == 400
    assert not state().is_verified


def test_resend_cannot_extend_reset(client, pending):
    clock, otp, link = pending
    clock.utcnow.return_value += timedelta(minutes=59)
    assert client.post(API + "resend-otp", json={"email": EMAIL}).status_code == 200
    clock.utcnow.return_value += timedelta(minutes=1)
    assert reset(client, link[EMAIL]).status_code == 400
    assert verify(client, otp[EMAIL]).status_code == 200
    assert login(client, EMAIL, "original").status_code == 200


@pytest.mark.parametrize("field", ["verification_expires", "reset_password_expires"])
def test_missing_deadline_fails_closed(client, pending, field):
    from app.core.database import SessionLocal
    from app.models import User

    _, otp, link = pending
    with SessionLocal() as db:
        setattr(db.query(User).filter_by(email=EMAIL).one(), field, None)
        db.commit()
    assert verify(client, otp[EMAIL]).status_code == (400 if field == "verification_expires" else 200)
    assert reset(client, link[EMAIL]).status_code == (400 if field == "reset_password_expires" else 200)


def test_upgrade_previous_users(client, database_url):
    from sqlalchemy.orm import Session
    from app.core.database import engine
    from app.core.security import get_password_hash
    from app.routers.auth import login as login_endpoint
    from fastapi.security import OAuth2PasswordRequestForm

    assert engine.url == database_url
    sql = (Path(__file__).resolve().parents[1] / "migrations" /
           "001_split_verification_expiry.sql").read_text()
    with engine.begin() as conn:
        run = conn.exec_driver_sql
        # Shadow users on this connection only, reproducing the Phase 1C columns.
        run("CREATE TEMP TABLE users (LIKE public.users INCLUDING ALL) ON COMMIT DROP")
        run("ALTER TABLE pg_temp.users DROP COLUMN verification_expires")
        run("""INSERT INTO users (id, email, password_hash, role, is_verified, is_blocked,
                                  verification_token, reset_password_token, reset_password_expires)
               VALUES (1, %s, %s, 'LANDLORD', true, false, NULL, 'link', now()),
                      (2, 'pending@example.com', 'hash', 'TENANT', false, false, 'code', NULL, now()),
                      (3, 'blocked@example.com', 'hash', 'TENANT', false, true, 'code', 'link2', now())
            """, (EMAIL, get_password_hash("existing")))
        identity = "SELECT id, email, password_hash, role, is_verified, is_blocked FROM users ORDER BY id"
        before = run(identity).all()
        run(sql)
        assert run(identity).all() == before
        assert run("""SELECT count(*) FROM users WHERE verification_token IS NULL
                       AND verification_expires IS NULL AND reset_password_token IS NULL
                       AND reset_password_expires IS NULL""").scalar_one() == 3
        with Session(bind=conn) as db:
            form = OAuth2PasswordRequestForm(username=EMAIL, password="existing")
            assert login_endpoint(form, db)["token_type"] == "bearer"
        run("""UPDATE users SET verification_token='fresh', verification_expires=now(),
               reset_password_token='fresh-link', reset_password_expires=now() WHERE id=2""")
        fresh = run("SELECT * FROM users ORDER BY id").all()
        run(sql)
        assert run("SELECT * FROM users ORDER BY id").all() == fresh
