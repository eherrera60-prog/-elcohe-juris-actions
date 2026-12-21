
import asyncio
import json

import httpx
import pytest

import legal_generation_165 as g


def run_draft(monkeypatch, items, response):
    monkeypatch.setenv("ELCOHE_GENERATION_ENABLED", "1")
    monkeypatch.setenv("ELCOHE_GENERATION_PROVIDER", "openai")
    monkeypatch.setenv("ELCOHE_GENERATION_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")

    monkeypatch.setattr(
        g, "draft_evidence_payload", lambda context: items
    )

    reservations = []
    requests = []

    def reserve():
        reservations.append(True)
        return True

    monkeypatch.setattr(g, "reserve_attempt", reserve)

    original = httpx.AsyncClient

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)

        outbound = json.loads(
            payload["messages"][1]["content"]
        )

        output = response(outbound)

        return httpx.Response(
            200,
            json={
                "choices": [{
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(output)
                    },
                }]
            },
        )

    monkeypatch.setattr(
        g.httpx,
        "AsyncClient",
        lambda **kw: original(
            transport=httpx.MockTransport(handler),
            **kw
        )
    )

    result = asyncio.run(
        g.generate_pilot(
            {
                "query": g.PUBLIC_TOPICS[2],
                "mode": "PROFESIONAL",
            },
            {"role": "admin"},
            True,
            draft=True,
        )
    )

    assert len(reservations) == 1
    assert len(requests) == 1

    return result


def conceptual_response(outbound):
    return {
        "text": (
            "La guarda permite examinar conceptualmente "
            "el control de una cosa y su intervención causal."
        ),
        "evidence_ids": [],
        "anchor_ids": [],
    }


def test_conceptual_without_documents(monkeypatch):
    result = run_draft(
        monkeypatch, [], conceptual_response
    )

    assert result["generation_executed"]
    assert result["draft_classification"] == "CONCEPTUAL_ONLY"
    assert result["documentary_audit"]["status"] == "NO_TEXTUAL_ANCHORS"
    assert result["automatic_legal_certification"] is False


def test_hints_separated_from_provider(monkeypatch):
    items = [{
        "id": "HINT",
        "title": "Código Civil",
        "article_candidate": "1384",
        "reference_kind": "PUBLIC_SEARCH_HINT",
    }]

    def response(outbound):
        assert outbound["evidence"] == []
        assert outbound["documentary_anchors"] == []
        assert "HINT" not in json.dumps(outbound)
        return conceptual_response(outbound)

    result = run_draft(monkeypatch, items, response)

    assert result["generation_executed"]
    assert result["draft_classification"] == (
        "CONCEPTUAL_WITH_REFERENCE_HINTS"
    )
    assert result["reference_hints"][0]["id"] == "HINT"
    assert result["evidence_ids"] == []


def test_documentary_anchored_flow(monkeypatch):
    items = [{
        "id": "A",
        "title": "Documento público de prueba",
        "text": "Fragmento documental original autorizado.",
    }]

    def response(outbound):
        return {
            "text": "Interpretación conceptual sujeta a revisión.",
            "evidence_ids": ["A"],
            "anchor_ids": [
                outbound["documentary_anchors"][0]["anchor_id"]
            ],
        }

    result = run_draft(monkeypatch, items, response)

    assert result["generation_executed"]
    assert result["draft_classification"] == "DOCUMENTARY_ANCHORED"
    assert result["documentary_links"][0]["quote"] == items[0]["text"]
    assert result["semantic_verification_executed"] is False


def test_invented_anchor_rejected(monkeypatch):
    result = run_draft(
        monkeypatch,
        [{"id": "A", "text": "Fragmento documental autorizado."}],
        lambda outbound: {
            "text": "Borrador conceptual.",
            "evidence_ids": ["A"],
            "anchor_ids": ["INVENTED"],
        },
    )

    assert not result["generation_executed"]
    assert result["provider_request_attempted"]
    assert result["failure_reason"].startswith(
        "DOCUMENTARY_ANCHOR_"
    )


def test_missing_anchor_rejected(monkeypatch):
    result = run_draft(
        monkeypatch,
        [{"id": "A", "text": "Fragmento documental autorizado."}],
        lambda outbound: {
            "text": "Borrador conceptual.",
            "evidence_ids": ["A"],
            "anchor_ids": [],
        },
    )

    assert result["failure_reason"] == (
        "DOCUMENTARY_ANCHOR_MISSING_TEXTUAL_ANCHOR"
    )


@pytest.mark.parametrize("answer", [
    "El artículo 1384 del Código Civil dispone una regla.",
    "La Ley 834-78 establece una obligación.",
    "La sentencia núm. 16 establece una regla.",
    "El precedente TC/0019/24 resuelve la cuestión.",
    "La sentencia SCJ-PS-25-1389 establece el criterio.",
])
def test_unsupported_conceptual_citations(monkeypatch, answer):
    result = run_draft(
        monkeypatch,
        [],
        lambda outbound: {
            "text": answer,
            "evidence_ids": [],
            "anchor_ids": [],
        },
    )

    assert result["failure_reason"] == "UNSUPPORTED_LEGAL_REFERENCE"
    assert not result["generation_executed"]


def test_hint_cannot_be_cited_as_evidence(monkeypatch):
    result = run_draft(
        monkeypatch,
        [{"id": "HINT", "title": "Código Civil"}],
        lambda outbound: {
            "text": "Explicación conceptual.",
            "evidence_ids": ["HINT"],
            "anchor_ids": [],
        },
    )

    assert result["failure_reason"] == "OUTPUT_ID_UNAUTHORIZED"


def test_provider_quotation_rejected(monkeypatch):
    result = run_draft(
        monkeypatch,
        [],
        lambda outbound: {
            "text": "Explicación conceptual.",
            "evidence_ids": [],
            "anchor_ids": [],
            "documentary_links": [
                {"id": "X", "quote": "Texto inventado"}
            ],
        },
    )

    assert result["failure_reason"] == (
        "UNEXPECTED_PROVIDER_QUOTATIONS"
    )


def test_duplicate_catalog_rejected():
    with pytest.raises(ValueError):
        g.partition_draft_evidence([
            {"id": "A", "text": "Primer fragmento documental."},
            {"id": "A", "text": "Segundo fragmento documental."},
        ])


def test_missing_anchor_field_rejected(monkeypatch):
    result = run_draft(
        monkeypatch,
        [],
        lambda outbound: {
            "text": "Explicación conceptual.",
            "evidence_ids": [],
        },
    )

    assert result["failure_reason"] == (
        "DOCUMENTARY_ANCHOR_INVALID_ANCHOR_IDS"
    )


def test_duplicate_evidence_selection_rejected(monkeypatch):
    result = run_draft(
        monkeypatch,
        [{"id": "A", "text": "Fragmento documental autorizado."}],
        lambda outbound: {
            "text": "Explicación conceptual.",
            "evidence_ids": ["A", "A"],
            "anchor_ids": [],
        },
    )

    assert result["failure_reason"] == "OUTPUT_IDS_INVALID"
