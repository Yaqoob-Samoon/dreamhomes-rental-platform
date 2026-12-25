"""Schema tests run only inside the suite's disposable PostgreSQL cluster."""
from pathlib import Path

import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError

from test_properties import BASE, world

ROOT = Path(__file__).resolve().parents[1]
PHASE1 = (ROOT / "tests/fixtures/phase1_071e203.sql").read_text()
AUDIT = (ROOT / "audits/rental_history.sql").read_text()
OUTBOX = (ROOT / "migrations/007_notification_outbox.sql").read_text()
ATOMIC = (ROOT / "migrations/006_atomic_applications.sql").read_text()
MIGRATIONS = [next((ROOT / "migrations").glob(f"{n:03}_*.sql")).read_text() for n in (3, 4, 5)]


@pytest.fixture
def schema(client, database_url):
    from app.core.database import engine

    assert engine.url == database_url
    with engine.connect() as conn:
        run = conn.exec_driver_sql
        run("CREATE SCHEMA rental_test")
        run("SET search_path TO rental_test")
        conn.commit()
        try:
            yield conn
        finally:
            conn.rollback()
            run("RESET search_path")
            run("DROP SCHEMA rental_test CASCADE")
            conn.commit()


def migrate(conn):
    for sql in MIGRATIONS:
        with conn.begin():
            conn.exec_driver_sql(sql)


def catalog(conn):
    run = conn.exec_driver_sql
    return (
        run("""SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default, is_identity
               FROM information_schema.columns WHERE table_schema = current_schema()
               ORDER BY 1,2""").all(),
        run("""SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
               FROM pg_constraint WHERE connamespace = current_schema()::regnamespace
               ORDER BY 1,2""").all(),
        run("""SELECT tablename, indexname, split_part(indexdef, ' USING ', 2), indisunique
               FROM pg_indexes JOIN pg_index ON indexrelid = indexname::regclass
               WHERE schemaname = current_schema() ORDER BY 1,2""").all(),
        run("""SELECT typname, enumlabel FROM pg_enum JOIN pg_type ON enumtypid = pg_type.oid
               WHERE typnamespace = current_schema()::regnamespace ORDER BY typname, enumsortorder""").all(),
    )


def test_upgrade_matches_fresh_metadata(schema):
    from app.core.database import Base

    run = schema.exec_driver_sql
    with schema.begin():
        Base.metadata.create_all(schema)
        fresh = catalog(schema)
    migrate(schema)
    with schema.begin():
        assert catalog(schema) == fresh
        Base.metadata.drop_all(schema)
        run(PHASE1)
        assert run("SELECT enum_range(NULL::applicationstatus)::text").scalar() == "{PENDING,APPROVED,REJECTED}"
    for _ in range(2):
        migrate(schema)
        with schema.begin():
            run(ATOMIC)
            run(OUTBOX)
    with schema.begin():
        assert catalog(schema) == fresh
        assert run("SELECT 'WITHDRAWN'::applicationstatus").scalar() == "WITHDRAWN"


SEED = """
INSERT INTO users(id,role) VALUES (1,'LANDLORD'),(2,'TENANT'),(3,'TENANT'),(4,'ADMIN');
INSERT INTO properties(id,landlord_id,status,rent)
VALUES (10,1,'PUBLISHED',123),(11,1,'RENTED',456),(12,1,'EXPIRED',789);
INSERT INTO rental_applications(id,property_id,tenant_id,landlord_id,status,occupants,
                                move_in_date,created_at,updated_at)
SELECT id,p,t,1,s::applicationstatus,n,'2020-01-01',now(),now()
FROM (VALUES (20,10,2,'APPROVED',1),(21,10,3,'APPROVED',2),
             (22,12,2,'PENDING',0),(23,12,2,'PENDING',16),
             (24,NULL,3,'APPROVED',1)) AS data(id,p,t,s,n);
INSERT INTO reviews(id,property_id,tenant_id,rating,created_at,comment)
VALUES (30,10,2,5,now(),'ok'),(31,10,2,6,now(),'bad'),(32,10,NULL,1,now(),'unknown');
INSERT INTO messages(id,sender_id,receiver_id) VALUES (40,2,1);
"""


def test_historical_audit_and_holds(schema):
    run = schema.exec_driver_sql
    with schema.begin():
        run(PHASE1)
        run(SEED)
        # Simulate one missing historical FK on a drifted database.
        run("ALTER TABLE inquiries DROP CONSTRAINT inquiries_property_id_fkey")
        run("INSERT INTO inquiries(id,tenant_id,landlord_id,property_id) VALUES (50,2,1,999)")
        originals = {t: run(f"SELECT to_jsonb(t) FROM {t} t ORDER BY id").scalars().all()
                     for t in ("users", "properties", "rental_applications", "reviews", "messages", "inquiries")}
    with schema.begin():
        run("SET TRANSACTION READ ONLY")
        findings = run(AUDIT).all()
        assert findings == [
            ("DUPLICATE_PENDING", "application", [22, 23]),
            ("DUPLICATE_REVIEW", "review", [30, 31]),
            ("INVALID_APPLICATION", "application", [22]),
            ("INVALID_APPLICATION", "application", [23]),
            ("INVALID_REFERENCE", "application", [24]),
            ("INVALID_REFERENCE", "inquiry", [50]),
            ("INVALID_REFERENCE", "review", [32]),
            ("INVALID_REVIEW", "review", [31]),
            ("MULTIPLE_APPROVALS", "application", [20, 21]),
            ("STATUS_CONFLICT", "property", [10]),
            ("STATUS_CONFLICT", "property", [11]),
        ]
    migrate(schema)
    with schema.begin():
        assert run(AUDIT).all() == findings
        assert run("SELECT count(*) FROM rentals").scalar() == 0
        assert run("SELECT DISTINCT verification,rental_id FROM reviews").all() == [("LEGACY_UNVERIFIED", None)]
        assert run("SELECT DISTINCT version, decided_at, decision_reason FROM rental_applications").all() == [(1, None, None)]
        assert run("SELECT property_id,application_id FROM legacy_rental_cases WHERE resolved_at IS NULL "
                   "ORDER BY application_id").all() == [(10, 20), (10, 21), (None, 24), (11, None)]
        run("UPDATE legacy_rental_cases SET resolved_at=now(),resolved_by=4,evidence_ref='fixture' "
            "WHERE application_id=20")
        saved = run("SELECT * FROM legacy_rental_cases ORDER BY id").all()
    migrate(schema)
    with schema.begin():
        assert run("SELECT * FROM legacy_rental_cases ORDER BY id").all() == saved
        for table, rows in originals.items():
            current = run(f"SELECT to_jsonb(t) FROM {table} t ORDER BY id").scalars().all()
            assert [{k: row[k] for k in rows[0]} for row in current] == rows


def test_rental_constraints_and_cycles(schema):
    run = schema.exec_driver_sql
    with schema.begin():
        run(PHASE1)
    migrate(schema)
    with schema.begin():
        run(SEED)
        def rejected(sql):
            with pytest.raises(IntegrityError), schema.begin_nested():
                run(sql)

        insert = """INSERT INTO rentals(application_id,property_id,tenant_id,landlord_id,agreed_rent,move_in_date)
                    VALUES """
        rejected(insert + "(22,12,2,1,100,'2030-01-01')")
        rejected(insert + "(20,10,3,1,100,'2030-01-01')")
        rejected(insert + "(20,10,2,1,'NaN','2030-01-01')")
        run(insert + "(20,10,2,1,100,'2030-01-01')")
        second = insert + "(21,10,3,1,101,'2031-01-01')"
        rejected(second)
        rejected("UPDATE rentals SET status='CONFIRMED'")
        rejected("UPDATE rentals SET status='CANCELLED'")
        rejected("DELETE FROM rental_applications WHERE id=20")
        run("""UPDATE rentals SET status='CONFIRMED', confirmed_at=now(),
               tenant_confirmed_at=now(), landlord_confirmed_at=now()""")
        rejected(second)
        rejected("UPDATE rentals SET status='COMPLETED',completed_at=now()")
        run("""UPDATE rentals SET status='COMPLETED',completed_at=now(),
               tenant_completed_at=now(),landlord_completed_at=now()""")
        rejected(insert + "(20,10,2,1,100,'2030-01-01')")
        review = """INSERT INTO reviews(tenant_id,property_id,rental_id,verification,rating)
                    SELECT 2,10,id,'VERIFIED',4 FROM rentals"""
        rejected(review.replace("SELECT 2", "SELECT 3"))
        run(review)
        rejected(review)
        run(second)
        run("""UPDATE rentals SET status='CANCELLED',cancelled_at=now(),cancellation_reason='fixture'
               WHERE application_id=21""")
        assert run("SELECT count(*) FROM rentals").scalar() == 2


def test_enum_drift_aborts(schema):
    with schema.begin():
        schema.exec_driver_sql(PHASE1)
        schema.exec_driver_sql("CREATE TYPE rentalstatus AS ENUM ('UNKNOWN')")
    with pytest.raises(DBAPIError, match="Unexpected rental status"):
        migrate(schema)


def test_restricted_decisions_and_rental_routes(client):
    from app.schemas import ApplicationUpdate
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ApplicationUpdate(status="WITHDRAWN")
    paths = client.get("/openapi.json").json()["paths"]
    actual = {(method, path) for path, operations in paths.items() if "/rentals" in path
              for method in operations}
    assert actual == {
        ("get", "/api/rentals/me"), ("get", "/api/rentals/{rental_id}"),
        ("put", "/api/rentals/{rental_id}/confirm"), ("put", "/api/rentals/{rental_id}/complete"),
        ("put", "/api/rentals/{rental_id}/cancel"),
    }
    assert all(paths[path][method]["security"] == [{"OAuth2PasswordBearer": []}] for method, path in actual)


def test_rescan_preserves_cases_and_finds_late_approvals(schema):
    from sqlalchemy import update
    from app.models import RentalApplication

    run = schema.exec_driver_sql
    with schema.begin():
        run(PHASE1)
        run(SEED)
    migrate(schema)
    with schema.begin():
        app = RentalApplication.__table__
        schema.execute(update(app).where(app.c.id == 22).values(status="APPROVED"))
        assert run("SELECT version FROM rental_applications WHERE id=22").scalar() == 2
    migrate(schema)
    with schema.begin():
        assert run("SELECT count(*) FROM legacy_rental_cases WHERE resolved_at IS NULL").scalar() == 5
        assert run("SELECT property_id FROM legacy_rental_cases WHERE application_id=22").scalar() == 12
        assert run("SELECT count(*) FROM rentals").scalar() == 0


def test_foundation_rollback_and_retry(schema):
    run = schema.exec_driver_sql
    with schema.begin():
        run(PHASE1)
        run(SEED)
    with schema.begin():
        run(MIGRATIONS[0])
    with pytest.raises(DBAPIError, match="division by zero"), schema.begin():
        run(MIGRATIONS[1])
        run("SELECT 1/0")
    with schema.begin():
        assert run("SELECT to_regclass('rentals')").scalar() is None
        assert run("SELECT count(*) FROM rental_applications").scalar() == 5
    migrate(schema)


def test_unmatched_history_delete_conflict(client, world):
    from app.core.database import SessionLocal
    from app.models import LegacyRentalCase

    pid = world.ids["RENTED"]
    with SessionLocal.begin() as db:
        db.add(LegacyRentalCase(property_id=pid, issue="UNMATCHED_RENTED"))
    assert client.delete(f"{BASE}/{pid}", headers=world.owner.headers).status_code == 409
    with SessionLocal() as db:
        assert db.query(LegacyRentalCase).filter_by(property_id=pid).count() == 1


def test_index_collision_aborts(schema):
    with schema.begin():
        schema.exec_driver_sql(PHASE1)
        schema.exec_driver_sql("CREATE INDEX uq_rental_active ON properties(id)")
    with pytest.raises(DBAPIError, match="Unexpected rental foundation index"):
        migrate(schema)


def phase_2d1(conn):
    """Build a populated pre-006 database, including a tracked historical approval."""
    with conn.begin():
        run = conn.exec_driver_sql
        run(PHASE1)
        run("""INSERT INTO users(id,role) VALUES (1,'LANDLORD'), (2,'TENANT'), (3,'TENANT'), (4,'ADMIN');
               INSERT INTO properties(id,landlord_id,status) VALUES (10,1,'PUBLISHED'), (11,1,'EXPIRED');
               INSERT INTO rental_applications(id,property_id,tenant_id,landlord_id,status,
                                               occupants,move_in_date,created_at,updated_at)
               VALUES (20,10,2,1,'APPROVED',1,'2020-01-01',now(),now()),
                      (21,11,3,1,'PENDING',2,'2020-01-01',now(),now())""")
    migrate(conn)


@pytest.mark.parametrize("bad_sql,reason", [
    ("UPDATE rental_applications SET occupants=16 WHERE id=21", "Invalid historical"),
    ("UPDATE rental_applications SET property_id=NULL WHERE id=20", "Invalid historical"),
    ("UPDATE rental_applications SET landlord_id=3 WHERE id=21", "Invalid historical"),
    ("UPDATE rental_applications SET status='APPROVED' WHERE id=21", "Untracked"),
    ("INSERT INTO rental_applications(property_id, tenant_id, status) VALUES (11,3,'PENDING')",
     "Duplicate pending"),
    ("CREATE UNIQUE INDEX uq_application_pending ON rental_applications(id)", "Unexpected pending"),
])
def test_006_anomaly_rolls_back(schema, bad_sql, reason):
    phase_2d1(schema)
    run = schema.exec_driver_sql
    with schema.begin():
        run(bad_sql)
        before = run("SELECT * FROM rental_applications ORDER BY id").all()
        previous = catalog(schema)
    with pytest.raises(DBAPIError, match=reason), schema.begin():
        run(ATOMIC)
    with schema.begin():
        assert previous == catalog(schema)
        assert run("SELECT * FROM rental_applications ORDER BY id").all() == before


def test_006_populated_upgrade_and_guards(schema):
    phase_2d1(schema)
    run = schema.exec_driver_sql
    with schema.begin():
        original = run("SELECT * FROM rental_applications ORDER BY id").all()
        holds = run("SELECT * FROM legacy_rental_cases").all()
    for _ in range(2):
        with schema.begin():
            run(ATOMIC)
    with schema.begin():
        assert run("SELECT * FROM rental_applications ORDER BY id").all() == original
        assert run("SELECT * FROM legacy_rental_cases").all() == holds
        assert run("SELECT count(*) FROM rentals").scalar() == 0
        for sql, code in [
            ("UPDATE rental_applications SET status='PENDING', version=2 WHERE id=20", "23514"),
            ("UPDATE rental_applications SET status='WITHDRAWN', version=2 WHERE id=21", "23514"),
            ("UPDATE rental_applications SET occupants=0, version=2 WHERE id=21", "23514"),
            ("""INSERT INTO rental_applications(id,property_id,tenant_id,landlord_id,status,
                occupants,move_in_date,created_at,updated_at)
                VALUES (22,11,3,1,'PENDING',2,'2031-01-01',now(),now())""", "23505"),
            ("""INSERT INTO rentals(application_id,property_id,tenant_id,landlord_id,move_in_date,agreed_rent)
                VALUES (20,10,2,1,'2031-01-01',100)""", "23514"),
        ]:
            with pytest.raises(IntegrityError) as conflict, schema.begin_nested():
                run(sql)
            assert conflict.value.orig.pgcode == code
