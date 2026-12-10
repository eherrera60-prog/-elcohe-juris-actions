
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
import normative_registry_165 as r

ACTOR = {"sub":"test-user","role":"user"}


def test_single_reference_dispatch(monkeypatch):
    retrieve = Mock(return_value={
        "status":"ARTICLE_CANDIDATE",
        "items":[]
    })

    monkeypatch.setattr(
        r,"retrieve_normative_evidence",retrieve
    )

    r.retrieve_normative_context(
        "Artículo 14 de la Ley 2-23",ACTOR
    )

    retrieve.assert_called_once()


def test_multiple_reference_dispatch(monkeypatch):
    retrieve = Mock(return_value={"items":[]})

    monkeypatch.setattr(
        r,"retrieve_multiple_normative_evidence",retrieve
    )

    r.retrieve_normative_context(
        "Artículos 14 y 27 de la Ley 2-23",ACTOR
    )

    retrieve.assert_called_once()


def test_thematic_dispatch(monkeypatch):
    search = Mock(return_value={"items":[]})

    monkeypatch.setattr(
        r,"search_thematic_normative_evidence",search
    )

    r.retrieve_normative_context(
        "Plazos del recurso de casación",ACTOR
    )

    search.assert_called_once()


def test_thematic_empty(monkeypatch):
    monkeypatch.setattr(
        r, "search_normative_pages",
        Mock(return_value=[])
    )
    monkeypatch.setattr(
        r,"search_normative_articles",
        Mock(return_value=[])
    )

    result = r.search_thematic_normative_evidence(
        "Casación",ACTOR
    )

    assert result["items"] == []
    assert not result["vigency_verified"]
    assert not result["corpus_search_complete"]


def test_thematic_preserves_evidence(monkeypatch):
    monkeypatch.setattr(
        r,"search_normative_articles",
        Mock(return_value=[{
            "instrument_type":"ley",
            "instrument_number":"2-23",
            "document_sha256":"a"*64,
            "page":10,
            "text":"Artículo 14. Plazo de casación.",
            "relevance":0.8
        }])
    )

    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(return_value={
            "status":"ARTICLE_TEXT_REVIEWED",
            "items":[{
                "article":"14",
                "document_sha256":"a"*64,
                "review_id":2,
                "text":"Texto sintético",
                "vigency_verified":False
            }]
        })
    )

    result = r.search_thematic_normative_evidence(
        "Plazo de casación",ACTOR
    )

    assert len(result["items"]) == 1
    item = result["items"][0]
    assert item["review_id"] == 2
    assert item["retrieval_basis"] == "THEMATIC_CANDIDATE"
    assert not item["legal_applicability_verified"]


def test_changed_version_excluded(monkeypatch):
    monkeypatch.setattr(
        r, "search_normative_pages",
        Mock(return_value=[])
    )
    monkeypatch.setattr(
        r,"search_normative_articles",
        Mock(return_value=[{
            "instrument_type":"ley",
            "instrument_number":"2-23",
            "document_sha256":"a"*64,
            "page":10,
            "text":"Artículo 14. Plazo.",
            "relevance":0.8
        }])
    )

    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(return_value={
            "status":"ARTICLE_CANDIDATE",
            "items":[{"document_sha256":"b"*64}]
        })
    )

    result = r.search_thematic_normative_evidence(
        "Plazo",ACTOR
    )

    assert result["items"] == []
    assert len(result["unresolved_references"]) == 1


def test_unauthorized_search():
    with pytest.raises(HTTPException) as exc:
        r.search_normative_pages("Casación",{})

    assert exc.value.status_code == 403


def test_invalid_limit():
    with pytest.raises(HTTPException) as exc:
        r.search_thematic_normative_evidence(
            "Casación",ACTOR,100
        )

    assert exc.value.status_code == 422
