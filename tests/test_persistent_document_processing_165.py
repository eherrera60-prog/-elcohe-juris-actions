import asyncio
import hashlib
import json

import pytest

import public_normative_archive_165 as a
import public_legislative_sources_165 as s
from legal_engine_165 import reconcile_public_normative_context


def encode(pages):
    payload = json.dumps(
        pages, ensure_ascii=False, separators=(",", ":")
    )
    return payload, hashlib.sha256(payload.encode()).hexdigest()


def fixture_pages():
    return [{
        "page": 1,
        "text": "Artículo 123. Texto documental.",
        "extraction_method": "DIRECT_TEXT",
    }]


def test_persistent_pages_integrity():
    pages = fixture_pages()
    payload, digest = encode(pages)

    assert a.decode_persistent_pages(payload, digest) == pages
    assert a.decode_persistent_pages(payload, "invalid") is None


@pytest.mark.parametrize("change", [
    {"page": 2},
    {"page": True},
    {"text": "invalid\x00"},
    {"extraction_method": "UNKNOWN"},
])
def test_invalid_page_structure(change):
    pages = fixture_pages()
    pages[0].update(change)

    assert a.decode_persistent_pages(*encode(pages)) is None


@pytest.mark.parametrize("method,expected", [
    ("DIRECT_TEXT", "DIRECT_TEXT"),
    ("OCR_OPERATOR_SUPPLIED", "OCR_OPERATOR_SUPPLIED"),
    (None, "OCR_OPERATOR_SUPPLIED"),
])
def test_persistent_pages_first(monkeypatch, method, expected):
    pages = fixture_pages()

    if method is None:
        pages[0].pop("extraction_method")
    else:
        pages[0]["extraction_method"] = method

    monkeypatch.setattr(
        a, "read_archive", lambda *args: b"%PDF-fixture"
    )

    monkeypatch.setattr(
        a, "read_ocr", lambda *args: pages
    )

    def extract(data, *, pages=None):
        assert pages is not None, "Unexpected PDF reprocessing"
        return [{
            "article": "123",
            "start_page": 1,
            "end_page": 1,
        }]

    diagnostics = []

    items = asyncio.run(a.recover_archived_articles(
        s.JCE_REGULATION, extract, diagnostics
    ))

    assert items[0]["extraction_method"] == expected
    assert not items[0]["article_verified"]
    assert not items[0]["vigency_verified"]

    assert {
        "status": "PERSISTENT_PAGES_REUSED"
    } in diagnostics


def test_missing_metadata_rejected_in_storage():
    pages = fixture_pages()
    pages[0].pop("extraction_method")

    assert a.decode_persistent_pages(*encode(pages)) is None


def test_direct_extraction_fallback(monkeypatch):
    monkeypatch.setattr(
        a, "read_archive", lambda *args: b"%PDF-fixture"
    )

    monkeypatch.setattr(
        a, "read_ocr", lambda *args: None
    )

    def extract(data):
        return [{"article": "123"}]

    items = asyncio.run(a.recover_archived_articles(
        s.JCE_REGULATION, extract, []
    ))

    assert items[0]["article"] == "123"


@pytest.mark.parametrize("title", [
    "Ley 4-23",
    "Ley Orgánica de los Actos del Estado Civil",
])
def test_unresolved_regulation_reference(title):
    context = {
        "query": (
            "Artículo 123 del Reglamento de aplicación de la "
            + title
        ),
        "normative_evidence": {
            "status": "NO_EXPLICIT_NORMATIVE_REFERENCE",
            "items": [],
        },
        "public_document_extracts": [],
    }

    reconcile_public_normative_context(context)

    refs = context[
        "normative_recovery_summary"
    ]["unresolved_references"]

    assert len(refs) == 1
    assert refs[0]["instrument_type"] == "reglamento"
    assert refs[0]["instrument_number"] == "4-23"
    assert refs[0]["article"] == "123"


def test_resolved_regulation_reference():
    context = {
        "query": (
            "Artículo 123 del Reglamento de aplicación "
            "de la Ley 4-23"
        ),
        "normative_evidence": {"items": []},
        "public_document_extracts": [{
            "id": "PUBLIC-TEST",
            "instrument_type": "reglamento",
            "instrument_number": "4-23",
            "article": "123",
            "text": "Texto candidato.",
        }],
    }

    reconcile_public_normative_context(context)

    summary = context["normative_recovery_summary"]

    assert not summary["unresolved_references"]
    assert len(summary["public_resolved_references"]) == 1
    assert not summary["official_source_verified"]
