
from legal_engine_165 import (
    explicit_decision_identity,
    exact_decision_match,
    external_search_required
)
from foundation_origin_165 import classify_contextual_origin


def test_exact_tc_identity():
    assert explicit_decision_identity("TC/0019/24") == (
        "TC", "TC/0019/24"
    )


def test_exact_scj_identity():
    assert explicit_decision_identity("SCJ-PS-25-1389") == (
        "SCJ", "SCJ-PS-25-1389"
    )


def test_thematic_query_not_exact():
    assert explicit_decision_identity(
        "Tutela judicial efectiva"
    ) is None


def test_exact_document_recovered():
    item = {
        "court":"TC",
        "decision_number":"TC/0019/24",
        "current_document_reverified":True,
        "foundations_extracted":True
    }

    assert not external_search_required(
        "TC/0019/24",[item],[]
    )


def test_different_document_requires_search():
    item = {
        "court":"TC",
        "decision_number":"TC/0020/24",
        "current_document_reverified":True,
        "foundations_extracted":True
    }

    assert external_search_required(
        "TC/0019/24",[item],[]
    )


def test_unverified_document_requires_search():
    item = {
        "court":"TC",
        "decision_number":"TC/0019/24",
        "current_document_reverified":False,
        "foundations_extracted":True
    }

    assert external_search_required(
        "TC/0019/24",[item],[]
    )


def test_tc_explicit_judicial_voice():
    result = classify_contextual_origin({
        "text":"El Tribunal Constitucional considera "
               "que procede examinar la cuestion.",
        "attribution":"POSSIBLE_JUDICIAL_REASONING_REVIEW"
    })

    assert result["reasoning_origin"] == (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )
    assert result["origin_verified"] is False


def test_scj_explicit_judicial_voice():
    result = classify_contextual_origin({
        "text":"Esta Sala concluye que procede "
               "examinar el recurso.",
        "attribution":"POSSIBLE_JUDICIAL_REASONING_REVIEW"
    })

    assert result["reasoning_origin"] == (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )


def test_lower_court_attribution_preserved():
    result = classify_contextual_origin({
        "text":"El Tribunal Constitucional considera "
               "que procede examinar la cuestion.",
        "attribution":"LOWER_COURT_QUOTATION"
    })

    assert result["reasoning_origin"] == (
        "LOWER_COURT_QUOTATION"
    )


def test_precedent_reference_requires_review():
    result = classify_contextual_origin({
        "text":"El Tribunal Constitucional considera "
               "aplicable la sentencia TC/0019/24.",
        "attribution":"POSSIBLE_JUDICIAL_REASONING_REVIEW"
    })

    assert result["reasoning_origin"] != (
        "POSSIBLE_DECIDING_COURT_REASONING"
    )
    assert result["origin_verified"] is False
