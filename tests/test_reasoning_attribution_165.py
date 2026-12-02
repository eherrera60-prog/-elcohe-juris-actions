
from foundation_origin_165 import classify_contextual_origin


def classify(text, attribution="POSSIBLE_JUDICIAL_REASONING_REVIEW"):
    return classify_contextual_origin({
        "text": text,
        "attribution": attribution,
        "attribution_indicators": [],
    })


def test_explicit_judicial_voice():
    result = classify(
        "Esta Sala considera que la guarda requiere examen."
    )
    assert result["reasoning_origin"] == (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )
    assert result["origin_verified"] is False
    assert result["origin_review_required"] is True


def test_party_argument():
    result = classify(
        "El recurrente sostiene que no existe responsabilidad."
    )
    assert result["reasoning_origin"] == "PARTY_ARGUMENT"


def test_lower_court_argument():
    result = classify(
        "La corte de apelación consideró acreditado el daño."
    )
    assert result["reasoning_origin"] == "LOWER_COURT_QUOTATION"


def test_factual_background():
    result = classify("Antecedentes del conflicto.")
    assert result["reasoning_origin"] == "FACTUAL_BACKGROUND"


def test_dispositive():
    result = classify("FALLA: Rechaza el recurso.")
    assert result["reasoning_origin"] == "OPERATIVE_PART"


def test_uncertain_authorship():
    result = classify(
        "Esta Sala considera aplicable la disposición.",
        "UNDETERMINED_REQUIRES_CONTEXT",
    )
    assert result["reasoning_origin"] == "UNDETERMINED"


def test_mixed_sources():
    result = classify(
        "Esta Sala considera que, según sostiene "
        "el recurrente, existe un daño."
    )
    assert result["reasoning_origin"] != (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )
    assert "mixed_source_review_required" in (
        result["origin_classification_indicators"]
    )


def test_negative_attribution_preserved():
    result = classify(
        "Esta Sala considera acreditado el daño.",
        "LOWER_COURT_QUOTATION_REVIEW",
    )
    assert result["reasoning_origin"] == "LOWER_COURT_QUOTATION"
    assert result["origin_verified"] is False
