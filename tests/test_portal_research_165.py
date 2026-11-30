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


def test_tc_identifier_normalization():
    from decision_number import canonical_tc_identifier
    assert canonical_tc_identifier("0019/24") == "TC/0019/24"
    assert canonical_tc_identifier("tc/19/24") == "TC/0019/24"
    assert canonical_tc_identifier("0019") is None
    assert canonical_tc_identifier("tutela judicial") is None


def test_tc_abbreviated_identifier_forwarding():
    upstream = AsyncMock()
    upstream.__aenter__.return_value = upstream
    upstream.request.return_value = httpx.Response(
        200, json={"status": "CANDIDATES_FOUND"}
    )
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)), patch(
        "portal_research_165.httpx.AsyncClient",
        return_value=upstream
    ):
        response = client.post("/portal/research", data={
            "csrf": "test-csrf", "operation": "tc",
            "q": "0019/24", "limit": "3"
        })
    assert response.status_code == 200
    assert upstream.request.call_args.kwargs["params"]["q"] == "TC/0019/24"


def test_tc_conflicting_year_is_rejected():
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)):
        response = client.post("/portal/research", data={
            "csrf": "test-csrf", "operation": "tc",
            "q": "TC/0019/24", "year": "2025"
        })
    assert response.status_code == 400


def test_pdf_download_requires_session():
    assert client.get(
        "/portal/research/document/1"
    ).status_code == 401


def test_verified_pdf_download():
    with patch("portal_research_165.active_session",
               new=AsyncMock(return_value=session)), patch(
        "registry.get_verified_document",
        return_value={
            "official_document_verified": True,
            "document_bytes": b"%PDF-test",
        }
    ):
        response = client.get("/portal/research/document/1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == b"%PDF-test"


def test_candidate_cannot_offer_verified_download():
    from portal_research_165 import render_result
    result = render_result({
        "results": [{
            "id": 1,
            "decision_number": "TC/0019/24",
            "official_document_verified": False,
            "document_bytes_persisted": True,
        }]
    }, "{}", 200)
    assert "Candidato pendiente de verificación" in result
    assert "/portal/research/document/" not in result
