
from unittest.mock import AsyncMock, Mock
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import portal_normative_165 as portal


@pytest.fixture
def environment(monkeypatch):
    app = FastAPI()
    app.add_api_route(
        "/portal/normative",
        portal.normative_search,
        methods=["POST"]
    )

    session = {"csrf": "test-csrf"}

    actor = {
        "sub": "test-admin",
        "role": "admin"
    }

    monkeypatch.setattr(
        portal, "get_session",
        AsyncMock(return_value=session)
    )

    monkeypatch.setattr(
        portal, "get_actor",
        AsyncMock(return_value=actor)
    )

    monkeypatch.setattr(
        portal.registry,
        "can_verify_normative",
        lambda a: a["sub"] == "test-reviewer"
    )

    record = Mock(return_value={
        "status": "LEGAL_DECISION_PENDING_REVIEW",
        "decision_id": 17
    })

    control = Mock(return_value={
        "status": "LEGAL_DECISION_INDEPENDENTLY_REVIEWED",
        "decision_id": 17
    })

    history = Mock(return_value=[])

    monkeypatch.setattr(
        portal.registry,
        "record_legal_decision",
        record
    )

    monkeypatch.setattr(
        portal.registry,
        "control_legal_decision",
        control
    )

    monkeypatch.setattr(
        portal.registry,
        "legal_decision_history",
        history
    )

    return {
        "client": TestClient(app),
        "actor": actor,
        "session": session,
        "record": record,
        "control": control,
        "history": history
    }


def submit(env, operation, **fields):
    payload = {
        "csrf": "test-csrf",
        "operation": operation,
        **fields
    }

    return env["client"].post(
        "/portal/normative",
        content=urlencode(payload),
        headers={
            "content-type":
            "application/x-www-form-urlencoded"
        }
    )


def record_fields():
    return {
        "query": "Artículo 14 de la Ley 2-23",
        "document_sha256": "a" * 64,
        "dimension": "OFFICIAL_AUTHENTICITY",
        "conclusion": "UNDETERMINED",
        "reference_date": "2026-12-04",
        "evidence_ids": "1,2",
        "motivation":
            "Motivación jurídica sintética de prueba.",
        "research_scope":
            "Alcance documental sintético de prueba.",
        "confirmed": "yes"
    }


def test_record_success(environment):
    response = submit(
        environment,
        "decision_record",
        **record_fields()
    )

    assert response.status_code == 200
    assert "17" in response.text

    args = environment["record"].call_args.args

    assert args[5] == [1, 2]
    assert args[3] == "UNDETERMINED"


def test_record_requires_admin(environment):
    environment["actor"]["role"] = "user"

    response = submit(
        environment,
        "decision_record",
        **record_fields()
    )

    assert response.status_code == 403
    environment["record"].assert_not_called()


def test_invalid_csrf(environment):
    response = submit(
        environment,
        "decision_record",
        **record_fields(),
        csrf="incorrect"
    )

    assert response.status_code == 403
    environment["record"].assert_not_called()


def test_confirmation_required(environment):
    fields = record_fields()
    fields["confirmed"] = ""

    response = submit(
        environment,
        "decision_record",
        **fields
    )

    assert response.status_code == 422
    environment["record"].assert_not_called()


@pytest.mark.parametrize(
    "invalid", ["", "abc", "1,,2", "1,x"]
)
def test_invalid_evidence_ids(environment, invalid):
    fields = record_fields()
    fields["evidence_ids"] = invalid

    response = submit(
        environment,
        "decision_record",
        **fields
    )

    assert response.status_code == 422
    environment["record"].assert_not_called()


def test_history_empty(environment):
    response = submit(
        environment,
        "decision_history",
        query="Artículo 14 de la Ley 2-23"
    )

    assert response.status_code == 200
    assert "No existen decisiones" in response.text


def test_history_escapes_html(environment):
    environment["history"].return_value = [{
        "decision_id": 17,
        "motivation": "<script>alert(1)</script>",
        "own_decision": True,
        "revoked_at": None,
        "status": "LEGAL_DECISION_PENDING_REVIEW"
    }]

    response = submit(
        environment,
        "decision_history",
        query="Artículo 14 de la Ley 2-23"
    )

    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;" in response.text


def test_verify_dispatch(environment):
    response = submit(
        environment,
        "decision_verify",
        decision_id="17",
        motivation="Motivación independiente de prueba.",
        confirmed="yes"
    )

    assert response.status_code == 200
    assert environment["control"].call_args.args[:2] == (
        17, "verify"
    )


def test_revoke_dispatch(environment):
    response = submit(
        environment,
        "decision_revoke",
        decision_id="17",
        motivation="Motivación de revocación de prueba.",
        confirmed="yes"
    )

    assert response.status_code == 200
    assert environment["control"].call_args.args[:2] == (
        17, "revoke"
    )


def test_invalid_decision_id(environment):
    response = submit(
        environment,
        "decision_verify",
        decision_id="abc",
        confirmed="yes"
    )

    assert response.status_code == 422
    environment["control"].assert_not_called()


def test_control_error_propagation(environment):
    environment["control"].side_effect = HTTPException(
        403, "Revisor no autorizado."
    )

    response = submit(
        environment,
        "decision_verify",
        decision_id="17",
        confirmed="yes"
    )

    assert response.status_code == 403


def test_duplicate_form_fields(environment):
    response = environment["client"].post(
        "/portal/normative",
        content=(
            "csrf=test-csrf&operation=decision_verify"
            "&decision_id=17&decision_id=18"
        ),
        headers={
            "content-type":
            "application/x-www-form-urlencoded"
        }
    )

    assert response.status_code == 400
    environment["control"].assert_not_called()
