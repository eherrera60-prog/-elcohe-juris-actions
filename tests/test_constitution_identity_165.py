
from normative_engine_165 import identify_named_document

def test_constitution_heading_and_body_reference():
    pages = [
        {"page": 2, "text": "CONSTITUCIÓN"},
        {"page": 35, "text": "Constitución."}
    ]
    r = identify_named_document(pages, "CONSTITUCION")
    assert r["status"] == "INSTRUMENT_CANDIDATE"
    assert r["candidates"][0]["page"] == 2

def test_constitution_body_reference_only():
    pages = [{"page": 35, "text": "Constitución."}]
    r = identify_named_document(pages, "CONSTITUCION")
    assert r["status"] == "INSTRUMENT_NOT_LOCATED"

def test_constitution_real_ambiguity_preserved():
    pages = [
        {"page": 2, "text": "CONSTITUCIÓN"},
        {"page": 5, "text": "CONSTITUCIÓN"}
    ]
    r = identify_named_document(pages, "CONSTITUCION")
    assert r["status"] == "INSTRUMENT_AMBIGUOUS"
