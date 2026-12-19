from web_client_165 import (
    generation_failure_explanation,
    documentary_audit_explanation,
)


def test_documentary_mismatch_explanation():
    result = generation_failure_explanation("DOCUMENTARY_LINK_MISMATCH")
    assert "no coincide" in result
    assert "rechazado" in result


def test_missing_documentary_link_explanation():
    result = generation_failure_explanation("DOCUMENTARY_LINK_MISSING")
    assert "faltan vínculos" in result


def test_unsupported_reference_explanation():
    result = generation_failure_explanation("UNSUPPORTED_LEGAL_REFERENCE")
    assert "sin respaldo documental" in result


def test_provider_error_explanation():
    result = generation_failure_explanation("HTTP_503")
    assert "error de servicio" in result


def test_unknown_error_is_not_exposed():
    result = generation_failure_explanation("<script>secret</script>")
    assert "<script>" not in result
    assert "secret" not in result


def test_literal_match_is_not_legal_certification():
    result = documentary_audit_explanation(
        {"status": "LITERAL_LINKS_MATCHED"}
    )
    assert "coinciden literalmente" in result
    assert "No acredita vigencia" in result


def test_pending_documentary_review():
    result = documentary_audit_explanation(
        {"status": "REVIEW_REQUIRED"}
    )
    assert "pendiente" in result
    assert "No se presume respaldo jurídico" in result
