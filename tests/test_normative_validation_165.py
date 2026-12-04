
import pytest
from fastapi import HTTPException
import normative_registry_165 as registry


def payload():
    return {
        "evidence_type": "OFFICIAL_SOURCE",
        "source_url": (
            "https://poderjudicial.gob.do/"
            "wp-content/uploads/2023/08/"
            "Ley2-23-sobre-recurso-de-casacion.pdf"
        ),
        "source_sha256": "a" * 64,
        "source_page": 10,
        "evidence_text": "Texto documental para prueba.",
        "justification": "Justificacion exclusivamente de prueba."
    }


def test_valid_payload():
    result = registry.validate_normative_evidence_payload(payload())
    assert result["evidence_type"] == "OFFICIAL_SOURCE"


@pytest.mark.parametrize("field,value", [
    ("source_url", "https://example.com/document.pdf"),
    ("source_url", "http://poderjudicial.gob.do/document.pdf"),
    ("source_sha256", "invalid"),
    ("source_page", 0),
    ("source_page", True),
    ("evidence_text", ""),
    ("justification", ""),
    ("evidence_type", "UNKNOWN"),
    ("event_date", "2026-99-99")
])
def test_invalid_payload(field, value):
    data = payload()
    data[field] = value

    with pytest.raises(HTTPException) as exc:
        registry.validate_normative_evidence_payload(data)

    assert exc.value.status_code == 422


def test_publication_requires_date():
    data = payload()
    data["evidence_type"] = "OFFICIAL_PUBLICATION"

    with pytest.raises(HTTPException):
        registry.validate_normative_evidence_payload(data)


def test_non_admin_cannot_record():
    with pytest.raises(HTTPException) as exc:
        registry.record_normative_validation_evidence(
            "Articulo 14 Ley 2-23",
            "a" * 64,
            payload(),
            {"role": "user", "sub": "test"}
        )

    assert exc.value.status_code == 403
