
import asyncio
from unittest.mock import AsyncMock, patch

from juris_164 import search_scj_candidates


def test_progressive_recovers_candidates():
    responses = [
        {
            "status": "NO_RESULTS_CONFIRMED",
            "results": [],
            "official_results_reported": 0,
        },
        {
            "status": "CANDIDATES_FOUND",
            "results": [
                {
                    "decision_number": "NÚM. 16",
                    "source_url": "https://example.test/a.pdf",
                },
                {
                    "decision_number": "NÚM. 16",
                    "source_url": "https://example.test/a.pdf",
                },
            ],
            "official_results_reported": 170,
        },
    ]

    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(side_effect=responses),
    ) as search:
        result = asyncio.run(search_scj_candidates(
            "Responsabilidad civil por el hecho de las cosas inanimadas",
            limit=5,
        ))

    assert search.await_count == 2
    assert result["effective_query"] == "cosas inanimadas"
    assert len(result["results"]) == 1
    assert result["legal_relevance_verified"] is False
    assert result["ratio_decidendi_verified"] is False


def test_exact_identifier_uses_single_search():
    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(return_value={
            "status": "NO_RESULTS_CONFIRMED",
            "results": [],
        }),
    ) as search:
        asyncio.run(search_scj_candidates("SCJ-PS-23-2229"))

    assert search.await_count == 1


def test_existing_candidates_stop_expansion():
    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(return_value={
            "status": "CANDIDATES_FOUND",
            "results": [{"decision_number": "NÚM. 16"}],
        }),
    ) as search:
        asyncio.run(search_scj_candidates("cosas inanimadas"))

    assert search.await_count == 1


def test_search_budget():
    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(return_value={
            "status": "NO_RESULTS_CONFIRMED",
            "results": [],
        }),
    ) as search:
        asyncio.run(search_scj_candidates(
            "Responsabilidad civil por cosas inanimadas"
        ))

    assert search.await_count == 3


def test_access_failure_does_not_expand():
    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(return_value={
            "status": "ACCESS_FAILED",
            "results": [],
        }),
    ) as search, patch(
        "juris_164._search_scj_official_archive",
        new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": []}),
    ) as archive:
        result = asyncio.run(search_scj_candidates(
            "Responsabilidad civil por cosas inanimadas"
        ))

    assert search.await_count == 1
    assert archive.await_count == 1
    assert result["status"] == "ACCESS_FAILED"


def test_year_range_preserves_request_budget():
    with patch(
        "juris_164._search_scj_single_query",
        new=AsyncMock(return_value={
            "status": "NO_RESULTS_CONFIRMED",
            "results": [],
        }),
    ) as search:
        asyncio.run(search_scj_candidates(
            "cosas inanimadas",
            year_from=2020,
            year_to=2025,
        ))

    assert search.await_count == 1
