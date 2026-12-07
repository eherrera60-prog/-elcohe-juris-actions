
import pytest
from normative_engine_165 import identify_instrument


@pytest.mark.parametrize("number", [
    "137-11", "107-13", "108-05", "189-11",
    "834", "845", "5038", "2-23"
])
def test_unique_legislative_formula(number):
    pages = [
        {"page": 1, "text": f"Ley No. {number}"},
        {"page": 2, "text": (
            "EL CONGRESO NACIONAL\\n"
            "EN NOMBRE DE LA REPÚBLICA:\\n"
            f"Ley No. {number}\\n"
            "Artículo 1. Disposición normativa."
        )}
    ]
    pages[1]["text"] = pages[1]["text"].replace(
        "\\n", "\n"
    )
    result = identify_instrument(pages, "ley", number)
    assert result["status"] == "INSTRUMENT_CANDIDATE"
    assert result["candidates"][0]["page"] == 2
    assert not result["instrument_identity_verified"]


def test_unresolved_duplicate_remains_blocked():
    pages = [
        {"page": 1, "text": "Ley No. 137-11"},
        {"page": 2, "text": "Ley No. 137-11"}
    ]
    assert identify_instrument(
        pages, "ley", "137-11"
    )["status"] == "INSTRUMENT_AMBIGUOUS"


def test_multiple_legislative_formulas_remain_blocked():
    text = (
        "EL CONGRESO NACIONAL\n"
        "EN NOMBRE DE LA REPÚBLICA:\n"
        "Ley No. 137-11"
    )
    pages = [
        {"page": 1, "text": text},
        {"page": 2, "text": text}
    ]
    assert identify_instrument(
        pages, "ley", "137-11"
    )["status"] == "INSTRUMENT_AMBIGUOUS"
