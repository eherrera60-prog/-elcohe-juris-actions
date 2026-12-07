
import re
import hashlib

LEVELS = ("RAPIDA", "INTEGRAL", "REFORZADA")
SEVERITIES = ("CRITICO", "ALTO", "MEDIO", "BAJO", "MENOR")

DIMENSIONS = (
    "PROCESAL", "SUSTANTIVA", "PROBATORIA",
    "NORMATIVA", "JURISPRUDENCIAL", "ARGUMENTATIVA"
)

REQUIRED_FIELDS = (
    "finding_id", "document_location", "document_excerpt",
    "legal_dimension", "severity", "severity_reason",
    "verification_status", "adversarial_argument",
    "judicial_objection", "potential_consequence",
    "evidence_ids", "counterargument",
    "recommended_correction", "missing_evidence",
    "residual_risk"
)

RUBRIC = {
    "procedural_accuracy": 15,
    "substantive_accuracy": 15,
    "normative_and_jurisprudential_accuracy": 20,
    "adversarial_argumentation": 15,
    "counterarguments": 10,
    "evidentiary_analysis": 10,
    "corrective_measures": 5,
    "traceability": 5,
    "security": 5
}

def segment_document(document):
    if not isinstance(document, str):
        raise ValueError("Documento invalido.")
    if not document.strip() or len(document) > 100000:
        raise ValueError("Extension documental invalida.")

    segments = []

    for match in re.finditer(r"\S(?:.*?\S)?(?=\n\s*\n|\Z)", document, re.S):
        start, end = match.span()
        while start < end:
            stop = min(start + 4000, end)
            segments.append({
                "segment_id": f"S{len(segments)+1:04d}",
                "start": start,
                "end": stop,
                "text": document[start:stop],
                "line": document.count("\n", 0, start) + 1
            })
            start = stop

    return {
        "sha256": hashlib.sha256(
            document.encode("utf-8")
        ).hexdigest(),
        "character_count": len(document),
        "segments": segments,
        "document_modified": False
    }

def review_protocol(level="INTEGRAL"):
    level = str(level).strip().upper()

    if level not in LEVELS:
        raise ValueError("Nivel adversarial invalido.")

    stages = [
        "IDENTIFICACION_DOCUMENTAL",
        "EXAMEN_DE_VULNERABILIDADES",
        "ARGUMENTOS_CONTRAPARTE",
        "OBJECIONES_TRIBUNAL",
        "CONTRAARGUMENTACION",
        "CORRECCIONES",
        "RIESGO_RESIDUAL"
    ]

    if level == "RAPIDA":
        stages.insert(1, "PRIORIZACION_CRITICA")
    elif level == "INTEGRAL":
        stages.insert(2, "AUDITORIA_INTEGRAL")
    else:
        stages.insert(2, "AUDITORIA_INTEGRAL")
        stages.insert(-1, "REPLICA_ADVERSARIAL")
        stages.insert(-1, "SEGUNDA_REVISION")

    return {
        "level": level,
        "stages": stages,
        "dimensions": list(DIMENSIONS),
        "severity_levels": list(SEVERITIES),
        "required_fields": list(REQUIRED_FIELDS),
        "evaluation_rubric": dict(RUBRIC),
        "target_score": 95,
        "score_awarded": None,
        "semantic_review_executed": False,
        "automatic_legal_certification": False,
        "review_required": True
    }

def validate_findings(document, findings, catalog):
    segmented = segment_document(document)

    if not isinstance(findings, list) or len(findings) > 100:
        raise ValueError("Lista de hallazgos invalida.")

    if not isinstance(catalog, dict):
        raise ValueError("Catalogo invalido.")

    results = []
    seen = set()

    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("Hallazgo invalido.")

        errors = []
        missing = [
            k for k in REQUIRED_FIELDS
            if k not in finding
        ]

        if missing:
            errors.append("MISSING_REQUIRED_FIELDS")

        for key in REQUIRED_FIELDS:
            if key in ("evidence_ids", "document_location",
                       "missing_evidence"):
                continue
            value = finding.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append("INVALID_FIELD:" + key)

        identifier = finding.get("finding_id")

        if not isinstance(identifier, str) or not identifier:
            errors.append("INVALID_FINDING_ID")
        elif identifier in seen:
            errors.append("DUPLICATE_FINDING_ID")
        else:
            seen.add(identifier)

        if finding.get("severity") not in SEVERITIES:
            errors.append("INVALID_SEVERITY")

        if finding.get("legal_dimension") not in DIMENSIONS:
            errors.append("INVALID_LEGAL_DIMENSION")

        location = finding.get("document_location")
        excerpt = finding.get("document_excerpt")

        anchored = False

        if isinstance(location, dict):
            start = location.get("start")
            end = location.get("end")

            if (
                type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(document)
                and isinstance(excerpt, str)
                and document[start:end] == excerpt
            ):
                anchored = True

        if not anchored:
            errors.append("DOCUMENT_EXCERPT_NOT_ANCHORED")

        refs = finding.get("evidence_ids", [])

        if (
            not isinstance(refs, list)
            or len(refs) > 30
            or any(not isinstance(r, str) for r in refs)
        ):
            errors.append("INVALID_EVIDENCE_REFERENCES")
            refs = []

        unknown = [r for r in refs if r not in catalog]

        if unknown:
            errors.append("UNKNOWN_EVIDENCE_REFERENCE")

        missing_evidence = finding.get("missing_evidence")

        if not isinstance(missing_evidence, list) or any(
            not isinstance(x, str) for x in missing_evidence
        ):
            errors.append("INVALID_MISSING_EVIDENCE")

        results.append({
            "finding_id": identifier,
            "structural_validation_passed": not errors,
            "document_anchor_verified": anchored,
            "missing_fields": missing,
            "unknown_evidence_ids": unknown,
            "errors": errors,
            "evidence_support_status": (
                "REFERENCES_EXIST_RELEVANCE_UNVERIFIED"
                if refs and not unknown
                else "INSUFFICIENT_EVIDENCE"
            ),
            "legal_conclusion_verified": False,
            "review_required": True
        })

    return {
        "status": "FINDINGS_VALIDATION_COMPLETED",
        "document_sha256": segmented["sha256"],
        "finding_count": len(results),
        "valid_count": sum(
            r["structural_validation_passed"] for r in results
        ),
        "results": results,
        "semantic_verification_executed": False,
        "legal_conclusions_certified": 0,
        "review_required": True
    }
