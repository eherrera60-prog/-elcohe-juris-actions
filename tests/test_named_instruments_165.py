
import pytest

from normative_engine_165 import (
    recognize_named_instruments,
    named_normative_reference
)

from normative_registry_165 import retrieve_normative_context
from fastapi import HTTPException


@pytest.mark.parametrize("name,identity", [
    ("Código Civil", "CODIGO_CIVIL"),
    ("Código de Procedimiento Civil",
     "CODIGO_PROCEDIMIENTO_CIVIL"),
    ("Código de Trabajo", "CODIGO_TRABAJO"),
    ("Código Penal", "CODIGO_PENAL"),
    ("Código Procesal Penal", "CODIGO_PROCESAL_PENAL"),
    ("Código de Comercio", "CODIGO_COMERCIO"),
    ("Constitución dominicana", "CONSTITUCION"),
])
def test_recognize_instrument(name, identity):
    result = recognize_named_instruments(name)
    assert len(result) == 1
    assert result[0]["instrument_identity"] == identity
    assert result[0]["instrument_identity_verified"] is False


def test_civil_article():
    result = named_normative_reference(
        "Responsabilidad civil, artículo 1384 "
        "del Código Civil dominicano"
    )
    assert result["references"] == [{
        "instrument_identity":"CODIGO_CIVIL",
        "article":"1384"
    }]


def test_multiple_articles():
    result = named_normative_reference(
        "Artículos 1382, 1383 y 1384 del Código Civil"
    )
    assert result["requested_articles"] == [
        "1382", "1383", "1384"
    ]


def test_multiple_instruments():
    result = named_normative_reference(
        "Artículo 69 de la Constitución y "
        "artículo 1384 del Código Civil"
    )
    assert result["association_review_required"]
    assert result["references"] == []


def test_mixed_numbered_instrument():
    result = named_normative_reference(
        "Artículo 14 de la Ley 2-23 y "
        "artículo 1384 del Código Civil"
    )
    assert result["association_review_required"]


def test_range_requires_review():
    result = named_normative_reference(
        "Artículos 1382 al 1386 del Código Civil"
    )
    assert result["association_review_required"]


def test_numbered_law_unchanged():
    assert named_normative_reference(
        "Artículo 14 de la Ley 2-23"
    ) is None


def test_no_document_certification(monkeypatch):
    import normative_registry_165 as registry

    monkeypatch.setattr(
        registry,
        "retrieve_normative_evidence",
        lambda query, actor: {
            "status": "NORMATIVE_DOCUMENT_NOT_FOUND",
            "items": []
        }
    )

    result = retrieve_normative_context(
        "Artículo 1384 del Código Civil",
        {"role":"user","sub":"test-user"}
    )

    assert result["status"] == (
        "NAMED_INSTRUMENT_TEXT_NOT_RECOVERED"
    )
    assert result["items"] == []
    assert result["document_recovered"] is False
    assert result["article_verified"] is False
    assert result["vigency_verified"] is False


def test_named_reference_requires_authentication():
    with pytest.raises(HTTPException) as exc:
        retrieve_normative_context(
            "Artículo 1384 del Código Civil", {}
        )

    assert exc.value.status_code == 403
