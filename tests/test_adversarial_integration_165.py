
import asyncio
import pytest
import legal_engine_165 as engine
from adversarial_engine_165 import REQUIRED_FIELDS
from fastapi import HTTPException

@pytest.fixture
def isolated_context(monkeypatch):
    calls = []

    def prepare(query, mode, actor, limit):
        calls.append(query)
        return {
            "mode": mode,
            "knowledge": {"items": []},
            "normative_evidence": {"items": []},
            "jurisprudential_evidence": {"items": []}
        }

    async def external(*args, **kwargs):
        pytest.fail("Busqueda externa no autorizada.")

    monkeypatch.setattr(engine, "prepare_context", prepare)
    monkeypatch.setattr(
        engine, "search_external_jurisprudence", external
    )
    return calls

def execute(**kwargs):
    return asyncio.run(
        engine.prepare_context_integrated(
            "Articulo 14 de la Ley 2-23",
            "ADVERSARIAL", {}, 2, **kwargs
        )
    )

def sample():
    finding = {
        k: "Pendiente de revision"
        for k in REQUIRED_FIELDS
    }

    finding.update({
        "finding_id": "H001",
        "document_location": {"start": 0, "end": 5},
        "document_excerpt": "Texto",
        "severity": "ALTO",
        "legal_dimension": "PROCESAL",
        "evidence_ids": [],
        "missing_evidence": ["Prueba documental"]
    })
    return finding

def test_document_separated_from_query(isolated_context):
    result = execute(
        document="Texto confidencial hipotetico.",
        review_level="REFORZADA"
    )

    assert isolated_context == [
        "Articulo 14 de la Ley 2-23"
    ]

    review = result["adversarial_review"]
    assert review["selected_level"] == "REFORZADA"
    assert review["document_segmentation_executed"]
    assert review["document_used_as_search_query"] is False
    assert review["external_search_blocked"]

def test_structural_validation(isolated_context):
    result = execute(
        document="Texto original",
        findings=[sample()]
    )

    review = result["adversarial_review"]
    assert review["structural_validator_executed"]
    validation = review["findings_validation"]
    assert validation["valid_count"] == 1
    assert validation["legal_conclusions_certified"] == 0
    assert validation["results"][0][
        "evidence_support_status"
    ] == "INSUFFICIENT_EVIDENCE"

def test_fabricated_excerpt(isolated_context):
    finding = sample()
    finding["document_excerpt"] = "Falso"

    result = execute(
        document="Texto original",
        findings=[finding]
    )

    assert result["adversarial_review"][
        "findings_validation"
    ]["valid_count"] == 0

def test_unknown_evidence(isolated_context):
    finding = sample()
    finding["evidence_ids"] = ["FUENTE-INEXISTENTE"]

    result = execute(
        document="Texto original",
        findings=[finding]
    )

    assert result["adversarial_review"][
        "findings_validation"
    ]["valid_count"] == 0

def test_findings_require_document(isolated_context):
    with pytest.raises(HTTPException) as exc:
        execute(findings=[sample()])
    assert exc.value.status_code == 422

def test_invalid_review_level(isolated_context):
    with pytest.raises(HTTPException) as exc:
        execute(review_level="INVALIDO")
    assert exc.value.status_code == 422

def test_document_size_limit(isolated_context):
    with pytest.raises(HTTPException) as exc:
        execute(document="x" * 100001)
    assert exc.value.status_code == 422

def test_legacy_adversarial_call(isolated_context):
    result = execute()
    review = result["adversarial_review"]
    assert review["selected_level"] == "INTEGRAL"
    assert not review["structural_validator_executed"]

def test_no_automatic_legal_certification(isolated_context):
    result = execute(
        document="Texto original",
        findings=[sample()]
    )
    review = result["adversarial_review"]
    assert review["semantic_review_executed"] is False
    assert review["automatic_legal_certification"] is False
