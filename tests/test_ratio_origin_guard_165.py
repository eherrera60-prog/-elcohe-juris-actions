
from mcp_server import _rank_ratio_candidates


def evidence(origin, truncated=False):
    return {
        "dispositive": {
            "status": "VERIFIED_PASSAGE",
            "text": "Rechaza la demanda por responsabilidad civil."
        },
        "foundations": [{
            "status": "VERIFIED_PASSAGE",
            "reasoning_origin": origin,
            "attribution": "POSSIBLE_JUDICIAL_REASONING_REVIEW",
            "origin_classification_indicators": [],
            "passage_truncated": truncated,
            "passage": (
                "Esta Sala considera que la responsabilidad civil "
                "requiere acreditar el dano y la relacion causal. "
                "En consecuencia procede rechazar la demanda."
            )
        }]
    }


def test_indeterminate_origin_excluded():
    assert not _rank_ratio_candidates(
        evidence("UNDETERMINED"),
        "responsabilidad civil"
    )


def test_truncated_passage_excluded():
    assert not _rank_ratio_candidates(
        evidence("POSSIBLE_DECIDING_COURT_REASONING", True),
        "responsabilidad civil"
    )


def test_positive_origin_remains_candidate():
    assert _rank_ratio_candidates(
        evidence("POSSIBLE_DECIDING_COURT_REASONING"),
        "responsabilidad civil"
    )
