
import ast
from pathlib import Path
from normative_assessment_165 import assess_normative_evidence

def test_registry_integration():
    tree = ast.parse(
        Path("normative_registry_165.py").read_text()
    )
    fn = next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef)
        and n.name == "retrieve_normative_evidence"
    )
    assert any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "assess_normative_evidence"
        for n in ast.walk(fn)
    )

def test_temporal_evidence_preserves_uncertainty():
    result = assess_normative_evidence([
        {
            "evidence_id": 1,
            "evidence_type": "REPEAL",
            "evidence_status": "INDEPENDENT_EVIDENCE_REVIEWED",
            "event_date": "2025-01-01"
        }
    ], "2026-12-04")

    assert result["vigency_status"] == "VIGENCY_UNDETERMINED"
    assert not result["vigency_verified"]
    assert not result["temporal_applicability_verified"]

def test_deployment_includes_evaluator():
    assert "normative_assessment_165.py" in (
        Path("Dockerfile").read_text()
    )
