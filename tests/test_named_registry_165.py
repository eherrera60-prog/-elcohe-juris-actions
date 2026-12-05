
import hashlib
import pytest

import normative_engine_165 as e
import normative_registry_165 as r

from unittest.mock import Mock

ACTOR = {"role":"user","sub":"test-user"}

PAGES = [{
    "page": 1,
    "text": (
        "CODIGO CIVIL" + chr(10)
        + "Articulo 1382. Texto sintetico A." + chr(10)
        + "Articulo 1383. Texto sintetico B." + chr(10)
        + "Articulo 1384. Texto sintetico C."
    )
}]


def test_named_document_identity():
    result = e.identify_instrument(
        PAGES,"instrumento","CODIGO_CIVIL"
    )
    assert result["status"] == "INSTRUMENT_CANDIDATE"
    assert result["instrument_identity_verified"] is False


def test_wrong_named_identity():
    result = e.identify_instrument(
        PAGES,"instrumento","CODIGO_TRABAJO"
    )
    assert result["status"] == "INSTRUMENT_NOT_LOCATED"


def test_named_article():
    result = e.locate_instrument_article(
        PAGES,"instrumento","CODIGO_CIVIL","1383"
    )
    assert result["status"] == "ARTICLE_CANDIDATE"
    assert "Texto sintetico B" in result["candidates"][0]["text"]
    assert "Texto sintetico C" not in result["candidates"][0]["text"]
    assert result["article_verified"] is False


def test_named_article_index():
    items = r.build_normative_article_index(
        PAGES,"instrumento","CODIGO_CIVIL"
    )
    assert [i["article"] for i in items] == [
        "1382","1383","1384"
    ]


def test_named_parser():
    assert r.parse_normative_reference(
        "Articulo 1384 del Codigo Civil"
    ) == {
        "instrument_type":"instrumento",
        "instrument_number":"CODIGO_CIVIL",
        "article":"1384"
    }


def test_named_package(monkeypatch):
    pdf = b"%PDF-1.4 TEST"

    monkeypatch.setattr(
        r,"extract_pages",lambda data:PAGES
    )

    package = r.validate_package(
        pdf,
        {
            "sha256":hashlib.sha256(pdf).hexdigest(),
            "complete_document_processed":True,
            "page_count":1,
            "pages":[{
                **PAGES[0],
                "extraction_method":"DIRECT_TEXT"
            }]
        },
        "instrumento",
        "CODIGO_CIVIL"
    )

    assert package["instrument_number"] == "CODIGO_CIVIL"
    assert package["official_source_verified"] is False
    assert package["vigency_verified"] is False


def test_named_retrieval(monkeypatch):
    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(return_value={
            "status":"ARTICLE_CANDIDATE",
            "items":[{
                "article":"1384",
                "text":"Texto sintetico",
                "article_verified":False
            }]
        })
    )

    result = r.retrieve_normative_context(
        "Articulo 1384 del Codigo Civil",ACTOR
    )

    assert result["status"] == "NAMED_REFERENCES_RECOVERED"
    assert result["document_recovered"] is True
    assert result["vigency_verified"] is False


def test_named_missing_document(monkeypatch):
    monkeypatch.setattr(
        r,"retrieve_normative_evidence",
        Mock(return_value={
            "status":"NORMATIVE_DOCUMENT_NOT_FOUND",
            "items":[]
        })
    )

    result = r.retrieve_normative_context(
        "Articulo 1384 del Codigo Civil",ACTOR
    )

    assert result["status"] == "NAMED_INSTRUMENT_TEXT_NOT_RECOVERED"
    assert result["document_recovered"] is False
    assert len(result["unresolved_references"]) == 1
