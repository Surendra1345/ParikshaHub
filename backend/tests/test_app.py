from fastapi.testclient import TestClient

from app.shared.app import create_app


async def passing() -> None:
    return None


async def failing() -> None:
    raise RuntimeError("password=secret")


def test_health_does_not_touch_dependencies():
    response = TestClient(create_app("demo", checks={"database": failing})).get("/health")
    assert response.status_code == 200
    assert response.json() == {"service": "demo", "status": "ok"}


def test_endpoint_descriptions_are_shown_only_when_asked(monkeypatch):
    monkeypatch.delenv("API_DOCS", raising=False)
    hidden = TestClient(create_app("demo"))
    assert [hidden.get(path).status_code for path in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    monkeypatch.setenv("API_DOCS", "true")
    assert TestClient(create_app("demo")).get("/openapi.json").status_code == 200


def test_ready_when_every_check_passes():
    assert TestClient(create_app("demo", checks={"database": passing})).get("/ready").status_code == 200


def test_not_ready_when_a_check_fails_without_leaking_the_reason():
    response = TestClient(create_app("demo", checks={"database": failing})).get("/ready")
    assert response.status_code == 503
    assert "secret" not in response.text
