import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from mcp_server import _extract_passages_with_availability


def test_document_unavailability_is_reported_without_evidence():
    request = SimpleNamespace(
        url="https://transparencia.poderjudicial.gob.do/test.pdf"
    )
    extractor = AsyncMock(
        side_effect=HTTPException(
            502,
            "No fue posible obtener el documento oficial: HTTP 403."
        )
    )

    result = asyncio.run(
        _extract_passages_with_availability(extractor, request)
    )

    assert result["status"] == "ACCESS_FAILED"
    assert result["document_recovered"] is False
    assert result["official_source_verified"] is False
    assert result["identity_verified"] is False
    assert result["ratio_decidendi_verified"] is False
    assert result["foundations"] == []
    assert result["dispositive"] is None
    assert result["review_required"] is True
    assert "403" in result["message"]


@pytest.mark.parametrize("status", [400, 401, 403, 413, 422])
def test_other_http_errors_are_not_suppressed(status):
    request = SimpleNamespace(url="https://example.invalid")
    extractor = AsyncMock(
        side_effect=HTTPException(status, "Control de seguridad")
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            _extract_passages_with_availability(extractor, request)
        )

    assert exc.value.status_code == status


def test_successful_extraction_remains_unchanged():
    request = SimpleNamespace(url="https://example.invalid")
    expected = {
        "identity_status": "VERIFIED_IDENTITY",
        "ratio_decidendi_verified": False,
    }

    extractor = AsyncMock(return_value=expected)

    result = asyncio.run(
        _extract_passages_with_availability(extractor, request)
    )

    assert result == expected


from unittest.mock import patch
from test_mcp_server import client, _call_mcp


@pytest.mark.parametrize(
    "tool",
    ["extract_decision_passages", "propose_ratio_decidendi"],
)
def test_mcp_protocol_document_unavailability(client, tool):
    arguments = {
        "url": (
            "https://transparencia.poderjudicial.gob.do/"
            "documentos/pdf/BoletinJudicialIndividual/131020036.pdf"
        ),
        "expected_court": "SCJ",
        "expected_number": "36",
        "legal_issue": "falta de base legal",
        "limit": 12,
    }

    with (
        patch(
            "mcp_server.auth_access.require_active_user",
            new=AsyncMock(
                return_value={"sub": "availability-test", "role": "user"}
            ),
        ),
        patch(
            "app.fetch_document",
            new=AsyncMock(
                side_effect=HTTPException(
                    502,
                    "No fue posible obtener el documento oficial: HTTP 403.",
                )
            ),
        ) as fetch,
    ):
        result = _call_mcp(client, tool, arguments, 901)

    fetch.assert_awaited_once()

    assert result["status"] == "ACCESS_FAILED"
    assert result["http_status"] == 502
    assert result["document_recovered"] is False
    assert result["official_source_verified"] is False
    assert result["identity_verified"] is False
    assert result["identity_status"] == "NOT_VERIFIED"
    assert result["passage_status"] == "NOT_VERIFIED"
    assert result["foundations"] == []
    assert result["dispositive"] is None
    assert result["proposed_ratio_decidendi"] is None
    assert result["ratio_decidendi_verified"] is False
    assert result["review_required"] is True
    assert "403" in result["message"]

    if tool == "propose_ratio_decidendi":
        assert result["supporting_passages"] == []
        assert result["ratio_candidate_located"] is False
        assert result["search_executed"] is False
        assert result["ratio_review_status"] == "PENDING_HUMAN_REVIEW"
