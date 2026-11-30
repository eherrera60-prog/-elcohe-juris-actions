
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from public_pages_165 import router

@pytest.mark.parametrize(
    "path", ["/about", "/privacy", "/terms", "/support"]
)
def test_public_page(path):
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get(path)
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "elcohejurisrd@gmail.com" in response.text
    assert "set-cookie" not in response.headers
    assert path not in app.openapi()["paths"]
    assert "<form" not in response.text.lower()


def test_integrated_public_pages():
    from app import app as integrated_app

    client = TestClient(integrated_app)

    for path in ["/about", "/privacy", "/terms", "/support"]:
        response = client.get(path)
        assert response.status_code == 200
        assert "elcohejurisrd@gmail.com" in response.text
        assert "set-cookie" not in response.headers
        assert path not in integrated_app.openapi()["paths"]

    response = client.get(
        "/v1/tc/search", params={"q": "TC/0019/24"}
    )
    assert response.status_code == 401


def test_openai_domain_challenge():
    from app import app as integrated_app

    client = TestClient(integrated_app)
    path = "/.well-known/openai-apps-challenge"
    response = client.get(path)

    assert response.status_code == 200
    assert response.text == "1XISU4OBI1iJkr8ZTcZQRdNcA8p9PMvHWJ0wgsyXnwo"
    assert response.headers["content-type"].startswith("text/plain")
    assert "set-cookie" not in response.headers
    assert path not in integrated_app.openapi()["paths"]

    protected = client.get(
        "/v1/tc/search", params={"q": "TC/0019/24"}
    )
    assert protected.status_code == 401
