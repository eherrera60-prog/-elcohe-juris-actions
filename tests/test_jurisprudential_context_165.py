
import pytest
from unittest.mock import Mock
from fastapi import HTTPException

import legal_engine_165 as e
import registry

ACTOR = {"role": "user", "sub": "synthetic-user"}

def candidate():
    return {
        "id": 1,
        "court": "TC",
        "decision_number": "TC/9999/26",
        "sha256": "a"*64,
        "source_url": "https://example.invalid/test.pdf",
        "official_document_verified": True,
        "identity_status": "VERIFIED_IDENTITY",
        "document_bytes_persisted": True,
        "ratio_decidendi_verified": True
    }

def test_registered_document(monkeypatch):
    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(return_value=[candidate()])
    )

    result = e.retrieve_registered_jurisprudence(
        "Tutela judicial efectiva",ACTOR
    )

    assert result["status"] == (
        "REGISTERED_JURISPRUDENCE_RECOVERED"
    )
    assert result["registry_search_executed"]
    assert not result["external_search_executed"]
    assert not result["items"][0]["ratio_decidendi_verified"]

def test_original_issue_preserved(monkeypatch):
    search = Mock(return_value=[candidate()])
    monkeypatch.setattr(
        registry,"find_verified_decisions",search
    )

    query = "Responsabilidad civil por cosas inanimadas"

    result = e.retrieve_registered_jurisprudence(
        query,ACTOR
    )

    search.assert_called_once_with(query,limit=6)
    assert result["original_legal_issue"] == query
    assert result["items"][0]["original_legal_issue"] == query

@pytest.mark.parametrize("field,value",[
    ("official_document_verified",False),
    ("identity_status","UNDETERMINED"),
    ("document_bytes_persisted",False),
    ("sha256","invalid"),
    ("court","UNKNOWN"),
    ("decision_number",None),
    ("source_url",None)
])
def test_invalid_candidate_excluded(
    monkeypatch,field,value
):
    item = candidate()
    item[field] = value

    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(return_value=[item])
    )

    result = e.retrieve_registered_jurisprudence(
        "Responsabilidad civil",ACTOR
    )

    assert result["items"] == []

def test_duplicate_document(monkeypatch):
    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(return_value=[candidate(),candidate()])
    )

    result = e.retrieve_registered_jurisprudence(
        "Tutela judicial efectiva",ACTOR
    )

    assert len(result["items"]) == 1

def test_empty_registry(monkeypatch):
    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(return_value=[])
    )
    monkeypatch.setattr(
        registry,"find_thematic_verified_decisions",
        Mock(return_value=[]),
        raising=False
    )

    result = e.retrieve_registered_jurisprudence(
        "Responsabilidad civil",ACTOR
    )

    assert result["status"] == (
        "REGISTERED_JURISPRUDENCE_NOT_FOUND"
    )
    assert not result["search_exhaustive"]

def test_storage_unavailable(monkeypatch):
    monkeypatch.setattr(
        registry,"find_verified_decisions",
        Mock(side_effect=HTTPException(503,"Unavailable"))
    )

    result = e.retrieve_registered_jurisprudence(
        "Responsabilidad civil",ACTOR
    )

    assert result["status"] == (
        "JURISPRUDENCE_STORAGE_UNAVAILABLE"
    )
    assert not result["registry_search_executed"]

def test_unauthorized():
    with pytest.raises(HTTPException):
        e.retrieve_registered_jurisprudence(
            "Responsabilidad civil",{}
        )

def test_invalid_limit():
    with pytest.raises(HTTPException):
        e.retrieve_registered_jurisprudence(
            "Responsabilidad civil",ACTOR,0
        )
