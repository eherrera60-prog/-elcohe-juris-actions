
from reasoning_scope_165 import (
    analytical_text,
    reasoning_scope,
    historical_origin,
)
from foundation_origin_165 import classify_contextual_origin


def test_normalization_preserves_original():
    original = "Especial transcendencia constitucional"
    assert "trascendencia" in analytical_text(original)
    assert original == "Especial transcendencia constitucional"


def test_admissibility_real_variant():
    assert reasoning_scope(
        "9.9 Por otra parte, la admisibilidad del recurso "
        "esta condicionada a especial transcendencia constitucional."
    ) == "ADMISSIBILITY_REVIEW"


def test_jurisdiction():
    assert reasoning_scope(
        "8. Competencia. Este tribunal es competente."
    ) == "JURISDICTION_REVIEW"


def test_substantive_reasoning():
    assert reasoning_scope(
        "Esta Sala considera acreditada la relacion causal."
    ) == "SUBSTANTIVE_OR_UNDETERMINED"


def test_historical_party_submission():
    assert historical_origin(
        "Considerando, que en su unico medio los recurrentes sostienen"
    ) is None

    assert historical_origin(
        "Considerando, que la parte recurrente plantea "
        "como soporte de su recurso el siguiente medio."
    ) == "PARTY_ARGUMENT"


def test_historical_lower_court():
    assert historical_origin(
        "Considerando, que con respecto a la parte a, "
        "la Corte a-qua estimo lo siguiente."
    ) == "LOWER_COURT_QUOTATION"


def test_historical_quote_closure():
    result = classify_contextual_origin({
        "text": (
            "Es responsable por el dano que causen las cosas "
            "inanimadas bajo su guarda; finalizan los razonamientos "
            "de Corte con relacion a esta parte del medio."
        ),
        "attribution": "DECIDING_COURT_SECTION_REVIEW",
        "attribution_indicators": [],
    })
    assert result["reasoning_origin"] == "LOWER_COURT_QUOTATION"
    assert result["origin_verified"] is False
    assert result["origin_review_required"] is True
