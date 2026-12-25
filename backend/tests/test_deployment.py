"""Deployment origins, using only the isolated test settings and in-memory mail."""
import pytest
from pydantic import ValidationError


def test_local_origins(client):
    from app.core.config import settings

    assert settings.FRONTEND_URL == "http://localhost:5173"
    assert settings.CORS_ORIGINS == ["http://localhost:5173"]


def test_reset_origin_independent_of_cors(client, monkeypatch):
    from app.core import email
    from app.core.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "https://admin.example.org/, https://homes.example.org:443")
    monkeypatch.setenv("FRONTEND_URL", "https://reset.example.org/")
    config = Settings()
    assert config.CORS_ORIGINS == ["https://admin.example.org", "https://homes.example.org"]
    monkeypatch.setattr(email, "settings", config)
    messages = []
    monkeypatch.setattr(email, "send_email_sync", lambda to, subject, body: messages.append(body))
    email.send_reset_password_email("user@example.org", "synthetic")
    assert "https://reset.example.org/reset-password?token=synthetic" in messages[0]
    assert "admin.example.org" not in messages[0]


@pytest.mark.parametrize("name,value", [
    ("FRONTEND_URL", "https://one.example.org,https://two.example.org"),
    ("FRONTEND_URL", "https://example.org/reset"),
    ("FRONTEND_URL", "https://user@example.org"),
    ("FRONTEND_URL", "http://example.org"),
    ("CORS_ORIGINS", "https://example.org,*"),
    ("CORS_ORIGINS", "https://*.example.org"),
    ("CORS_ORIGINS", "https://example.org?x=1"),
    ("CORS_ORIGINS", "http://example.org"),
])
def test_unsafe_origin_rejected(client, monkeypatch, name, value):
    from app.core.config import Settings

    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()
