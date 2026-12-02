from scj_query_strategy_165 import (
    build_scj_query_plan,
    fold_text,
    MAX_QUERY_VARIANTS,
)


def test_civil_liability_expansion():
    result = build_scj_query_plan(
        "Responsabilidad civil por el hecho de las cosas inanimadas"
    )
    assert "guarda de la cosa" in result["queries"]
    assert len(result["queries"]) <= MAX_QUERY_VARIANTS
    assert result["legal_relevance_verified"] is False


def test_exact_identifier_not_expanded():
    result = build_scj_query_plan("SCJ-PS-23-2229")
    assert result["strategy"] == "EXACT_IDENTIFIER"
    assert result["queries"] == ["SCJ-PS-23-2229"]


def test_accent_normalization():
    assert fold_text("NOVACIÓN") == "novacion"


def test_unknown_topic_preserved():
    result = build_scj_query_plan("Contrato de transporte")
    assert result["queries"] == ["Contrato de transporte"]


def test_no_duplicate_queries():
    result = build_scj_query_plan(
        "Guarda de la cosa y cosas inanimadas"
    )
    keys = [fold_text(q) for q in result["queries"]]
    assert len(keys) == len(set(keys))


def test_word_boundaries():
    result = build_scj_query_plan("Innovación tecnológica")
    assert result["queries"] == ["Innovación tecnológica"]


def test_query_budget():
    result = build_scj_query_plan(
        "Cosas inanimadas, novación y acción pauliana"
    )
    assert len(result["queries"]) <= MAX_QUERY_VARIANTS
