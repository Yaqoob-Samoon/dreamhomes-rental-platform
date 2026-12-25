"""Authentication contracts used by the browser."""
import pytest
from starlette.websockets import WebSocketDisconnect

from test_auth import account, admin, connect, login, toggle
from test_rate_limits import EMAIL, clock, mailbox, request


def test_browser_retry_headers(client, mailbox, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 17)
    monkeypatch.setattr(settings, "OTP_RESEND_LIMIT", 1)
    origin = "http://localhost:5173"
    for status in (200, 429):
        res = client.post("/api/auth/resend-otp", headers={"Origin": origin}, json={"email": EMAIL})
        assert res.status_code == status
        assert res.headers["access-control-allow-origin"] == origin
        assert res.headers["access-control-expose-headers"] == "Retry-After"
        assert res.headers["retry-after"] == "3600"
    denied = client.post("/api/auth/resend-otp", headers={"Origin": "https://example.org"},
                         json={"email": EMAIL})
    assert "access-control-allow-origin" not in denied.headers


def test_dynamic_resend_delay(client, mailbox, clock, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 17)
    assert request(client, "resend-otp").headers["retry-after"] == "17"
    clock(8)
    assert request(client, "resend-otp").headers["retry-after"] == "9"


def test_reset_revokes_sessions_and_socket(client, account, monkeypatch):
    from app.routers import auth

    member = account()
    other = account()
    links = {}
    monkeypatch.setattr(auth, "send_reset_password_email", links.__setitem__)
    profile = "/api/auth/users/me"
    path = "/api/auth/reset-password"
    password = member.password
    for new_password in ("changed-once", "changed-twice"):
        session = login(client, member.email, password).json()["access_token"]
        headers = {"Authorization": "Bearer " + session}
        assert request(client, "forgot-password", member.email).status_code == 200
        assert client.post(path, json={"token": "invalid", "new_password": new_password}).status_code == 400
        assert client.get(profile, headers=headers).status_code == 200
        with connect(client, session) as socket:
            payload = {"token": links[member.email], "new_password": new_password}
            assert client.post(path, json=payload).status_code == 200
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 1008
        for old in (member.headers, headers):
            assert client.get(profile, headers=old).status_code == 401
        assert client.get(profile, headers=other.headers).status_code == 200
        assert login(client, member.email, password).status_code == 401
        fresh = login(client, member.email, new_password).json()["access_token"]
        assert client.post(path, json=payload).status_code == 400
        assert client.get(profile, headers={"Authorization": "Bearer " + fresh}).status_code == 200
        password = new_password


def test_reset_keeps_admin_block(client, account, admin, monkeypatch):
    from app.routers import auth

    member = account()
    links = {}
    monkeypatch.setattr(auth, "send_reset_password_email", links.__setitem__)
    toggle(client, admin, member)
    request(client, "forgot-password", member.email)
    assert client.post("/api/auth/reset-password", json={
        "token": links[member.email], "new_password": "changed",
    }).status_code == 200
    assert login(client, member.email, "changed").json()["detail"] == "ACCOUNT_BLOCKED"
