import asyncio

from scj_query_strategy_165 import (
    bounded_jurisprudence_query,
    build_scj_query_plan,
)


LONG_QUERY = (
    "Explica las excepciones de procedimiento y los medios "
    "de inadmisión en el proceso civil dominicano, conforme "
    "a la Ley 834 de 1978. Distingue su naturaleza jurídica, "
    "clasificación, oportunidad procesal y efectos. Identifica "
    "los artículos aplicables y la jurisprudencia oficial "
    "pertinente. Desarrolla el contenido con enfoque universitario "
    "por competencias e incluye un caso práctico sin revelar "
    "su solución."
)


def test_long_doctrinal_query_preserves_legal_reference():
    assert len(LONG_QUERY) > 240
    result = bounded_jurisprudence_query(LONG_QUERY)
    assert 2 <= len(result) <= 240
    assert "excepciones de procedimiento" in result
    assert "ley 834 de 1978" in result
    assert build_scj_query_plan(result)["queries"]


def test_short_query_remains_unchanged():
    query = "Artículo 1384 del Código Civil"
    assert bounded_jurisprudence_query(query) == query


def test_unknown_long_query_respects_budget():
    query = " ".join(["controversia jurídica"] * 30)
    result = bounded_jurisprudence_query(query)
    assert 2 <= len(result) <= 240
    assert query.startswith(result)


def test_external_rejection_does_not_interrupt_other_court(monkeypatch):
    import app
    import juris_164
    from legal_engine_165 import search_external_jurisprudence

    async def rejected(*args, **kwargs):
        raise ValueError("Consulta fuera de los límites permitidos.")

    async def available(*args, **kwargs):
        return {
            "status": "NO_RESULTS_CONFIRMED",
            "search_executed": True,
            "results": [],
        }

    monkeypatch.setattr(juris_164, "search_scj_candidates", rejected)
    monkeypatch.setattr(app, "_search_tc_candidates", available)

    result = asyncio.run(search_external_jurisprudence(LONG_QUERY))
    assert "QUERY_REJECTED" in str(result)
    assert "NO_RESULTS_CONFIRMED" in str(result)
