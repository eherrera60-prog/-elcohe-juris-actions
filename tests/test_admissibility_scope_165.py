
from mcp_server import _rank_ratio_candidates


def evidence():
    return {
        "dispositive": {
            "status": "VERIFIED_PASSAGE",
            "text": "DECIDE: Declara admisible el recurso."
        },
        "foundations": [{
            "status": "VERIFIED_PASSAGE",
            "attribution": "DECIDING_COURT_SECTION_REVIEW",
            "reasoning_origin": "UNDETERMINED",
            "origin_classification_indicators": [
                "tc_own_considerations_section"
            ],
            "passage": (
                "El Tribunal Constitucional considera que existe "
                "especial trascendencia constitucional y que el "
                "recurso resulta admisible. En consecuencia, "
                "procede examinar la tutela judicial efectiva."
            )
        }]
    }


def test_admissibility_excluded_from_substantive_query():
    assert not _rank_ratio_candidates(
        evidence(), "tutela judicial efectiva"
    )


def test_admissibility_preserved_for_explicit_query():
    assert _rank_ratio_candidates(
        evidence(), "admisibilidad trascendencia constitucional"
    )
