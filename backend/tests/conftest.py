"""Start a fresh PostgreSQL cluster before importing any DreamHomes modules."""

import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import dotenv
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import URL


@pytest.fixture(scope="session")
def database_url():
    for command in ("initdb", "pg_ctl"):
        if not shutil.which(command):
            pytest.fail(f"Add PostgreSQL server binaries to PATH (missing {command})")

    # Keep socket paths short on macOS. No TCP listener or existing server.
    with TemporaryDirectory(prefix="dreamhomes-", dir="/tmp") as directory:
        root = Path(directory)
        data = root / "data"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        subprocess.run(
            ["initdb", "-D", data, "-U", "smoke", "--auth-local=trust",
             "--auth-host=reject", "--no-locale", "-E", "UTF8"],
            env=env, check=True, stdout=subprocess.DEVNULL,
        )
        ctl = ["pg_ctl", "-D", data, "-w"]
        subprocess.run(
            [*ctl, "-l", root / "postgres.log", "-o",
             f"-c listen_addresses='' -k {root}", "start"],
            env=env, check=True,
        )
        try:
            yield URL.create(
                "postgresql+psycopg2", username="smoke", database="postgres",
                query={"host": str(root)},
            )
        finally:
            subprocess.run([*ctl, "-m", "fast", "stop"], env=env, check=True)


@pytest.fixture(scope="session")
def client(database_url, tmp_path_factory):
    # main.py runs create_all at import time. Overriding get_db later is too late.
    if any(name.startswith("app.") for name in sys.modules):
        pytest.fail("Import DreamHomes only after the smoke database is configured")

    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(tmp_path_factory.mktemp("settings"))
        patch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
        for key in list(os.environ):
            if key.upper().startswith(("PG", "SMTP_", "CLOUDINARY_", "DATABASE_URL",
                                       "FRONTEND_URL", "CORS_ORIGINS")):
                patch.delenv(key)
        patch.setenv("DATABASE_URL", str(database_url))
        patch.setenv("SECRET_KEY", secrets.token_urlsafe(32))
        patch.setenv("ALGORITHM", "HS256")
        for setting in ("CLOUD_NAME", "API_KEY", "API_SECRET"):
            patch.setenv(f"CLOUDINARY_{setting}", "test-only")

        def forbidden(*args, **kwargs):
            pytest.fail("External services must be mocked during smoke tests")

        patch.setattr("smtplib.SMTP", forbidden)
        patch.setattr("smtplib.SMTP_SSL", forbidden)
        patch.setattr("cloudinary.uploader.upload", forbidden)
        patch.setattr(
            "apscheduler.schedulers.background.BackgroundScheduler.start",
            lambda self: None,
        )

        from app.core.database import engine

        if engine.url != database_url:
            pytest.fail("Unexpected database configuration, refusing to import app")
        try:
            from app.main import app

            with TestClient(app) as test_client:
                yield test_client
        finally:
            engine.dispose()


@pytest.fixture(autouse=True)
def isolate_records(client, database_url):
    """Clear committed HTTP and WebSocket writes only inside the disposable cluster."""
    from app.core.database import Base, engine

    yield
    if engine.url != database_url:
        pytest.fail("Unexpected database during test teardown")
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
