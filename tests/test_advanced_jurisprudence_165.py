
import asyncio
from unittest.mock import Mock,AsyncMock
from fastapi import HTTPException

import legal_engine_165 as e
import registry
import app
import juris_164

ACTOR = {"role":"user","sub":"synthetic-user"}

def test_thematic_fallback(monkeypatch):
    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(return_value=[])
    )
    thematic = Mock(return_value=[])
    monkeypatch.setattr(
        registry,"find_thematic_verified_decisions",
        thematic
    )
    result = e.retrieve_registered_jurisprudence(
        "Responsabilidad civil",ACTOR
    )
    thematic.assert_called_once_with(
        "Responsabilidad civil",limit=6
    )
    assert result["retrieval_mode"] == (
        "THEMATIC_REGISTRY_CANDIDATES"
    )

def test_external_preserves_issue(monkeypatch):
    query = "Responsabilidad por cosas inanimadas"

    monkeypatch.setattr(
        app,"_search_tc_candidates",
        AsyncMock(return_value={
            "status":"CANDIDATES_FOUND",
            "search_executed":True,
            "results":[{
                "decision_number":"TC/9999/26",
                "official_document_verified":True
            }]
        })
    )

    monkeypatch.setattr(
        juris_164,"search_scj_candidates",
        AsyncMock(return_value={
            "status":"NO_RESULTS_CONFIRMED",
            "search_executed":True,
            "results":[]
        })
    )

    result = asyncio.run(
        e.search_external_jurisprudence(query)
    )

    assert result["external_search_executed"]
    assert result["candidates"][0]["original_legal_issue"] == query
    assert not result["candidates"][0]["official_document_verified"]
    assert not result["candidates"][0]["ratio_decidendi_verified"]

def test_recovery_failure(monkeypatch):
    monkeypatch.setattr(
        registry,"get_verified_document",
        Mock(side_effect=HTTPException(422,"Invalid"))
    )

    result = e.enrich_registered_foundations(
        {"id":1,"official_document_verified":True},
        "Tutela judicial efectiva"
    )

    assert not result["current_document_reverified"]
    assert not result["official_document_verified"]
    assert not result["foundations_extracted"]

def test_integrated_context(monkeypatch):
    monkeypatch.setattr(
        e,"prepare_context",
        Mock(return_value={
            "jurisprudential_evidence":{
                "items":[],
                "registry_search_executed":True
            }
        })
    )

    monkeypatch.setattr(
        e,"search_external_jurisprudence",
        AsyncMock(return_value={
            "external_search_executed":True,
            "candidates":[]
        })
    )

    result = asyncio.run(
        e.prepare_context_integrated(
            "Tutela judicial efectiva",
            "PROFESIONAL",ACTOR,2
        )
    )

    assert result["jurisprudence_search_executed"]
    assert not result["ratio_decidendi_verified"]
    assert not result["generation_executed"]


def test_integrated_foundation_origin_guard():
    positive = {
        "status":"VERIFIED_PASSAGE",
        "reasoning_origin":"POSSIBLE_DECIDING_COURT_REASONING",
        "passage_truncated":False
    }

    payload = {
        "official_document_verified":True,
        "foundations":[
            dict(positive),
            dict(positive,reasoning_origin="UNDETERMINED"),
            dict(positive,reasoning_origin="PARTY_ARGUMENT"),
            dict(positive,reasoning_origin="CITED_PRECEDENT"),
            dict(positive,passage_truncated=True),
            dict(
                positive,
                origin_classification_indicators=[
                    "mixed_source_review_required"
                ]
            )
        ]
    }

    result = e.classify_integrated_foundations(payload)

    assert result["documentary_passages_count"] == 6
    assert result["own_reasoning_candidate_count"] == 1
    assert len(result["other_or_indeterminate_passages"]) == 5
    assert not result["judicial_authorship_verified"]
    assert not result["legal_relevance_verified"]
    assert not result["ratio_decidendi_verified"]

    payload["official_document_verified"] = False

    result = e.classify_integrated_foundations(payload)

    assert result["own_reasoning_candidate_count"] == 0
