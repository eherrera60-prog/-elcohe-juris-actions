
import copy
import pytest

from web_client_165 import (
    render_context,
    generation_draft_details,
    generation_failure_explanation,
    documentary_audit_explanation,
    administrative_context_view,
)


def make_pilot(classification="CONCEPTUAL_ONLY"):
    return {
        "status": "PILOT_GENERATED",
        "generation_executed": True,
        "provider_request_attempted": True,
        "draft": True,
        "draft_classification": classification,
        "text": "Desarrollo jurídico conceptual.",
        "evidence_ids": [],
        "reference_metadata": [],
        "reference_hints": [],
        "documentary_links": [],
        "documentary_audit": {
            "status": "NO_TEXTUAL_ANCHORS"
        },
        "review_required": True,
        "semantic_verification_executed": False,
        "automatic_legal_certification": False,
    }


def render_pilot(pilot, role="admin"):
    return render_context(
        {
            "query": "Responsabilidad civil",
            "mode": "PROFESIONAL",
            "generation_pilot": pilot,
        },
        {"role": role},
    )


def test_conceptual_classification():
    html = render_pilot(make_pilot())

    assert "Desarrollo doctrinal general no verificado" in html
    assert "No constituye fundamentación documental" in html
    assert "Fragmentos documentales reconstruidos" not in html
    assert "revisión profesional obligatoria" in html


def test_hints_rendered_separately():
    pilot = make_pilot("CONCEPTUAL_WITH_REFERENCE_HINTS")

    pilot["reference_hints"] = [{
        "id": "HINT-1",
        "title": "Código Civil",
        "article_candidate": "1384",
    }]

    html = render_pilot(pilot)

    assert "Referencias pendientes de cotejo" in html
    assert "Código Civil" in html
    assert "artículo candidato 1384" in html
    assert "No constituyen fundamentos documentales" in html
    assert "Sin referencias vinculadas" in html
    assert "HINT-1" not in html


def test_documentary_anchored_classification():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["evidence_ids"] = ["E1"]

    pilot["reference_metadata"] = [{
        "id": "E1",
        "title": "Documento público",
        "article": "1384",
        "start_page": 290,
        "verified": False,
    }]

    pilot["documentary_links"] = [{
        "id": "E1",
        "quote": "Fragmento documental original autorizado.",
        "anchor_id": "ANCHOR-TEST",
        "start": 0,
        "end": len("Fragmento documental original autorizado."),
    }]

    pilot["documentary_audit"] = {
        "status": "LITERAL_LINKS_MATCHED"
    }

    html = render_pilot(pilot)

    assert "Borrador con respaldo documental sujeto a revisión" in html
    assert "Fragmentos documentales reconstruidos" in html
    assert "Fragmento documental original autorizado." in html
    assert "Documento público" in html
    assert "290" in html
    assert "ANCHOR-TEST" not in html
    assert "No existe certificación jurídica automática" in html


def test_unselected_documentary_link_not_rendered():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["documentary_links"] = [{
        "id": "UNSELECTED",
        "quote": "FRAGMENTO-NO-AUTORIZADO",
    }]

    html = generation_draft_details(pilot)

    assert "FRAGMENTO-NO-AUTORIZADO" not in html


def test_hint_cannot_duplicate_selected_evidence():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["evidence_ids"] = ["E1"]

    pilot["reference_hints"] = [{
        "id": "E1",
        "title": "REFERENCIA-DUPLICADA",
    }]

    html = generation_draft_details(pilot)

    assert "REFERENCIA-DUPLICADA" not in html


def test_documentary_html_escaped():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["evidence_ids"] = ["E1"]

    pilot["reference_metadata"] = [{
        "id": "E1",
        "title": "<script>title</script>",
        "source_url": "<script>source</script>",
    }]

    pilot["documentary_links"] = [{
        "id": "E1",
        "quote": "<script>unsafe</script>",
    }]

    html = render_pilot(pilot)

    assert "<script>unsafe</script>" not in html
    assert "<script>title</script>" not in html
    assert "<script>source</script>" not in html
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in html
    assert "&lt;script&gt;title&lt;/script&gt;" in html
    assert "&lt;script&gt;source&lt;/script&gt;" in html


def test_reference_hint_html_escaped():
    pilot = make_pilot("CONCEPTUAL_WITH_REFERENCE_HINTS")

    pilot["reference_hints"] = [{
        "id": "H1",
        "title": "<img src=x onerror=alert(1)>",
        "article_candidate": "<script>article</script>",
    }]

    html = render_pilot(pilot)

    assert "<img src=x onerror=alert(1)>" not in html
    assert "<script>article</script>" not in html
    assert "&lt;img" in html
    assert "&lt;script&gt;article&lt;/script&gt;" in html


def test_rejected_generation_status():
    pilot = {
        "status": "PILOT_FAILED",
        "generation_executed": False,
        "provider_request_attempted": True,
        "draft": True,
        "failure_reason": (
            "DOCUMENTARY_ANCHOR_MISSING_TEXTUAL_ANCHOR"
        ),
    }

    html = render_pilot(pilot)

    assert "Se intentó la generación externa" in html
    assert "control de anclajes" in html
    assert "El contexto recuperado permanece disponible" in html
    assert "Respuesta externa generada;" not in html


def test_preflight_failure_status():
    pilot = {
        "status": "PILOT_FAILED",
        "generation_executed": False,
        "provider_request_attempted": False,
        "draft": True,
        "failure_reason": "INVALID_EVIDENCE_CATALOG",
    }

    html = render_pilot(pilot)

    assert "No se inició el envío al proveedor externo" in html
    assert "integridad previos al envío" in html


def test_failed_draft_details_not_rendered():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["generation_executed"] = False
    pilot["evidence_ids"] = ["E1"]

    pilot["documentary_links"] = [{
        "id": "E1",
        "quote": "FRAGMENTO-RECHAZADO",
    }]

    assert generation_draft_details(pilot) == ""


def test_non_draft_orientation_unchanged():
    pilot = make_pilot()

    pilot["draft"] = False

    html = render_pilot(pilot)

    assert "Orientación generativa piloto" in html
    assert "Desarrollo doctrinal general no verificado" not in html
    assert generation_draft_details(pilot) == ""


def test_authorized_non_admin_draft():
    html = render_pilot(make_pilot(), role="user")

    assert "Desarrollo doctrinal general no verificado" in html
    assert "revisión profesional obligatoria" in html


def test_technical_failure_code_admin_only():
    pilot = {
        "status": "PILOT_FAILED",
        "generation_executed": False,
        "provider_request_attempted": True,
        "draft": True,
        "failure_reason": (
            "DOCUMENTARY_ANCHOR_INVALID_ANCHOR_IDS"
        ),
    }

    admin_html = render_pilot(pilot, role="admin")
    user_html = render_pilot(pilot, role="user")

    assert "DOCUMENTARY_ANCHOR_INVALID_ANCHOR_IDS" in admin_html
    assert "DOCUMENTARY_ANCHOR_INVALID_ANCHOR_IDS" not in user_html
    assert "control de anclajes" in user_html


@pytest.mark.parametrize("reason, expected", [
    (
        "DOCUMENTARY_ANCHOR_INVALID_ANCHOR_IDS",
        "control de anclajes",
    ),
    (
        "UNEXPECTED_PROVIDER_QUOTATIONS",
        "fuera del protocolo",
    ),
    (
        "INVALID_EVIDENCE_CATALOG",
        "integridad previos al envío",
    ),
    (
        "OUTPUT_IDS_INVALID",
        "contrato establecido",
    ),
])
def test_new_failure_explanations(reason, expected):
    assert expected in generation_failure_explanation(reason)


def test_no_textual_anchors_explanation():
    message = documentary_audit_explanation({
        "status": "NO_TEXTUAL_ANCHORS"
    })

    assert "sin fragmentos documentales vinculados" in message
    assert "No constituye fundamentación documental" in message


def test_consent_includes_legislative_and_judicial_extracts():
    from pathlib import Path
    import web_client_165

    source = Path(
        web_client_165.__file__
    ).read_text(encoding="utf-8")

    assert (
        "extractos de documentos legislativos "
        "y judiciales públicos al proveedor"
    ) in source


# ==========================================================
# NUEVAS PRUEBAS DE LA CORRECCION ADMINISTRATIVA
# ==========================================================

def test_administrative_projection_preserves_diagnostics():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["evidence_ids"] = ["INTERNAL-EVIDENCE"]

    pilot["reference_hints"] = [{
        "id": "INTERNAL-HINT",
        "title": "Código Civil",
    }]

    pilot["documentary_links"] = [{
        "id": "INTERNAL-EVIDENCE",
        "anchor_id": "INTERNAL-ANCHOR",
        "quote": "Fragmento documental original.",
    }]

    pilot["documentary_audit"] = {
        "status": "LITERAL_LINKS_MATCHED",
        "semantic_verified": False,
        "checks": [{
            "id": "INTERNAL-EVIDENCE",
            "anchor_id": "INTERNAL-ANCHOR",
        }],
    }

    result = {
        "generation_pilot": pilot,
        "knowledge": {"count": 6},
        "legal_audit": {"evidence_count": 7},
    }

    view = administrative_context_view(result)
    summary = view["generation_pilot"]

    assert summary["status"] == "PILOT_GENERATED"
    assert summary["generation_executed"] is True
    assert summary["draft_classification"] == "DOCUMENTARY_ANCHORED"
    assert summary["review_required"] is True
    assert summary["selected_evidence_count"] == 1
    assert summary["reference_hint_count"] == 1
    assert summary["documentary_link_count"] == 1

    assert summary["documentary_audit"]["status"] == (
        "LITERAL_LINKS_MATCHED"
    )

    assert summary["documentary_audit"]["checks_count"] == 1
    assert summary["documentary_audit"]["semantic_verified"] is False

    assert "INTERNAL-EVIDENCE" not in repr(summary)
    assert "INTERNAL-HINT" not in repr(summary)
    assert "INTERNAL-ANCHOR" not in repr(summary)

    assert view["knowledge"]["count"] == 6
    assert view["legal_audit"]["evidence_count"] == 7


def test_administrative_projection_does_not_mutate_result():
    pilot = make_pilot("DOCUMENTARY_ANCHORED")

    pilot["reference_hints"] = [{
        "id": "HINT-ORIGINAL",
        "title": "Código Civil",
    }]

    pilot["documentary_links"] = [{
        "id": "EVIDENCE-ORIGINAL",
        "anchor_id": "ANCHOR-ORIGINAL",
        "quote": "Texto documental original.",
    }]

    result = {"generation_pilot": pilot}
    original = copy.deepcopy(result)

    view = administrative_context_view(result)

    assert result == original
    assert view is not result
    assert view["generation_pilot"] is not pilot

    render_context(result, {"role": "admin"})

    assert result == original


def test_administrative_projection_excludes_unknown_fields():
    pilot = make_pilot()

    pilot["provider_payload"] = {
        "private_marker": "PRIVATE-PAYLOAD-TEST"
    }

    pilot["raw_provider_response"] = "RAW-RESPONSE-TEST"
    pilot["anchor_ids"] = ["RAW-ANCHOR-TEST"]

    pilot["documentary_audit"]["checks"] = [{
        "anchor_id": "NESTED-ANCHOR-TEST",
        "raw": "NESTED-RAW-TEST",
    }]

    html = render_pilot(pilot)

    assert "Información técnica administrativa" in html

    for marker in (
        "PRIVATE-PAYLOAD-TEST",
        "RAW-RESPONSE-TEST",
        "RAW-ANCHOR-TEST",
        "NESTED-ANCHOR-TEST",
        "NESTED-RAW-TEST",
    ):
        assert marker not in html


def test_administrative_visibility_remains_role_restricted():
    pilot = make_pilot("CONCEPTUAL_WITH_REFERENCE_HINTS")

    pilot["reference_hints"] = [{
        "id": "HINT-ROLE-TEST",
        "title": "Código Civil",
        "article_candidate": "1384",
    }]

    admin_html = render_pilot(pilot, role="admin")
    user_html = render_pilot(pilot, role="user")

    assert "Información técnica administrativa" in admin_html
    assert "Información técnica administrativa" not in user_html

    for html in (admin_html, user_html):
        assert "Referencias pendientes de cotejo" in html
        assert "Código Civil" in html
        assert "HINT-ROLE-TEST" not in html
