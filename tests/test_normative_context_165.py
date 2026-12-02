import pytest

from fastapi import HTTPException
import normative_registry_165 as registry
import legal_engine_165 as legal


def test_explicit_reference():
    result = registry.parse_normative_reference(
        "Explique el artículo 14 de la Ley núm. 2-23"
    )
    assert result["instrument_number"] == "2-23"
    assert result["article"] == "14"


def test_reference_reverse_order():
    result = registry.parse_normative_reference(
        "Ley 2-23, artículo 95"
    )
    assert result["article"] == "95"


def test_ambiguous_laws():
    assert registry.parse_normative_reference(
        "Artículo 14 de la Ley 2-23 y Ley 3-23"
    ) is None


def test_ambiguous_articles():
    assert registry.parse_normative_reference(
        "Ley 2-23 artículo 14 y artículo 95"
    ) is None


def test_general_query_without_database(monkeypatch):
    def forbidden():
        raise AssertionError("Conexion innecesaria")

    monkeypatch.setattr(registry, "connect_db", forbidden)

    result = registry.retrieve_normative_evidence(
        "Responsabilidad civil",
        {"role": "user", "sub": "test"}
    )

    assert result["status"] == "NO_EXPLICIT_NORMATIVE_REFERENCE"
    assert not result["vigency_verified"]


def test_unauthorized():
    with pytest.raises(HTTPException) as error:
        registry.retrieve_normative_evidence(
            "Artículo 14 de la Ley 2-23", {}
        )

    assert error.value.status_code == 403


@pytest.mark.parametrize("mode", [
    "PROFESIONAL", "DOCENTE", "INVESTIGACION", "REVISION"
])
def test_context_integration(monkeypatch, mode):
    actor = {"role": "user", "sub": "test"}

    monkeypatch.setattr(
        legal.knowledge, "search_knowledge",
        lambda *args: []
    )

    monkeypatch.setattr(
        legal.normative, "retrieve_normative_evidence",
        lambda query, actor: {
            "status": "ARTICLE_CANDIDATE",
            "items": [],
            "vigency_verified": False,
            "review_required": True,
        }
    )

    result = legal.prepare_context(
        "Artículo 14 de la Ley 2-23",
        mode, actor
    )

    assert result["mode"] == mode
    assert result["normative_evidence"]["status"] == "ARTICLE_CANDIDATE"
    assert not result["normative_evidence"]["vigency_verified"]
    assert not result["generation_executed"]
    assert not result["ratio_decidendi_verified"]
