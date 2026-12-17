import asyncio
import pytest

from legal_mode_protocols_165 import (
    PROTOCOLS,
    prepare_mode_protocol,
)
import legal_generation_165 as generation


@pytest.mark.parametrize("mode", list(PROTOCOLS))
def test_protocol_contract(mode):
    result = prepare_mode_protocol(mode)
    assert result["mode"] == mode
    assert result["dimensions"]
    assert result["deliverables"]
    assert result["analysis_executed"] is False
    assert result["semantic_verification_executed"] is False
    assert result["automatic_legal_certification"] is False
    assert result["review_required"] is True


def test_protocols_are_differentiated():
    dimensions = {
        tuple(p["dimensions"])
        for p in PROTOCOLS.values()
    }
    assert len(dimensions) == 5


def test_protocol_isolation():
    result = prepare_mode_protocol("DOCENTE")
    result["dimensions"].clear()
    assert prepare_mode_protocol("DOCENTE")["dimensions"]


def test_teaching_policy():
    policy = prepare_mode_protocol(
        "DOCENTE"
    )["evaluation_policy"]
    assert policy["rubric_default_points"] == 100
    assert policy["withhold_solutions_for_assessment"]


@pytest.mark.parametrize("draft", [False, True])
def test_adversarial_generation_blocked(monkeypatch, draft):
    monkeypatch.setattr(
        generation, "configured", lambda: True
    )

    def forbidden():
        pytest.fail("Quota must not be reserved")

    monkeypatch.setattr(
        generation, "reserve_attempt", forbidden
    )

    result = asyncio.run(generation.generate_pilot(
        {
            "query": generation.PUBLIC_TOPICS[0],
            "mode": "ADVERSARIAL"
        },
        {"role": "admin"},
        consent=True,
        draft=draft
    ))

    assert result["status"] == (
        "ADVERSARIAL_EXTERNAL_GENERATION_BLOCKED"
    )
    assert result["generation_executed"] is False


@pytest.mark.parametrize("mode", list(PROTOCOLS))
def test_portal_protocol_display(mode):
    from web_client_165 import render_mode_protocol

    result = {
        "mode_protocol": prepare_mode_protocol(mode)
    }

    html = render_mode_protocol(result)

    assert "Protocolo metodológico" in html
    assert "Dimensiones del análisis" in html
    assert "Productos esperados" in html
    assert "certificación automática" in html


def test_portal_protocol_rejects_unknown_mode():
    from web_client_165 import render_mode_protocol

    assert render_mode_protocol({
        "mode_protocol": {
            "mode": "<script>alert(1)</script>"
        }
    }) == ""


def test_portal_protocol_legacy_context():
    from web_client_165 import render_mode_protocol

    assert render_mode_protocol({}) == ""


def test_adversarial_portal_notice():
    from web_client_165 import render_mode_protocol

    html = render_mode_protocol({
        "mode_protocol":
            prepare_mode_protocol("ADVERSARIAL")
    })

    assert "Generación externa bloqueada" in html
