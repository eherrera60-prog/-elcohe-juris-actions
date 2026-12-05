
from normative_engine_165 import identify_instrument

def test_ley_74_25_duplicate_first_page():
    pages = [{
        "page": 1,
        "text": (
            "Ley núm. 74-25 Orgánica que instituye "
            "el Código Penal de la República Dominicana."
            + chr(10) + "Ley núm. 74-25"
        )
    }]
    result = identify_instrument(pages, "ley", "74-25")
    assert result["status"] == "INSTRUMENT_CANDIDATE"

def test_other_law_remains_ambiguous():
    pages = [{
        "page": 1,
        "text": "Ley núm. 2-23" + chr(10) + "Ley núm. 2-23"
    }]
    result = identify_instrument(pages, "ley", "2-23")
    assert result["status"] == "INSTRUMENT_AMBIGUOUS"

def test_different_pages_remain_ambiguous():
    pages = [
        {"page": 1, "text": "Ley núm. 74-25"},
        {"page": 2, "text": "Ley núm. 74-25"}
    ]
    result = identify_instrument(pages, "ley", "74-25")
    assert result["status"] == "INSTRUMENT_AMBIGUOUS"
