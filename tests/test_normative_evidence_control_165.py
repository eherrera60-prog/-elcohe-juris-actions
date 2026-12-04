
import pytest
from fastapi import HTTPException
import normative_registry_165 as registry


@pytest.mark.parametrize("verified,revoked,expected", [
    (False, False, "PENDING_VERIFICATION"),
    (True, False, "INDEPENDENT_EVIDENCE_REVIEWED"),
    (False, True, "EVIDENCE_REVOKED"),
    (True, True, "EVIDENCE_REVOKED"),
])
def test_evidence_status(verified, revoked, expected):
    assert registry.validation_evidence_status(
        verified, revoked
    ) == expected


@pytest.mark.parametrize("operation", ["verify", "revoke"])
def test_unauthorized_control(operation, monkeypatch):
    monkeypatch.setattr(
        registry, "can_verify_normative", lambda actor: False
    )

    with pytest.raises(HTTPException) as exc:
        registry.control_normative_validation_evidence(
            1, operation, "Justificacion de prueba",
            {"role": "user", "sub": "unauthorized"}
        )

    assert exc.value.status_code == 403


def test_self_verification_rejected(monkeypatch):
    monkeypatch.setattr(
        registry, "can_verify_normative", lambda actor: True
    )

    with pytest.raises(HTTPException) as exc:
        registry.require_independent_reviewer(
            {"role": "admin", "sub": "same-author"},
            "same-author"
        )

    assert exc.value.status_code == 403


def test_invalid_operation():
    with pytest.raises(HTTPException) as exc:
        registry.control_normative_validation_evidence(
            1, "unknown", "Justificacion de prueba",
            {"role": "admin", "sub": "test"}
        )

    assert exc.value.status_code == 422
