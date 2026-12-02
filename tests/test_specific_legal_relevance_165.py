from mcp_server import _rank_ratio_candidates


def passage(number, text):
    return {
        "status": "VERIFIED_PASSAGE",
        "attribution": "POSSIBLE_JUDICIAL_REASONING_REVIEW",
        "reasoning_origin": "POSSIBLE_DECIDING_COURT_REASONING",
        "origin_classification_indicators": [
            "court_self_reference"
        ],
        "foundation_number": number,
        "tribunal": "Tribunal Constitucional",
        "page": 18,
        "passage": text,
        "attribution_verified": False,
        "review_required": True,
    }


def test_specific_competence_over_generic_overlap():
    evidence = {
        "dispositive": {
            "status": "VERIFIED_PASSAGE",
            "text": "DECIDE: Rechazar el recurso constitucional."
        },
        "foundations": [
            passage(
                "9.3",
                "El Tribunal Constitucional considera que "
                "el recurso fue interpuesto dentro del plazo "
                "legal y en consecuencia procede examinarlo."
            ),
            passage(
                "8",
                "Competencia. Este tribunal es competente "
                "para conocer del recurso de revision "
                "constitucional conforme a la Constitucion "
                "y en consecuencia procede su conocimiento."
            ),
        ],
    }

    candidates = _rank_ratio_candidates(
        evidence,
        "competencia del Tribunal Constitucional"
    )

    assert candidates
    assert candidates[0]["foundation_number"] == "8"
    assert all(
        item["foundation_number"] != "9.3"
        for item in candidates
    )
    assert candidates[0]["attribution_verified"] is False
    assert candidates[0]["review_required"] is True
