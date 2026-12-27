from test_application_decisions import calendar, decide, submit, withdraw
from test_properties import BASE, FIELDS, world
from test_rentals import confirm, review, rid


def dashboard(client, actor):
    res = client.get("/api/dashboard", headers=actor.headers)
    assert res.status_code == 200, res.text
    assert res.headers["cache-control"] == "no-store"
    return res.json()


def test_participant_actions(client, world):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard", headers=world.admin.headers).status_code == 403
    aid = submit(client, world)
    entry, = dashboard(client, world.owner)["applications"]
    assert set(entry["actions"]) == {"reject", "approve"} and entry["version"] == 1
    assert not {"tenant_id", "landlord_id", "email"} & entry.keys()
    assert dashboard(client, world.other)["applications"] == []
    tenant = dashboard(client, world.tenant)
    assert tenant["properties"] == [] and tenant["applications"][0]["actions"] == ["withdraw"]
    assert withdraw(client, world.tenant, aid).status_code == 200
    entry, = dashboard(client, world.tenant)["applications"]
    assert entry["decision_reason"] == "APPLICANT_WITHDRAWAL" and entry["actions"] == ["reapply"]
    aid = submit(client, world)
    assert dashboard(client, world.tenant)["applications"][1]["actions"] == []
    assert decide(client, world, aid, "REJECTED").status_code == 200
    assert dashboard(client, world.tenant)["applications"][0]["actions"] == ["reapply"]


def test_holds_history_and_expiry(client, world):
    from app.core.database import SessionLocal
    from app.models import LegacyRentalCase
    submit(client, world)
    assert "delete" not in next(p for p in dashboard(client, world.owner)["properties"]
                                if p["id"] == world.ids["LIVE"])["actions"]
    with SessionLocal.begin() as db:
        db.add(LegacyRentalCase(property_id=world.ids["LIVE"], issue="UNMATCHED_RENTED"))
    data = dashboard(client, world.owner)
    listings = {p["id"]: p for p in data["properties"]}
    assert data["applications"][0]["actions"] == ["reject"]
    for status in ("LIVE", "RENTED", "ARCHIVED", "SUSPENDED"):
        assert not listings[world.ids[status]]["actions"]
    assert listings[world.ids["LIVE"]]["restricted"]
    assert listings[world.ids["OVERDUE"]]["expired"]
    assert "renew" in listings[world.ids["EXPIRED"]]["actions"]
    assert "submit" not in listings[world.ids["REJECTED"]]["actions"]


def test_rental_actions(client, world, rid):
    assert dashboard(client, world.other)["rentals"] == []
    assert set(dashboard(client, world.tenant)["rentals"][0]["actions"]) == {"confirm", "cancel"}
    confirm(client, world, rid)
    assert dashboard(client, world.owner)["rentals"][0]["actions"] == ["complete"]
    assert set(dashboard(client, world.tenant)["rentals"][0]["actions"]) == {"complete", "review"}
    assert review(client, world, rid).status_code == 201
    rental, = dashboard(client, world.tenant)["rentals"]
    assert rental["reviewed"] and rental["actions"] == ["complete"]


def test_write_versions(client, world):
    owner = world.owner.headers
    created = client.post(BASE + "/?include_version=true", headers=owner, json=FIELDS).json()
    path = f"{BASE}/{created['id']}?version={created['version']}&include_version=true"
    assert client.put(path, headers=owner, json={}).json()["version"] == 1
    assert client.put(path, headers=owner, json={"title": "New"}).json()["version"] == 2
    assert client.put(path, headers=owner, json={"title": "Old"}).status_code == 409
