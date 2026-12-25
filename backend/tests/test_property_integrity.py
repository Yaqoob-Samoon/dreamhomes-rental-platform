"""Listing contracts, using only the disposable PostgreSQL fixture."""
import pytest

from test_properties import BASE, FIELDS, ids, world

EDITABLE = [*FIELDS, "parking", "furnished"]


def snapshot(pid):
    from app.core.database import SessionLocal
    from app.models import Property

    with SessionLocal() as db:
        row = db.get(Property, pid)
        return {column.name: getattr(row, column.name) for column in Property.__table__.columns}


@pytest.mark.parametrize("field", EDITABLE)
def test_null_update_is_atomic(client, world, field):
    pid = world.ids["LIVE"]
    before = snapshot(pid)
    change = {"rent": 1} if field != "rent" else {"title": "Changed"}
    response = client.put(f"{BASE}/{pid}", headers=world.owner.headers,
                          json={**change, field: None})
    after = snapshot(pid)
    assert (response.status_code, after[field], after == before) == (422, before[field], True)
    assert response.json()["detail"][0]["loc"] == ["body", field]


def test_rejected_description_preserves_all_read_paths(client, world):
    pid = world.ids["LIVE"]
    path = f"{BASE}/{pid}"
    owner = world.owner.headers
    assert client.put(path, headers=owner, json={"description": None}).status_code == 422
    detail = client.get(path)
    assert detail.status_code == 200 and detail.json()["description"] == FIELDS["description"]
    assert detail.json() in client.get(BASE + "/").json()
    assert pid in ids(client.get(BASE + "/me/managed", headers=owner))
    result = client.post(BASE + "/assistant/chat", json={"message": "best", "context_ids": [pid]})
    assert result.status_code == 200 and result.json()["properties"] == [detail.json()]


def test_update_contract_matches_create_and_excludes_lifecycle(client):
    models = client.get("/openapi.json").json()["components"]["schemas"]
    update = models["PropertyUpdate"]
    assert not update.get("required") and update["additionalProperties"] is False
    assert set(update["properties"]) == set(models["PropertyCreate"]["properties"]) == set(EDITABLE)
    for name, field in update["properties"].items():
        assert field["type"] == models["PropertyCreate"]["properties"][name]["type"]


def test_valid_partial_updates_and_nullable_dates(client, world):
    pid = world.ids["LEGACY"]
    path = f"{BASE}/{pid}"
    owner = world.owner.headers
    before = snapshot(pid)
    assert before["expires_at"] is before["published_at"] is None
    response = client.put(path, headers=owner, json={"parking": True, "bedrooms": 0})
    assert response.status_code == 200
    assert response.json()["published_at"] is response.json()["expires_at"] is None
    after = snapshot(pid)
    assert after == dict(before, status="PENDING_REVIEW", parking=True, bedrooms=0, version=before["version"] + 1,
                         updated_at=after["updated_at"])
    assert client.put(path, headers=owner, json={"parking": False}).json()["parking"] is False
    assert client.put(path, headers=owner, json={}).status_code == 200
    assert client.get(path).status_code == 404
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200
    assert client.get(path).json()["bedrooms"] == 0


@pytest.mark.parametrize("field,value", [
    ("rent", "NaN"), ("area", "Infinity"), ("bedrooms", 2**31), ("bathrooms", -2**31 - 1),
])
def test_numeric_storage_contract(client, world, field, value):
    pid = world.ids["LIVE"]
    before = snapshot(pid)
    owner = world.owner.headers
    assert client.put(f"{BASE}/{pid}", headers=owner, json={field: value}).status_code == 422
    assert snapshot(pid) == before
    assert client.post(BASE + "/", headers=owner, json={**FIELDS, field: value}).status_code == 422


def test_incomplete_listing_isolated_and_repairable(client, world):
    from app.core.database import SessionLocal
    from app.models import Property

    broken, good = world.ids["LIVE"], world.ids["LEGACY"]
    path = f"{BASE}/{broken}"
    managed = BASE + "/me/managed"
    owner, tenant = world.owner.headers, world.tenant.headers
    assert client.post(path + "/favorite", headers=tenant).status_code == 200
    with SessionLocal.begin() as db:
        db.get(Property, broken).description = None
    before = snapshot(broken)
    assert ids(client.get(BASE + "/?limit=1")) == {good}
    assert client.get(path).status_code == 404
    assert client.get(path + "/reviews").status_code == 404
    assert ids(client.get(managed, headers=owner)) == set(world.ids.values()) - {broken}
    assert client.get(f"{managed}/{broken}", headers=owner).status_code == 409
    assert client.get(f"{managed}/{broken}", headers=world.other.headers).status_code == 403
    assert ids(client.get(BASE + "/me/favorites", headers=tenant)) == set()
    assert ids(client.get(BASE + "/recommendations/me", headers=tenant)) == {good}
    for body in [{"message": "Karachi"}, {"message": "best", "context_ids": [broken, good]}]:
        result = client.post(BASE + "/assistant/chat", json=body)
        assert result.status_code == 200
        assert [p["id"] for p in result.json()["properties"]] == [good]
    assert client.put(path, headers=owner, json={"rent": 1}).status_code == 409
    assert snapshot(broken) == before

    repair = {"description": "Owner supplied description"}
    assert client.put(path, headers=world.other.headers, json=repair).status_code == 403
    assert client.put(path, headers=owner, json=repair).status_code == 200
    assert client.get(path).status_code == 404
    assert client.put(path + "/approve", headers=world.admin.headers).status_code == 200
    assert client.get(path).json()["description"] == repair["description"]
    assert ids(client.get(BASE + "/me/favorites", headers=tenant)) == {broken}
    assert ids(client.get(managed, headers=owner)) == set(world.ids.values())


@pytest.mark.parametrize("field", [*EDITABLE, "landlord_id", "status", "created_at", "updated_at"])
def test_incomplete_fields_excluded_from_collections(client, world, field):
    from sqlalchemy import update
    from app.core.database import SessionLocal
    from app.models import Property

    pid = world.ids["LIVE"]
    with SessionLocal.begin() as db:
        db.execute(update(Property).where(Property.id == pid).values({field: None}))
    assert snapshot(pid)[field] is None
    assert ids(client.get(BASE + "/")) == {world.ids["LEGACY"]}
    assert pid not in ids(client.get(BASE + "/me/managed", headers=world.owner.headers))


def test_incomplete_moderation_and_images(client, world, monkeypatch):
    from app.core.database import SessionLocal
    from app.models import Property, PropertyImage

    pending = world.ids["PENDING_REVIEW"]
    live = world.ids["LIVE"]
    with SessionLocal.begin() as db:
        db.get(Property, pending).city = None
        db.add(PropertyImage(property_id=live, image_url=None))
    admin = world.admin.headers
    assert ids(client.get("/api/admin/properties/pending", headers=admin)) == set()
    assert client.put(f"{BASE}/{pending}/approve", headers=admin).status_code == 409
    assert snapshot(pending)["status"] == "PENDING_REVIEW"
    assert ids(client.get(BASE + "/")) == {world.ids["LEGACY"]}
    assert client.get(f"{BASE}/{live}").status_code == 404

    monkeypatch.setattr("cloudinary.uploader.upload", lambda *args, **kwargs: {})
    good = world.ids["LEGACY"]
    result = client.post(f"{BASE}/{good}/images", headers=world.owner.headers,
                         files={"files": ("image.jpg", b"synthetic")})
    assert result.status_code == 500
    assert client.get(f"{BASE}/{good}").json()["images"] == []
