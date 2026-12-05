from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.services.gateway import auth
from app.shared.staff import issue_session, read_session, require_staff


def guarded() -> TestClient:
    app = FastAPI()
    app.include_router(auth.router)

    @app.get("/keys", dependencies=[Depends(require_staff("machine-token", "expert"))])
    def keys():
        return {}

    return TestClient(app)


def get(client: TestClient, token: str) -> int:
    return client.get("/keys", headers={"x-staff-token": token}).status_code


def test_only_the_named_role_gets_in(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "s")
    client = guarded()
    assert get(client, issue_session("s", "expert")) == 200
    assert get(client, "machine-token") == 200
    assert get(client, issue_session("s", "finance")) == 403
    assert get(client, issue_session("another-secret", "expert")) == 401
    assert get(client, "nonsense") == 401
    assert client.get("/keys").status_code == 401


def test_a_session_expires_and_cannot_be_edited():
    session = issue_session("s", "department", "Revenue", now=1000)
    assert read_session("s", session, now=1001)["scope"] == "Revenue"
    assert read_session("s", session, now=1000 + 9 * 3600) is None
    assert read_session("s", "A" + session, now=1001) is None


def test_sign_in(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "s")
    monkeypatch.setenv("PASSWORD_EXPERT", "pw-for-test")
    monkeypatch.setattr(auth, "FAILURE_DELAY", 0)
    client = guarded()

    def login(username: str, password: str):
        return client.post("/auth/login", json={"username": username, "password": password})

    good = login("expert", "pw-for-test")
    assert good.status_code == 200
    assert get(client, good.json()["session"]) == 200
    assert login("expert", "wrong").status_code == 401
    assert login("finance", "").status_code == 401  # no password configured
    assert login("nobody", "pw-for-test").status_code == 401
