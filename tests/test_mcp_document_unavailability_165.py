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
