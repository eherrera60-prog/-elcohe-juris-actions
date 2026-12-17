from web_client_165 import render_context, render_mode_protocol
from legal_mode_protocols_165 import prepare_mode_protocol
from legal_audit_165 import audit_claims


def test_teaching_protocol():
    html = render_mode_protocol({
        "mode_protocol": prepare_mode_protocol("DOCENTE")
    })
    assert "Modo: Docente" in html
    assert "100 puntos" in html
    assert "Las soluciones se reservan" in html
    assert "Protocolo metodológico" in html


def test_review_unsupported_claim():
    result = audit_claims({}, [{
        "statement": "Afirmación hipotética sin respaldo.",
        "type": "INTERPRETATION",
        "evidence_ids": []
    }], catalog={})

    assert result["status"] == "CLAIM_AUDIT_COMPLETED"
    assert result["results"][0]["status"] == "UNSUPPORTED_CLAIM"
    assert result["automatic_legal_certification"] is False


def test_normative_summary():
    html = render_context({
        "mode": "PROFESIONAL",
        "normative_recovery_summary": {
            "status": "DOCUMENTARY_CANDIDATES_RECOVERED",
            "registry_article_candidate_count": 1,
            "registry_page_candidate_count": 0,
            "public_candidate_count": 0
        },
        "public_document_extracts": [],
        "public_recovery_diagnostics": [
            {"status": "SOURCE_ACCESS_FAILED"}
        ]
    }, {"role": "user"})

    assert "Artículos candidatos del registro: 1" in html
    assert "Referencias documentales recuperadas" in html
    assert "Diagnósticos de recuperación pública" in html
    assert "No fue posible acceder a la fuente pública" in html
    assert "SOURCE_ACCESS_FAILED" in html


def test_judicial_date_and_missing_fields():
    html = render_context({
        "mode": "PROFESIONAL",
        "jurisprudential_evidence": {
            "external_search": {
                "candidates": [{
                    "court": "SCJ",
                    "decision_number": "16",
                    "date": "2008-11-05T00:00:00"
                }]
            }
        }
    }, {"role": "user"})

    assert "05/11/2008" in html
    assert "Datos bibliográficos pendientes" in html
    assert "ratio decidendi pendientes de verificación" in html


def test_single_public_page():
    html = render_context({
        "mode": "INVESTIGACION",
        "public_document_extracts": [{
            "title": "Reglamento",
            "article": "123",
            "start_page": 54,
            "end_page": 54,
            "extraction_method": "DIRECT_TEXT",
            "text": "Texto documental de prueba."
        }]
    }, {"role": "user"})

    assert "Página 54–54" not in html
    assert "Página 54" in html
    assert "Texto directo del PDF" in html
    assert "DIRECT_TEXT" in html


def test_extraction_method_traceability():
    for method, description in (
        ("DIRECT_TEXT", "Texto directo del PDF"),
        ("OCR_OPERATOR_SUPPLIED", "OCR aportado por operador"),
        ("PERSISTENT_PAGES", "Páginas persistentes")
    ):
        html = render_context({
            "mode": "INVESTIGACION",
            "public_document_extracts": [{
                "title": "Documento de prueba",
                "article": "1",
                "start_page": 1,
                "end_page": 1,
                "extraction_method": method,
                "text": "Texto candidato."
            }]
        }, {"role": "user"})

        assert description in html
        assert method in html
