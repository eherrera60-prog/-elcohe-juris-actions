import asyncio
import hashlib

import normative_engine_165 as engine


def test_repeal_indicator():
    pages = [{
        "page": 7,
        "text": "Se deroga la Ley núm. 10-20."
    }]
    r = engine.detect_temporal_indicators(pages)
    assert r[0]["type"] == "POSSIBLE_EXPRESS_REPEAL"
    assert r[0]["page"] == 7
    assert not r[0]["legal_effect_verified"]


def test_amendment_indicator():
    pages = [{
        "page": 3,
        "text": "Se modifica el artículo 5."
    }]
    r = engine.detect_temporal_indicators(pages)
    assert r[0]["type"] == "POSSIBLE_AMENDMENT"


def test_entry_into_force_indicator():
    pages = [{
        "page": 4,
        "text": "Esta ley entrará en vigencia."
    }]
    r = engine.detect_temporal_indicators(pages)
    assert r[0]["type"] == "POSSIBLE_ENTRY_INTO_FORCE"


def test_no_temporal_indicators():
    assert engine.detect_temporal_indicators([
        {"page": 1, "text": "Artículo 1. Objeto."}
    ]) == []


def mock_document(monkeypatch, pages):
    data = b"%PDF-1.4\nTEST"

    async def recover(url):
        return engine.result(
            "DOCUMENT_RECOVERED",
            document_recovered=True,
            official_host_validated=True,
            source_url=url,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            content=data,
        )

    monkeypatch.setattr(
        engine, "recover_document", recover
    )

    monkeypatch.setattr(
        engine, "extract_pages", lambda data: pages
    )


def verify():
    return asyncio.run(
        engine.verify_normative_evidence(
            "https://bibliotecadelcongreso.gob.do/test.pdf",
            "ley", "2-23", "1"
        )
    )


def test_integrated_candidate(monkeypatch):
    mock_document(monkeypatch, [{
        "page": 1,
        "text": "Ley núm. 2-23\nArtículo 1. Objeto."
    }])

    r = verify()

    assert r["status"] == "ARTICLE_CANDIDATE"
    assert r["document_recovered"]
    assert r["official_host_validated"]
    assert len(r["sha256"]) == 64
    assert "content" not in r
    assert not r["article_verified"]
    assert not r["vigency_verified"]


def test_integrated_wrong_identity(monkeypatch):
    mock_document(monkeypatch, [{
        "page": 1,
        "text": "Ley núm. 3-23\nArtículo 1. Objeto."
    }])

    r = verify()

    assert r["status"] == "INSTRUMENT_NOT_LOCATED"
    assert not r["instrument_identity_verified"]


def test_temporal_review_required(monkeypatch):
    mock_document(monkeypatch, [{
        "page": 1,
        "text": (
            "Ley núm. 2-23\n"
            "Artículo 1. Se deroga una disposición."
        )
    }])

    r = verify()

    assert r["vigency_status"] == "TEMPORAL_REVIEW_REQUIRED"
    assert not r["vigency_verified"]
    assert not r["temporal_search_complete"]


def test_absence_does_not_prove_vigency(monkeypatch):
    mock_document(monkeypatch, [{
        "page": 1,
        "text": "Ley núm. 2-23\nArtículo 1. Objeto."
    }])

    r = verify()

    assert r["vigency_status"] == "VIGENCY_UNDETERMINED"
    assert not r["vigency_verified"]


def test_extraction_failure(monkeypatch):
    mock_document(monkeypatch, [])

    def fail(data):
        raise ValueError("INVALID_PDF")

    monkeypatch.setattr(engine, "extract_pages", fail)

    r = verify()

    assert r["status"] == "DOCUMENT_EXTRACTION_FAILED"
    assert not r["article_verified"]
    assert not r["vigency_verified"]
    assert "content" not in r


def test_failed_recovery(monkeypatch):
    async def fail(url):
        return engine.result(
            "SOURCE_ACCESS_FAILED",
            http_status=403,
        )

    monkeypatch.setattr(engine, "recover_document", fail)

    r = verify()

    assert r["status"] == "SOURCE_ACCESS_FAILED"
    assert not r["document_recovered"]
    assert not r["vigency_verified"]
