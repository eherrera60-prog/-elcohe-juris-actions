import hashlib
import pytest

from fastapi import HTTPException
import normative_registry_165 as registry


def fixture(monkeypatch):
    pdf = b"%PDF-1.4\nTEST"

    pages = [{
        "page": 1,
        "text": "Ley núm. 2-23\nArtículo 1.- Objeto.",
        "extraction_method": "OCR_SPA"
    }]

    monkeypatch.setattr(
        registry, "extract_pages",
        lambda data: pages
    )

    evidence = {
        "sha256": hashlib.sha256(pdf).hexdigest(),
        "complete_document_processed": True,
        "page_count": 1,
        "pages": pages,
    }

    return pdf, evidence


def test_package_valid(monkeypatch):
    pdf, evidence = fixture(monkeypatch)

    result = registry.validate_package(
        pdf, evidence, "ley", "2-23"
    )

    assert result["page_count"] == 1
    assert not result["official_source_verified"]
    assert not result["instrument_identity_verified"]
    assert not result["vigency_verified"]
    assert result["pages"][0]["raw_text"]


def test_wrong_hash_rejected(monkeypatch):
    pdf, evidence = fixture(monkeypatch)
    evidence["sha256"] = "incorrecto"

    with pytest.raises(HTTPException):
        registry.validate_package(
            pdf, evidence, "ley", "2-23"
        )


def test_partial_document_rejected(monkeypatch):
    pdf, evidence = fixture(monkeypatch)
    evidence["complete_document_processed"] = False

    with pytest.raises(HTTPException):
        registry.validate_package(
            pdf, evidence, "ley", "2-23"
        )


def test_wrong_identity_rejected(monkeypatch):
    pdf, evidence = fixture(monkeypatch)

    with pytest.raises(HTTPException):
        registry.validate_package(
            pdf, evidence, "ley", "3-23"
        )


def test_non_admin_rejected():
    with pytest.raises(HTTPException) as error:
        registry.store_normative_document(
            b"", {}, "ley", "2-23",
            "Ley sobre recurso de casación",
            "", "ADMIN",
            {"role": "user", "sub": "test"}
        )

    assert error.value.status_code == 403


def test_empty_page_rejected(monkeypatch):
    pdf, evidence = fixture(monkeypatch)
    evidence["pages"][0]["text"] = ""

    with pytest.raises(HTTPException):
        registry.validate_package(
            pdf, evidence, "ley", "2-23"
        )
