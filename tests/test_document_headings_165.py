
import pytest
from normative_engine_165 import identify_named_document

@pytest.mark.parametrize("identity,heading,page", [
    ("CODIGO_CIVIL", "CÓDIGO CIVIL", 25),
    ("CODIGO_PROCEDIMIENTO_CIVIL",
     "CÓDIGO DE PROCEDIMIENTO CIVIL", 8),
    ("CODIGO_COMERCIO", "CÓDIGO DE COMERCIO", 7),
    ("CONSTITUCION", "CONSTITUCIÓN", 2),
])
def test_heading_after_index(identity, heading, page):
    pages = [
        {"page": i, "text": "Indice documental"}
        for i in range(1, page)
    ]
    pages.append({"page": page, "text": heading})
    r = identify_named_document(pages, identity)
    assert r["status"] == "INSTRUMENT_CANDIDATE"
    assert r["candidates"][0]["page"] == page
    assert not r["instrument_identity_verified"]

def test_labor_running_headers():
    pages = [
        {"page": i,
         "text": "Código de Trabajo de la República Dominicana"}
        for i in range(1, 11)
    ]
    pages.append({
        "page": 11,
        "text": chr(10).join([
            "CÓDIGO DE TRABAJO",
            "DE LA REPÚBLICA DOMINICANA",
            "LEY NO. 16-92",
            "PRINCIPIOS FUNDAMENTALES",
            "PRINCIPIO I"
        ])
    })
    r = identify_named_document(pages, "CODIGO_TRABAJO")
    assert r["status"] == "INSTRUMENT_CANDIDATE"
    assert r["candidates"][0]["page"] == 11
    assert not r["instrument_identity_verified"]

def test_wrong_code_rejected():
    r = identify_named_document(
        [{"page": 1, "text": "CÓDIGO DE COMERCIO"}],
        "CODIGO_CIVIL"
    )
    assert r["status"] == "INSTRUMENT_NOT_LOCATED"

def test_ambiguous_heading_preserved():
    r = identify_named_document([
        {"page": 1, "text": "CÓDIGO CIVIL"},
        {"page": 2, "text": "CÓDIGO CIVIL"}
    ], "CODIGO_CIVIL")
    assert r["status"] == "INSTRUMENT_AMBIGUOUS"
