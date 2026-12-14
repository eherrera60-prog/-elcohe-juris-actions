import asyncio
import hashlib
import httpx
import pytest
import normative_engine_165 as engine


def test_exact_instrument_identity():
    pages = [{
        "page": 1,
        "text": "Ley núm. 2-23\nArtículo 1. Texto."
    }]
    r = engine.identify_instrument(
        pages, "ley", "2-23"
    )
    assert r["status"] == "INSTRUMENT_CANDIDATE"
    assert not r["instrument_identity_verified"]


def test_wrong_instrument_number():
    pages = [{
        "page": 1,
        "text": "Ley núm. 12-23\nArtículo 1. Texto."
    }]
    r = engine.identify_instrument(
        pages, "ley", "2-23"
    )
    assert r["status"] == "INSTRUMENT_NOT_LOCATED"


def test_wrong_instrument_type():
    pages = [{
        "page": 1,
        "text": "Decreto núm. 2-23\nArtículo 1. Texto."
    }]
    r = engine.identify_instrument(
        pages, "ley", "2-23"
    )
    assert r["status"] == "INSTRUMENT_NOT_LOCATED"


def test_ambiguous_instrument():
    pages = [
        {"page": 1, "text": "Ley núm. 2-23"},
        {"page": 2, "text": "Ley núm. 2-23"},
    ]
    r = engine.identify_instrument(
        pages, "ley", "2-23"
    )
    assert r["status"] == "INSTRUMENT_AMBIGUOUS"


def test_article_scoped_to_instrument():
    pages = [{
        "page": 1,
        "text": (
            "Ley núm. 2-23\n"
            "Artículo 1. Primera disposición.\n"
            "Ley núm. 3-23\n"
            "Artículo 1. Segunda disposición."
        )
    }]
    r = engine.locate_instrument_article(
        pages, "ley", "2-23", "1"
    )
    assert r["status"] == "ARTICLE_CANDIDATE"
    assert r["count"] == 1
    assert "Primera disposición" in r["candidates"][0]["text"]
    assert "Segunda disposición" not in r["candidates"][0]["text"]
    assert not r["article_verified"]


def test_article_in_other_instrument_rejected():
    pages = [{
        "page": 1,
        "text": (
            "Ley núm. 2-23\n"
            "Artículo 1. Primera disposición.\n"
            "Ley núm. 3-23\n"
            "Artículo 10. Segunda disposición."
        )
    }]
    r = engine.locate_instrument_article(
        pages, "ley", "2-23", "10"
    )
    assert r["status"] == "ARTICLE_NOT_LOCATED"


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (403, b"", "SOURCE_ACCESS_FAILED"),
        (302, b"", "REDIRECT_REQUIRES_REVIEW"),
        (200, b"<html>Error</html>", "INVALID_PDF"),
        (200, b"%PDF-1.4\nTEST", "DOCUMENT_RECOVERED"),
    ]
)
def test_http_recovery(
    monkeypatch, status, body, expected
):
    original = httpx.AsyncClient

    def handler(request):
        return httpx.Response(
            status,
            content=body,
            headers={"location": "https://example.org"}
            if status == 302 else {},
        )

    def client_factory(**kwargs):
        return original(
            transport=httpx.MockTransport(handler),
            **kwargs
        )

    monkeypatch.setattr(
        engine.httpx,
        "AsyncClient",
        client_factory
    )

    r = asyncio.run(engine.recover_document(
        "https://bibliotecadelcongreso.gob.do/test.pdf"
    ))

    assert r["status"] == expected
    assert not r["vigency_verified"]
    assert not r["instrument_identity_verified"]

    if expected == "DOCUMENT_RECOVERED":
        assert r["sha256"] == hashlib.sha256(body).hexdigest()


def test_download_size_limit(monkeypatch):
    original = httpx.AsyncClient

    def handler(request):
        return httpx.Response(
            200, content=b"%PDF-" + b"x" * 100
        )

    def client_factory(**kwargs):
        return original(
            transport=httpx.MockTransport(handler),
            **kwargs
        )

    monkeypatch.setattr(engine, "MAX_BYTES", 32)
    monkeypatch.setattr(
        engine.httpx,
        "AsyncClient",
        client_factory
    )

    r = asyncio.run(engine.recover_document(
        "https://bibliotecadelcongreso.gob.do/test.pdf"
    ))

    assert r["status"] == "DOCUMENT_TOO_LARGE"
    assert not r["document_recovered"]

@pytest.mark.parametrize('target,expected,calls', [
    ('https://www.consultoria.gov.do/final.pdf','DOCUMENT_RECOVERED',2),
    ('https://example.org/final.pdf','REDIRECT_SOURCE_NOT_ALLOWED',1),
    ('/start.pdf','REDIRECT_LIMIT_OR_LOOP',1),
    ('http://consultoria.gov.do/final.pdf','REDIRECT_SOURCE_NOT_ALLOWED',1),
])
def test_opt_in_institutional_redirect(monkeypatch,target,expected,calls):
    original = httpx.AsyncClient
    requests = []
    def handler(request):
        requests.append(str(request.url))
        if len(requests)==1:
            return httpx.Response(302,headers={'location':target})
        return httpx.Response(200,content=b'%PDF-1.4\nTEST')
    monkeypatch.setattr(engine.httpx,'AsyncClient',lambda **kw: original(transport=httpx.MockTransport(handler),**kw))
    r=asyncio.run(engine.recover_document('https://consultoria.gov.do/start.pdf',allow_institutional_redirects=True))
    assert r['status']==expected and len(requests)==calls
    assert not r['article_verified'] and not r['vigency_verified']
