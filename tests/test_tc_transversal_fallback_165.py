import asyncio
from unittest.mock import AsyncMock
import app
import juris_164
from legal_engine_165 import search_external_jurisprudence


def response(status, results=None):
    return {"status": status, "search_executed": True, "results": results or []}


def test_tc_mixed_route_fallback(monkeypatch):
    tc = AsyncMock(side_effect=[response("NO_RESULTS_CONFIRMED"), response("CANDIDATES_FOUND", [{"decision_number": "TC/9999/26"}])])
    monkeypatch.setattr(app, "_search_tc_candidates", tc)
    monkeypatch.setattr(juris_164, "search_scj_candidates", AsyncMock(return_value=response("NO_RESULTS_CONFIRMED")))
    result = asyncio.run(search_external_jurisprudence("Acción oblicua y acción pauliana"))
    search = result["searches"][0]
    assert len(search["query_attempts"]) == 2
    assert search["status"] == "CANDIDATES_FOUND"
    assert result["candidates"][0]["official_document_verified"] is False


def test_tc_exact_identifier_not_broadened(monkeypatch):
    tc = AsyncMock(return_value=response("NO_RESULTS_CONFIRMED"))
    monkeypatch.setattr(app, "_search_tc_candidates", tc)
    asyncio.run(search_external_jurisprudence("TC/0019/24"))
    assert tc.await_count == 1


def test_tc_failed_alternative_not_confirmed_absence(monkeypatch):
    tc = AsyncMock(side_effect=[response("NO_RESULTS_CONFIRMED"), response("ACCESS_FAILED"), response("NO_RESULTS_CONFIRMED")])
    monkeypatch.setattr(app, "_search_tc_candidates", tc)
    monkeypatch.setattr(juris_164, "search_scj_candidates", AsyncMock(return_value=response("NO_RESULTS_CONFIRMED")))
    result = asyncio.run(search_external_jurisprudence("Acción oblicua y acción pauliana"))
    assert result["searches"][0]["status"] == "ACCESS_FAILED"
