
import pytest
from unittest.mock import Mock
from fastapi import HTTPException
import normative_registry_165 as r

ACTOR = {"sub": "test-user", "role": "user"}

@pytest.mark.parametrize("query,expected", [
    ("Artículo 14 de la Ley 2-23", ["14"]),
    ("Artículos 14, 27 y 38 de la Ley 2-23", ["14","27","38"]),
    ("Ley 2-23, artículos 14, 27 y 38", ["14","27","38"]),
    ("Artículos 14, 14 y 27 de la Ley 2-23", ["14","27"]),
    ("Artículos 14-A y 27 de la Ley 2-23", ["14-A","27"]),
    ("Responsabilidad civil", []),
    ("Artículos 14 y 27", [])
])
def test_parser(query, expected):
    result = r.parse_multiple_normative_references(query)
    assert [x["article"] for x in result["references"]] == expected

def test_multiple_instruments():
    result = r.parse_multiple_normative_references(
        "Artículo 14 de la Ley 2-23 y artículo 5 de la Ley 834-78"
    )
    assert [
        (x["instrument_number"], x["article"])
        for x in result["references"]
    ] == [("2-23","14"),("834-78","5")]

def test_ambiguity():
    result = r.parse_multiple_normative_references(
        "Artículos 14 y 27 de las leyes Ley 2-23 y Ley 834-78"
    )
    assert result["references"] == []
    assert result["status"] == "AMBIGUOUS_INSTRUMENT_ASSOCIATION"

def test_filter():
    result = r.parse_multiple_normative_references(
        "Plazos de casación en la Ley 2-23"
    )
    assert result["instrument_filters"] == [("ley","2-23")]

def test_unspecified_instrument():
    assert r.parse_multiple_normative_references(
        "Artículos 14 y 27"
    )["status"] == "INSTRUMENT_UNSPECIFIED"

def test_limit():
    query = (
        "Artículos " +
        ", ".join(map(str,range(1,22))) +
        " de la Ley 2-23"
    )
    with pytest.raises(HTTPException) as exc:
        r.parse_multiple_normative_references(query)
    assert exc.value.status_code == 422

def test_retrieval(monkeypatch):
    retrieve = Mock(return_value={
        "status": "ARTICLE_TEXT_REVIEWED",
        "items": [{"text": "Texto sintético"}]
    })
    monkeypatch.setattr(r,"retrieve_normative_evidence",retrieve)
    result = r.retrieve_multiple_normative_evidence(
        "Artículos 14 y 27 de la Ley 2-23", ACTOR
    )
    assert len(result["items"]) == 2
    assert result["status"] == "MULTIPLE_REFERENCES_RECOVERED"
    assert retrieve.call_count == 2
    assert all(
        call.args[1] is ACTOR
        for call in retrieve.call_args_list
    )
    assert all(
        not item["legal_applicability_verified"]
        for item in result["items"]
    )
    assert not result["vigency_verified"]

def test_partial_retrieval(monkeypatch):
    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(side_effect=[
            {"status":"ARTICLE_CANDIDATE",
             "items":[{"article":"14"}]},
            {"status":"ARTICLE_NOT_LOCATED","items":[]}
        ])
    )
    result = r.retrieve_multiple_normative_evidence(
        "Artículos 14 y 27 de la Ley 2-23", ACTOR
    )
    assert result["status"] == "MULTIPLE_REFERENCES_PARTIALLY_RECOVERED"
    assert result["unresolved_references"][0]["article"] == "27"

def test_ambiguous_article(monkeypatch):
    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(return_value={
            "status":"ARTICLE_AMBIGUOUS",
            "items":[{"article":"14"},{"article":"14"}]
        })
    )
    result = r.retrieve_multiple_normative_evidence(
        "Artículo 14 de la Ley 2-23", ACTOR
    )
    assert result["items"] == []
    assert len(result["unresolved_references"]) == 1

def test_unauthorized():
    with pytest.raises(HTTPException) as exc:
        r.retrieve_multiple_normative_evidence(
            "Artículo 14 de la Ley 2-23", {}
        )
    assert exc.value.status_code == 403
