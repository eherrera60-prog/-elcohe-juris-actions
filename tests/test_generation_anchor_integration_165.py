
from documentary_anchors_165 import (
    build_documentary_anchors,
    resolve_documentary_anchors,
)
from legal_generation_165 import (
    audit_documentary_links,
    validate_output,
)


def test_reconstructed_links_pass_independent_audit():
    evidence = [{
        "id": "A",
        "text": "Fragmento documental original autorizado.",
    }]

    anchors = build_documentary_anchors(evidence)

    output = {
        "text": "Explicación conceptual sujeta a revisión.",
        "evidence_ids": ["A"],
        "anchor_ids": [next(iter(anchors))],
    }

    assert validate_output(output, evidence, draft=True) is None

    result = resolve_documentary_anchors(
        output, evidence, anchors
    )

    assert result["status"] == "ANCHORS_RESOLVED"

    output["documentary_links"] = result["documentary_links"]

    audit = audit_documentary_links(output, evidence)

    assert audit["status"] == "LITERAL_LINKS_MATCHED"
    assert audit["semantic_verified"] is False


def test_whitespace_quote_rejected():
    evidence = [{
        "id": "A",
        "text": "Fragmento documental original.",
    }]

    output = {
        "evidence_ids": ["A"],
        "documentary_links": [
            {"id": "A", "quote": " " * 20}
        ],
    }

    audit = audit_documentary_links(output, evidence)

    assert audit["checks"][0]["literal_match"] is False


def test_textless_reference_cannot_support_quote():
    evidence = [{"id": "A", "title": "Pista documental"}]

    output = {
        "evidence_ids": ["A"],
        "documentary_links": [
            {"id": "A", "quote": " " * 20}
        ],
    }

    audit = audit_documentary_links(output, evidence)

    assert audit["checks"][0]["literal_match"] is False


def test_conceptual_output_without_evidence():
    output = {
        "text": "Explicación doctrinal general no verificada.",
        "evidence_ids": [],
        "anchor_ids": [],
    }

    assert validate_output(output, [], draft=True) is None

    result = resolve_documentary_anchors(output, [], {})

    assert result["status"] == "NO_TEXTUAL_ANCHORS"
    assert result["documentary_links"] == []
    assert result["semantic_verified"] is False


def test_provider_quote_not_used_for_reconstruction():
    evidence = [{
        "id": "A",
        "text": "Texto documental auténtico suministrado.",
    }]

    anchors = build_documentary_anchors(evidence)

    output = {
        "text": "Borrador sujeto a revisión.",
        "evidence_ids": ["A"],
        "anchor_ids": [next(iter(anchors))],
        "documentary_links": [
            {"id": "A", "quote": "Texto inventado por el proveedor."}
        ],
    }

    result = resolve_documentary_anchors(
        output, evidence, anchors
    )

    assert result["status"] == "ANCHORS_RESOLVED"
    assert result["documentary_links"][0]["quote"] == evidence[0]["text"]
