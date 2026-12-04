import pytest
from fastapi.testclient import TestClient

from jarvis import security
from jarvis.api.app import create_app
from jarvis.config import Settings, set_settings

PW = "ClaveSegura2026!"


@pytest.fixture()
def client():
    security._failures.clear()
    set_settings(Settings(env="dev", database_url="sqlite://", secret_key="test-secret-test-secret-test-secret-123"))
    return TestClient(create_app("sqlite://"))


def auth(client, email="gerencia@example.com", name="Propietario"):
    client.post("/api/auth/bootstrap", json={"email": email, "name": name, "password": PW})
    t = client.post("/api/auth/login", json={"email": email, "password": PW}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture()
def h(client):
    return auth(client)
