"""Basic HTTP, database, authentication and model integration checks."""

import secrets


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_empty_inventory(client):
    response = client.get("/api/properties/")
    assert response.status_code == 200
    assert response.json() == []


def test_managed_listings_require_login(client):
    assert client.get("/api/properties/me/managed").status_code == 401


def test_tenant_registration_and_login(client, monkeypatch):
    from app.routers import auth

    mailbox = {}
    monkeypatch.setattr(auth, "send_otp_email", mailbox.__setitem__)
    email = "tenant@example.com"
    password = secrets.token_urlsafe(20)
    response = client.post("/api/auth/register", json={
        "name": "Smoke Tenant", "email": email, "password": password,
    })
    assert response.status_code == 201
    assert response.json()["role"] == "TENANT"
    verified = client.post("/api/auth/verify-otp", json={
        "email": email, "otp": mailbox[email],
    })
    assert verified.status_code == 200
    login = client.post("/api/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200
    profile = client.get("/api/auth/users/me", headers={
        "Authorization": f"Bearer {login.json()['access_token']}",
    })
    assert profile.status_code == 200
    assert profile.json()["email"] == email
    assert profile.json()["is_verified"] is True


def test_rent_prediction(client):
    response = client.post("/api/properties/predict-rent", json={
        "city": "Karachi", "area": 1200, "bedrooms": 2, "bathrooms": 2,
    })
    assert response.status_code == 200
    data = response.json()
    assert 0 < data["price_range_min"] <= data["estimated_rent"] <= data["price_range_max"]
