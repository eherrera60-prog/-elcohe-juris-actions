import pytest
import normative_registry_165 as registry


@pytest.mark.parametrize("query", [
    "Articulo 172 del Codigo Penal historico",
    "Artículo 172 del Código Penal dominicano histórico",
    "Articulo 172 del Codigo Penal de 1884",
    "Articulo 172 del Codigo Penal edicion 2007",
])
def test_explicit_historical_selection(query):
    assert registry.explicit_historical_penal_selection(query)


@pytest.mark.parametrize("query", [
    "Articulo 172 del Codigo Penal",
    "Articulo 172 de la Ley 74-25",
    "Comparar Codigo Penal historico y Ley 74-25",
    "Comparar articulos del Codigo Penal historico",
    "Articulo 172 del Codigo Procesal Penal",
])
def test_no_automatic_historical_selection(query):
    assert not registry.explicit_historical_penal_selection(query)


def test_historical_recovery_does_not_request_later_law(monkeypatch):
    calls = []

    def retrieve(query, actor):
        calls.append(query)
        return {
            "status": "ARTICLE_NOT_LOCATED",
            "items": []
        }

    monkeypatch.setattr(
        registry, "retrieve_normative_evidence", retrieve
    )

    result = registry._retrieve_normative_context_base(
        "Articulo 172 del Codigo Penal historico",
        {"role": "admin", "sub": "local-test"}
    )

    assert len(calls) == 1
    assert "74-25" not in calls[0]
    assert result["temporal_selection"][0][
        "explicit_historical_selection"
    ] is True
    assert result["temporal_selection"][0][
        "vigency_verified"
    ] is False


def test_ambiguous_query_preserves_alternatives(monkeypatch):
    calls = []

    def retrieve(query, actor):
        calls.append(query)
        return {
            "status": "ARTICLE_NOT_LOCATED",
            "items": []
        }

    monkeypatch.setattr(
        registry, "retrieve_normative_evidence", retrieve
    )

    registry._retrieve_normative_context_base(
        "Articulo 172 del Codigo Penal",
        {"role": "admin", "sub": "local-test"}
    )

    assert len(calls) == 2
    assert any("74-25" in query for query in calls)
