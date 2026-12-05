
from normative_engine_165 import identify_instrument


def test_gaceta_97_25():
    pages = [
        {"page": 1, "text":
         "INDICE\nLey núm. 97-25 orgánica"},
        {"page": 3, "text":
         "Ley núm. 97-25 orgánica\n\n"
         "EL CONGRESO NACIONAL\n"
         "En Nombre de la República\n\n"
         "Ley núm. 97-25\n\n"
         "Considerando primero:"}
    ]
    r = identify_instrument(pages, "ley", "97-25")
    assert r["status"] == "INSTRUMENT_CANDIDATE"
    assert r["count"] == 1
    assert r["candidates"][0]["page"] == 3


def test_97_25_ambiguous_without_legislative_context():
    pages = [
        {"page": 1, "text": "Ley núm. 97-25"},
        {"page": 3, "text": "Ley núm. 97-25"}
    ]
    r = identify_instrument(pages, "ley", "97-25")
    assert r["status"] == "INSTRUMENT_AMBIGUOUS"


def test_other_law_preserves_ambiguity():
    pages = [
        {"page": 1, "text": "Ley núm. 2-23"},
        {"page": 3, "text": "Ley núm. 2-23"}
    ]
    r = identify_instrument(pages, "ley", "2-23")
    assert r["status"] == "INSTRUMENT_AMBIGUOUS"
