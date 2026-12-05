
import pytest
from normative_engine_165 import identify_named_document

@pytest.mark.parametrize("identity,title", [
    ("CODIGO_PENAL", "Código Penal"),
    ("CODIGO_PROCESAL_PENAL", "Código Procesal Penal")
])
def test_repeated_penal_headings(identity, title):
    pages = [
        {"page": 1, "text": title},
        {"page": 2, "text": title + " de la República Dominicana"},
        {"page": 3, "text": title}
    ]
    result = identify_named_document(pages, identity)
    assert result["status"] == "INSTRUMENT_CANDIDATE"
    assert result["count"] == 1
    assert result["candidates"][0]["page"] == 1

def test_competing_penal_instruments():
    pages = [
        {"page": 1, "text": "Código Penal"},
        {"page": 2, "text": "Código Procesal Penal"}
    ]
    result = identify_named_document(pages, "CODIGO_PENAL")
    assert result["status"] == "INSTRUMENT_AMBIGUOUS"

def test_missing_penal_identity():
    pages = [{"page": 1, "text": "Documento sin identificación"}]
    result = identify_named_document(pages, "CODIGO_PENAL")
    assert result["status"] == "INSTRUMENT_NOT_LOCATED"
