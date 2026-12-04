
import pytest
from fastapi import HTTPException
import normative_registry_165 as registry


def test_reviewer_permission(monkeypatch):
    monkeypatch.setenv(
        "ELCOHE_NORMATIVE_REVIEWER_SUBJECTS", "reviewer"
    )
    assert registry.can_verify_normative(
        {"role": "user", "sub": "reviewer"}
    )
    assert not registry.can_verify_normative(
        {"role": "admin", "sub": "other"}
    )


def test_self_verification_rejected(monkeypatch):
    monkeypatch.setenv(
        "ELCOHE_NORMATIVE_REVIEWER_SUBJECTS", "reviewer"
    )
    with pytest.raises(HTTPException) as exc:
        registry.require_independent_reviewer(
            {"role": "user", "sub": "reviewer"},
            "reviewer"
        )
    assert exc.value.status_code == 403


def test_independent_reviewer(monkeypatch):
    monkeypatch.setenv(
        "ELCOHE_NORMATIVE_REVIEWER_SUBJECTS", "reviewer"
    )
    registry.require_independent_reviewer(
        {"role": "user", "sub": "reviewer"},
        "author"
    )


def test_unauthorized_revocation():
    with pytest.raises(HTTPException) as exc:
        registry.control_article_review(
            1, "revoke", "Motivo de prueba.",
            {"role": "user", "sub": "test"}
        )
    assert exc.value.status_code == 403


def test_history_requires_admin():
    with pytest.raises(HTTPException) as exc:
        registry.review_history(
            "Articulo 14 Ley 2-23",
            {"role": "user", "sub": "test"}
        )
    assert exc.value.status_code == 403


def test_invalid_justification():
    with pytest.raises(HTTPException):
        registry.review_justification("No")
