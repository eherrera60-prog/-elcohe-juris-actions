
import pytest
from fastapi import HTTPException
import normative_registry_165 as registry


@pytest.mark.parametrize("query,expected", [
    ("Ley 834-78", "Ley 834"),
    ("Ley 834-1978", "Ley 834"),
    ("Ley 834 de 1978", "Ley 834"),
    ("Ley 845-78", "Ley 845"),
    ("Ley 845-1978", "Ley 845"),
    ("Ley 845 de 1978", "Ley 845"),
    ("Ley núm. 834-78", "Ley núm. 834"),
    ("Ley 2-23", "Ley 2-23"),
    ("Ley 834-25", "Ley 834-25"),
    ("Ley 834-19780", "Ley 834-19780"),
    ("Articulo 834-78", "Articulo 834-78"),
])
def test_historical_aliases(query, expected):
    assert registry.normalize_historical_normative_query(
        query
    ) == expected


def test_explicit_historical_reference():
    result = registry.parse_normative_reference(
        "Articulo 1 de la Ley 834-78"
    )
    assert result["instrument_number"] == "834"
    assert result["article"] == "1"


def test_historical_page_fallback(monkeypatch):
    actor = {"role": "admin", "sub": "test"}

    monkeypatch.setattr(
        registry, "search_normative_articles",
        lambda *args: []
    )

    def pages(query, received_actor, limit):
        assert received_actor == actor
        assert 1 <= limit <= 10
        return [{
            "instrument_type": "ley",
            "instrument_number": "834",
            "version_id": 19,
            "document_sha256": "a" * 64,
            "page": 1,
            "text": "Les Excepciones de Procedimiento",
            "relevance": 0.5
        }]

    monkeypatch.setattr(
        registry, "search_normative_pages", pages
    )

    result = registry.search_thematic_normative_evidence(
        "Ley 834 de 1978 excepciones de procedimiento",
        actor
    )

    assert result["status"] == (
        "DOCUMENTARY_PAGE_CANDIDATES_RECOVERED"
    )
    assert result["items"] == []

    page = result["page_candidates"][0]

    assert page["instrument_number"] == "834"
    assert page["page"] == 1
    assert page["article_verified"] is False
    assert page["official_source_verified"] is False
    assert page["vigency_verified"] is False
    assert page["legal_applicability_verified"] is False
    assert page["review_required"] is True
    assert "article" not in page


def test_empty_fallback(monkeypatch):
    monkeypatch.setattr(
        registry, "search_normative_articles",
        lambda *args: []
    )
    monkeypatch.setattr(
        registry, "search_normative_pages",
        lambda *args: []
    )

    result = registry.search_thematic_normative_evidence(
        "Consulta sin coincidencias",
        {"role": "admin", "sub": "test"}
    )

    assert result["status"] == "NO_THEMATIC_CANDIDATES"
    assert not result["items"]


def test_fallback_unauthorized():
    with pytest.raises(HTTPException) as exc:
        registry.recover_normative_page_candidates(
            "Ley 834", {"role": "guest"}, 6
        )
    assert exc.value.status_code == 403


def test_storage_failure_not_hidden(monkeypatch):
    monkeypatch.setattr(
        registry, "search_normative_articles",
        lambda *args: []
    )

    def unavailable(*args):
        raise HTTPException(503, "Storage unavailable")

    monkeypatch.setattr(
        registry, "search_normative_pages", unavailable
    )

    with pytest.raises(HTTPException) as exc:
        registry.search_thematic_normative_evidence(
            "Ley 834 excepciones",
            {"role": "admin", "sub": "test"}
        )
    assert exc.value.status_code == 503
