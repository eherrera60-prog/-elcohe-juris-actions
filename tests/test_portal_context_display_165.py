from web_client_165 import render_context


def test_context_display_role_and_escaping():
    result = {"query": "<script>bad</script>", "mode": "PROFESIONAL",
              "knowledge": {"count": 1, "items": [{"content": "PRIVATE_MASTER"}]},
              "normative_evidence": {"status": "ARTICLE_CANDIDATE", "items": [{"article": "1", "text": "OCR <img>", "article_verified": False}]},
              "jurisprudential_evidence": {"external_search": {"searches": [{"court": "SCJ", "status": "TIMEOUT"}]}},
              "legal_audit": {"evidence_count": 2}}
    ordinary = render_context(result, {"role": "user"})
    assert "PRIVATE_MASTER" not in ordinary
    assert "<script>" not in ordinary and "<img>" not in ordinary
    assert "&lt;img&gt;" in ordinary
    assert "Artículo verificado: No" in ordinary
    assert "tiempo de espera agotado" in ordinary.lower()
    assert "No se ha ejecutado generación" in ordinary
    assert "PRIVATE_MASTER" in render_context(result, {"role": "admin"})
