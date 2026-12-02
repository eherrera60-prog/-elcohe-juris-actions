import pytest

from normative_engine_165 import (
    allowed_source,
    extract_pages,
    locate_article,
    result,
)


def test_official_source():
    assert allowed_source(
        "https://bibliotecadelcongreso.gob.do/leyes/1844-1847.pdf"
    )


@pytest.mark.parametrize("url", [
    "http://bibliotecadelcongreso.gob.do/test.pdf",
    "https://bibliotecadelcongreso.gob.do.example.org/a.pdf",
    "https://bibliotecadelcongreso.gob.do@evil.org/a.pdf",
    "https://127.0.0.1/a.pdf",
    "https://bibliotecadelcongreso.gob.do:8080/a.pdf",
])
def test_untrusted_source(url):
    assert not allowed_source(url)


def test_article_candidate():
    pages = [{
        "page": 3,
        "text": "Art. 1384. Texto de prueba.\nArt. 1385. Otro texto."
    }]
    r = locate_article(pages, "1384")
    assert r["status"] == "ARTICLE_CANDIDATE"
    assert r["candidates"][0]["start_page"] == 3
    assert "Otro texto" not in r["candidates"][0]["text"]
    assert r["article_verified"] is False
    assert r["vigency_verified"] is False


def test_article_continuity():
    pages = [
        {"page": 4, "text": "Artículo 10. Primera parte"},
        {"page": 5, "text": "Continuación.\nArtículo 11. Otro."},
    ]
    r = locate_article(pages, "10")
    assert r["candidates"][0]["start_page"] == 4
    assert r["candidates"][0]["end_page"] == 5
    assert "Continuación" in r["candidates"][0]["text"]


def test_article_not_found():
    r = locate_article(
        [{"page": 1, "text": "Artículo 1385. Texto."}],
        "1384",
    )
    assert r["status"] == "ARTICLE_NOT_LOCATED"


def test_ambiguous_article():
    r = locate_article([
        {"page": 1, "text": "Artículo 1. Primera ley."},
        {"page": 2, "text": "Artículo 1. Segunda ley."},
    ], "1")
    assert r["status"] == "ARTICLE_AMBIGUOUS"
    assert r["count"] == 2
    assert not r["instrument_identity_verified"]


def test_article_exact_number():
    r = locate_article(
        [{"page": 1, "text": "Artículo 13840. Texto."}],
        "1384",
    )
    assert r["status"] == "ARTICLE_NOT_LOCATED"


def test_empty_text():
    r = locate_article([{"page": 1, "text": ""}], "1")
    assert r["status"] == "TEXT_EXTRACTION_UNAVAILABLE"


def test_invalid_pdf():
    with pytest.raises(ValueError, match="INVALID_PDF"):
        extract_pages(b"<html>Not a PDF</html>")


def test_vigency_not_inferred():
    r = result("DOCUMENT_RECOVERED")
    assert r["vigency_status"] == "VIGENCY_UNDETERMINED"
    assert not r["vigency_verified"]
    assert r["review_required"]
