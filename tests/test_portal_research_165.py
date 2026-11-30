from unittest.mock import AsyncMock, patch
import httpx
from fastapi.testclient import TestClient
from app import app
from portal_research_165 import OPERATIONS

client = TestClient(app, base_url="https://testserver")
session = {
    "csrf": "test-csrf",
    "token": "test-token",
    "role": "user",
}

def test_routes_and_operations_exist():
    paths = app.openapi()["paths"]
    for _, method, path, _ in OPERATIONS.values():
        assert method.lower() in paths.get(path, {})
    assert "/portal/research" not in paths

def test_research_requires_session():
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=None)):
        assert client.get("/portal/research").status_code == 401
        assert client.post("/portal/research").status_code == 401

def test_research_page():
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)):
        response = client.get("/portal/research")
    assert response.status_code == 200
    assert "Centro de investigación jurisprudencial" in response.text
    assert "test-token" not in response.text

def test_research_rejects_invalid_requests():
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)):
        for data, expected in [
            ({"csrf": "incorrecto", "operation": "tc"}, 403),
            ({"csrf": "test-csrf", "operation": "register"}, 400),
            ({"csrf": "test-csrf", "operation": "tc"}, 400),
            ({"csrf": "test-csrf", "operation": "tc",
              "q": "sentencia", "year": "abc"}, 400),
            ({"csrf": "test-csrf", "operation": "tc",
              "q": "sentencia", "path": "/v1/admin/users"}, 400),
        ]:
            assert client.post(
                "/portal/research", data=data
            ).status_code == expected

def test_search_forwards_only_authorized_parameters():
    upstream = AsyncMock()
    upstream.__aenter__.return_value = upstream
    upstream.request.return_value = httpx.Response(
        200, json={"status": "CANDIDATES_FOUND",
                   "title": "<script>alert(1)</script>"}
    )
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)), patch(
        "portal_research_165.httpx.AsyncClient",
        return_value=upstream
    ):
        response = client.post("/portal/research", data={
            "csrf": "test-csrf", "operation": "tc",
            "q": "TC/0019/24", "limit": "3"
        })
    assert response.status_code == 200
    assert "CANDIDATES_FOUND" in response.text
    assert "<script>alert(1)</script>" not in response.text
    upstream.request.assert_awaited_once_with(
        "GET", "/v1/tc/search",
        headers={"Authorization": "Bearer test-token"},
        params={"q": "TC/0019/24", "limit": 3}
    )


def test_research_without_real_session_is_denied():
    anonymous = TestClient(
        app, base_url="https://testserver"
    )
    assert anonymous.get(
        "/portal/research"
    ).status_code == 401
    assert anonymous.post(
        "/portal/research",
        data={"operation": "tc", "q": "TC/0019/24"}
    ).status_code == 401

def test_registry_remains_protected():
    anonymous = TestClient(
        app, base_url="https://testserver"
    )
    assert anonymous.get(
        "/v1/registry/decisions"
    ).status_code == 401
