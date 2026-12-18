
import asyncio
import hashlib

import pytest
from fastapi import HTTPException

import legal_engine_165 as engine


QUERY = "Articulo 1384 del Codigo Civil"
DOCUMENT = "Texto juridico hipotetico.\n\nSegundo parrafo."


@pytest.fixture
def isolated(monkeypatch):
    calls = []

    def prepare(query, mode, actor, limit):
        calls.append(("internal", query))
        return {
            "mode": mode,
            "knowledge": {"items": []},
            "normative_evidence": {"items": []},
            "jurisprudential_evidence": {"items": []}
        }

    async def external(query, **kwargs):
        calls.append(("external", query))
        return {
            "external_search_executed": True,
            "candidates": []
        }

    async def public(context, query, mode):
        calls.append(("public", query))

    monkeypatch.setattr(engine, "prepare_context", prepare)
    monkeypatch.setattr(
        engine, "search_external_jurisprudence", external
    )
    monkeypatch.setattr(
        engine, "external_search_required",
        lambda *args: True
    )
    monkeypatch.setattr(
        engine, "attach_public_normative_context", public
    )
    monkeypatch.setattr(
        engine, "prioritize_thematic_normative_context",
        lambda *args: None
    )
    monkeypatch.setattr(
        engine, "reconcile_public_normative_context",
        lambda *args: None
    )

    return calls


def execute(mode="REVISION", **kwargs):
    return asyncio.run(
        engine.prepare_context_integrated(
            QUERY, mode, {}, 2, **kwargs
        )
    )


def test_revision_accepts_document(isolated):
    result = execute(document=DOCUMENT)
    review = result["document_review"]

    assert review["status"] == (
        "DOCUMENT_REVIEW_CONTEXT_PREPARED"
    )
    assert review["document_segmentation_executed"]
    assert review["semantic_review_executed"] is False
    assert review["automatic_legal_certification"] is False

    segmentation = review["document_segmentation"]

    assert segmentation["sha256"] == hashlib.sha256(
        DOCUMENT.encode("utf-8")
    ).hexdigest()

    assert segmentation["document_modified"] is False
    assert len(segmentation["segments"]) == 2

    for segment in segmentation["segments"]:
        assert segment["text"] == DOCUMENT[
            segment["start"]:segment["end"]
        ]


def test_document_not_transmitted_to_search(isolated):
    result = execute(document=DOCUMENT)

    assert isolated
    assert all(query == QUERY for _, query in isolated)

    review = result["document_review"]

    assert review["document_used_as_search_query"] is False
    assert review["document_persistence_requested"] is False


def test_revision_without_document(isolated):
    result = execute()

    assert result["document_review"]["status"] == (
        "REVIEW_CONTEXT_PREPARED"
    )
    assert result["document_review"][
        "document_segmentation_executed"
    ] is False


@pytest.mark.parametrize("document", ["", "   ", "x" * 100001])
def test_invalid_document(isolated, document):
    with pytest.raises(HTTPException) as exc:
        execute(document=document)

    assert exc.value.status_code == 422
    assert not isolated


@pytest.mark.parametrize(
    "mode", ["PROFESIONAL", "DOCENTE", "INVESTIGACION"]
)
def test_document_restricted_to_review_modes(isolated, mode):
    with pytest.raises(HTTPException) as exc:
        execute(mode=mode, document=DOCUMENT)

    assert exc.value.status_code == 422
    assert not isolated


def test_adversarial_findings_remain_restricted(isolated):
    with pytest.raises(HTTPException) as exc:
        execute(document=DOCUMENT, findings=[])

    assert exc.value.status_code == 422


def test_revision_claim_audit(isolated):
    result = execute(
        document=DOCUMENT,
        claims=[{
            "statement": "Afirmacion sin evidencia.",
            "type": "INTERPRETATION",
            "evidence_ids": []
        }]
    )

    audit = result["legal_audit"]["claim_audit"]

    assert audit["status"] == "CLAIM_AUDIT_COMPLETED"
    assert audit["results"][0]["status"] == "UNSUPPORTED_CLAIM"
    assert audit["automatic_legal_certification"] is False
