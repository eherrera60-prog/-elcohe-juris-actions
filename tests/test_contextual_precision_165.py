from foundation_origin_165 import classify_contextual_origin
from reasoning_scope_165 import reasoning_scope, historical_origin


def classify(text):
    return classify_contextual_origin({
        "text": text,
        "attribution": "POSSIBLE_JUDICIAL_REASONING_REVIEW",
        "attribution_indicators": ["court_self_reference"],
    })


def test_historical_judicial_voice():
    result = classify(
        "Considerando, que, según lo verificado en el análisis "
        "de la sentencia recurrida, esta Suprema Corte de Justicia, "
        "como Corte de Casación, entiende que la Corte a-qua "
        "ejerció apropiadamente su poder de apreciación."
    )
    assert result["reasoning_origin"] == (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )
    assert result["origin_verified"] is False
    assert result["origin_review_required"] is True


def test_official_precedent_reference():
    result = classify(
        "En aplicación de la sentencia TC/0123/18."
    )
    assert "official_precedent_number_reference" in (
        result["origin_classification_indicators"]
    )
    assert result["origin_verified"] is False


def test_historical_party_narrative():
    assert historical_origin(
        "Considerando, que en su único medio de casación "
        "los recurrentes sostienen lo siguiente."
    ) == "PARTY_ARGUMENT"


def test_admissibility_deadline():
    assert reasoning_scope(
        "El plazo para interponer el recurso es de treinta días."
    ) == "ADMISSIBILITY_REVIEW"


def test_admissibility_statutory_requirements():
    assert reasoning_scope(
        "Los requisitos del artículo 53.3 deben satisfacerse."
    ) == "ADMISSIBILITY_REVIEW"
