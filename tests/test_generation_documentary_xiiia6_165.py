from legal_generation_165 import audit_documentary_links


def evidence():
    return [
        {"id": "a", "text": "Texto documental literal de prueba."},
        {"id": "b", "text": "Segundo fundamento documental disponible."},
        {"id": "c", "text": ""},
    ]


def test_valid_literal_link():
    output = {
        "evidence_ids": ["a"],
        "documentary_links": [
            {"id": "a", "quote": "Texto documental literal de prueba."}
        ],
    }
    result = audit_documentary_links(output, evidence())
    assert result["status"] == "LITERAL_LINKS_MATCHED"
    assert result["semantic_verified"] is False


def test_missing_textual_link():
    output = {"evidence_ids": ["a"], "documentary_links": []}
    result = audit_documentary_links(output, evidence())
    assert result["missing_textual_links"] == ["a"]


def test_invented_literal_link():
    output = {
        "evidence_ids": ["a"],
        "documentary_links": [
            {"id": "a", "quote": "Fundamento inexistente e inventado."}
        ],
    }
    result = audit_documentary_links(output, evidence())
    assert result["checks"][0]["literal_match"] is False


def test_reference_without_text():
    output = {"evidence_ids": ["c"], "documentary_links": []}
    result = audit_documentary_links(output, evidence())
    assert result["missing_textual_links"] == []
    assert result["semantic_verified"] is False


def test_partial_documentary_coverage():
    output = {
        "evidence_ids": ["a", "b"],
        "documentary_links": [
            {"id": "a", "quote": "Texto documental literal de prueba."}
        ],
    }
    result = audit_documentary_links(output, evidence())
    assert result["missing_textual_links"] == ["b"]


def test_whitespace_normalization():
    output = {
        "evidence_ids": ["a"],
        "documentary_links": [
            {
                "id": "a",
                "quote": "Texto documental" + chr(10) + "literal de prueba."
            }
        ],
    }
    result = audit_documentary_links(output, evidence())
    assert result["checks"][0]["literal_match"] is True


def test_literal_escape_is_not_whitespace():
    output = {
        "evidence_ids": ["a"],
        "documentary_links": [
            {
                "id": "a",
                "quote": r"Texto documental\nliteral de prueba."
            }
        ],
    }
    result = audit_documentary_links(output, evidence())
    assert result["checks"][0]["literal_match"] is False
