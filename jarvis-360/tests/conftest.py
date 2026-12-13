import os

import pytest
from fastapi.testclient import TestClient

from jarvis import security
from jarvis.api.app import create_app
from jarvis.config import Settings, set_settings

PW = "ClaveSegura2026!"


@pytest.fixture()
def client():
    security._failures.clear()
    url = os.getenv("JARVIS_TEST_DB", "sqlite://")
    set_settings(Settings(env="dev", database_url=url, secret_key="test-secret-test-secret-test-secret-123"))
    if not url.startswith("sqlite"):  # Postgres: cerrar sesiones residuales y dejar esquema limpio
        from sqlalchemy import create_engine, text
        e = create_engine(url, isolation_level="AUTOCOMMIT")
        with e.connect() as c:
            c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()"))
            c.execute(text("DROP SCHEMA public CASCADE")); c.execute(text("CREATE SCHEMA public"))
        e.dispose()
    return TestClient(create_app(url))


def auth(client, email="gerencia@example.com", name="Propietario"):
    client.post("/api/auth/bootstrap", json={"email": email, "name": name, "password": PW})
    t = client.post("/api/auth/login", json={"email": email, "password": PW}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture()
def h(client):
    return auth(client)
