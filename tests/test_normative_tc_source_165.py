
from normative_engine_165 import (
    allowed_source,
    normalize_tc_137_document,
    identify_instrument,
    prepare_normative_pages,
)

URL = 'https://tribunalsitestorage.blob.core.windows.net/media/3561/ley_137-11.pdf'

RAW = (
    "Ley QglyphÉÉFío. 137:11 Orgánica. G. O. 10622\n"
    "EL COQglyphÉÉFíGRESO QglyphÉÉFíACIOQglyphÉÉFíAL\n"
    "En QglyphÉÉFíombre de la República\n"
    "Ley QglyphÉÉFío. 137:11\n"
)

def test_exact_tc_source():
    assert allowed_source(URL)
    assert not allowed_source(URL + "?x=1")
    assert not allowed_source(URL + "#fragment")
    assert not allowed_source(URL.replace("3561", "9999"))
    assert not allowed_source(URL.replace("https:", "http:"))

def test_tc_normalization_preserves_original():
    pages = [{"page": 1, "text": RAW}]
    normalized = normalize_tc_137_document(pages)
    assert normalized[0]["raw_text"] == RAW
    assert "Ley No. 137-11" in normalized[0]["text"]
    assert pages[0]["text"] == RAW
    assert prepare_normative_pages(pages)[0]["raw_text"] == RAW

def test_unrelated_document_unchanged():
    pages = [{"page": 1, "text": "Texto QglyphÉÉFí"}]
    assert normalize_tc_137_document(pages) == pages

def test_tc_identity():
    pages = [{"page": 1, "text": RAW}]
    assert identify_instrument(pages, "ley", "137-11")[
        "status"
    ] == "INSTRUMENT_CANDIDATE"
