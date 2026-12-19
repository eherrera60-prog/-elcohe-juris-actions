from legal_generation_165 import (
    audit_reference_coverage,
    audit_documentary_links,
)


def check(text, evidence):
    return audit_reference_coverage(
        {
            "text": text,
            "evidence_ids": [e["id"] for e in evidence],
        },
        evidence,
    )


def test_code_article_supported():
    result = check(
        "Artículo 1384 del Código Civil.",
        [{
            "id": "A",
            "title": "Código Civil dominicano",
            "article": "1384",
            "text": "Fragmento documental hipotético.",
        }],
    )
    assert result["unmatched_references"] == []
    assert result["semantic_verified"] is False


def test_wrong_code_article_rejected():
    result = check(
        "Artículo 1384 del Código Civil.",
        [{
            "id": "A",
            "title": "Código Civil dominicano",
            "article": "1382",
            "text": "Fragmento documental hipotético.",
        }],
    )
    assert "codigo civil:art.1384" in result["unmatched_references"]


def test_wrong_code_rejected():
    result = check(
        "Artículo 1384 del Código Civil.",
        [{
            "id": "A",
            "title": "Código Penal",
            "article": "1384",
            "text": "Fragmento documental hipotético.",
        }],
    )
    assert "codigo civil:art.1384" in result["unmatched_references"]


def test_metadata_is_not_documentary_support():
    result = check(
        "Artículo 1384 del Código Civil.",
        [{
            "id": "A",
            "title": "Código Civil",
            "article_candidate": "1384",
        }],
    )
    assert "codigo civil:art.1384" in result["unmatched_references"]


def test_conceptual_explanation_without_citation():
    result = check(
        "La guarda y la propiedad son conceptos jurídicos diferenciables.",
        [],
    )
    assert result["unmatched_references"] == []
    assert result["semantic_verified"] is False


def test_invalid_documentary_link_container():
    result = audit_documentary_links(
        {"evidence_ids": [], "documentary_links": None},
        [],
    )
    assert result["status"] == "INVALID_LINKS"


def test_excessive_documentary_links():
    result = audit_documentary_links(
        {"evidence_ids": [], "documentary_links": [{}] * 13},
        [],
    )
    assert result["status"] == "INVALID_LINKS"
