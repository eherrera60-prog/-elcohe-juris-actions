
import hashlib
from datetime import datetime, timezone
import pytest

from fastapi import HTTPException
import normative_registry_165 as registry


def test_review_validation():
    text, reason = registry.validate_review(
        "Articulo 14.- Plazo para recurrir.",
        "Cotejo documental efectuado."
    )
    assert text.startswith("Articulo 14")
    assert reason


def test_short_justification_rejected():
    with pytest.raises(HTTPException):
        registry.validate_review(
            "Articulo 14.- Plazo para recurrir.", "No"
        )


def test_non_admin_cannot_review():
    with pytest.raises(HTTPException) as exc:
        registry.record_article_review(
            "", "", "", "",
            {"role": "user", "sub": "test"}
        )
    assert exc.value.status_code == 403


def test_review_preserves_candidate():
    original = {
        "text": "Texto OCR",
        "article_verified": False
    }

    corrected = "Articulo 14.- Texto cotejado."
    sha = hashlib.sha256(corrected.encode()).hexdigest()

    result = registry.apply_article_review(
        original,
        (1, corrected, sha, datetime.now(timezone.utc))
    )

    assert original["text"] == "Texto OCR"
    assert result["candidate_text"] == "Texto OCR"
    assert result["text"] == corrected
    assert result["article_text_reviewed"]
    assert not result["article_verified"]
    assert not result["official_source_verified"]
    assert not result["vigency_verified"]


def test_corrupt_review_not_used():
    original = {"text": "Texto original"}

    result = registry.apply_article_review(
        original,
        (1, "Texto alterado", "incorrecto",
         datetime.now(timezone.utc))
    )

    assert result["text"] == "Texto original"
    assert result["review_integrity_error"]


def test_no_review_preserves_original():
    item = {"text": "Texto candidato"}
    assert registry.apply_article_review(item, None) == item
