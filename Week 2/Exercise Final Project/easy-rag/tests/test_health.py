from fastapi.testclient import TestClient

from app.main import create_app


def test_health_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_page_is_served() -> None:
    client = TestClient(create_app())

    response = client.get("/")

    assert response.status_code == 200
    assert "Easy RAG" in response.text
    assert 'id="messages"' in response.text
    assert 'id="composer"' in response.text


def test_static_assets_are_served() -> None:
    client = TestClient(create_app())

    assert client.get("/css/style.css").status_code == 200
    assert client.get("/js/app.js").status_code == 200