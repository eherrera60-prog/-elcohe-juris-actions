
import asyncio
import hashlib

import pytest
from fastapi import HTTPException

import normative_import_mcp_165 as importer

PDF = b"%PDF-1.4 TEST"
SHA = hashlib.sha256(PDF).hexdigest()

ADMIN = {"role": "admin", "sub": "admin-test"}

BASE = {
    "source_url": "https://poderjudicial.gob.do/test.pdf",
    "instrument_type": "ley",
    "instrument_number": "108-05",
    "title": "Ley de Registro Inmobiliario",
    "actor": ADMIN
}


@pytest.fixture
def isolated(monkeypatch):
    calls = {"recover": 0, "store": 0}

    monkeypatch.setattr(
        importer.registry, "require_manager", lambda actor: None
    )

    monkeypatch.setattr(
        importer.engine, "allowed_source",
        lambda url: url == BASE["source_url"]
    )

    async def recover(url):
        calls["recover"] += 1
        return {
            "document_recovered": True,
            "content": PDF,
            "sha256": SHA
        }

    def extract(pdf):
        return [{"page": 1, "text": "Ley num. 108-05"}]

    def identify(*args):
        return {
            "status": "INSTRUMENT_CANDIDATE",
            "instrument_type": "ley",
            "instrument_number": "108-05"
        }

    def validate(*args):
        return {
            "instrument_type": "ley",
            "instrument_number": "108-05"
        }

    def store(*args):
        calls["store"] += 1
        return {
            "status": "STORED",
            "version": 1,
            "sha256": SHA
        }

    monkeypatch.setattr(importer.engine, "recover_document", recover)
    monkeypatch.setattr(importer.engine, "extract_pages", extract)
    monkeypatch.setattr(importer.engine, "identify_instrument", identify)
    monkeypatch.setattr(importer.registry, "validate_package", validate)
    monkeypatch.setattr(importer.registry, "store_normative_document", store)

    return calls


def execute(**kwargs):
    return asyncio.run(
        importer.import_normative_document(**{**BASE, **kwargs})
    )


def test_preview_without_write(isolated):
    result = execute()
    assert result["status"] == "PREVIEW_READY"
    assert result["document_stored"] is False
    assert isolated["store"] == 0


def test_admin_import(isolated):
    result = execute(operation="IMPORT", expected_sha256=SHA)
    assert result["status"] == "STORED"
    assert isolated["store"] == 1


@pytest.mark.parametrize("actor", [
    None, {},
    {"role": "user", "sub": "user-test"},
    {"role": "admin"}
])
def test_unauthorized(isolated, actor):
    with pytest.raises(HTTPException) as exc:
        execute(actor=actor)
    assert exc.value.status_code == 403
    assert isolated["recover"] == 0
    assert isolated["store"] == 0


@pytest.mark.parametrize("url", [
    "http://poderjudicial.gob.do/test.pdf",
    "https://127.0.0.1/test.pdf",
    "https://169.254.169.254/test.pdf",
    "https://example.com/test.pdf"
])
def test_unapproved_source(isolated, url):
    result = execute(source_url=url)
    assert result["status"] == "REQUEST_REJECTED"
    assert result["document_stored"] is False
    assert isolated["recover"] == 0
    assert isolated["store"] == 0


def test_import_requires_hash(isolated):
    result = execute(operation="IMPORT")
    assert result["status"] == "REQUEST_REJECTED"
    assert result["http_status"] == 422
    assert isolated["recover"] == 0


def test_document_changed(isolated):
    with pytest.raises(HTTPException) as exc:
        execute(operation="IMPORT", expected_sha256="a"*64)
    assert exc.value.status_code == 409
    assert isolated["store"] == 0


def test_ocr_required(isolated, monkeypatch):
    monkeypatch.setattr(
        importer.engine, "extract_pages",
        lambda pdf: [{"page": 1, "text": ""}]
    )
    result = execute()
    assert result["status"] == "OCR_REQUIRED"
    assert isolated["store"] == 0


def test_ambiguous_identity(isolated, monkeypatch):
    monkeypatch.setattr(
        importer.engine, "identify_instrument",
        lambda *args: {"status": "INSTRUMENT_AMBIGUOUS"}
    )
    result = execute(operation="IMPORT", expected_sha256=SHA)
    assert result["status"] == "INSTRUMENT_AMBIGUOUS"
    assert isolated["store"] == 0


def test_duplicate(isolated, monkeypatch):
    monkeypatch.setattr(
        importer.registry, "store_normative_document",
        lambda *args: {"status": "DUPLICATE", "version": 1}
    )
    result = execute(operation="IMPORT", expected_sha256=SHA)
    assert result["already_registered"] is True
    assert result["document_stored"] is False


def test_no_automatic_certification(isolated):
    result = execute()
    assert result["vigency_verified"] is False
    assert result["instrument_identity_verified"] is False
    assert result["official_source_verified"] is False
    assert result["review_required"] is True


def test_invalid_operation(isolated):
    result = execute(operation="DELETE")
    assert result["status"] == "REQUEST_REJECTED"
    assert isolated["store"] == 0


def test_ocr_unavailable(isolated, monkeypatch):
    monkeypatch.setattr(
        importer.engine, "extract_pages",
        lambda pdf: [{"page": 1, "text": ""}]
    )

    monkeypatch.setattr(
        importer.ocr, "available", lambda: False
    )

    result = execute(enable_ocr=True)

    assert result["status"] == "OCR_ENGINE_UNAVAILABLE"
    assert isolated["store"] == 0


def test_ocr_preview_without_write(isolated, monkeypatch):
    monkeypatch.setattr(
        importer.engine, "extract_pages",
        lambda pdf: [{"page": 1, "text": ""}]
    )

    monkeypatch.setattr(
        importer.ocr, "recover_scanned_pages",
        lambda pdf, pages: {
            "status": "OCR_COMPLETED",
            "pages": [{
                "page": 1,
                "text": "Ley num. 108-05",
                "extraction_method": "OCR_SPA"
            }]
        }
    )

    result = execute(enable_ocr=True)

    assert result["status"] == "PREVIEW_READY"
    assert isolated["store"] == 0
