import asyncio

from normative_engine_165 import (
    locate_article,
    locate_named_document_article,
)
from public_normative_bridge_165 import recover_public_articles


def test_documentary_completeness():
    for length in (20, 13000):
        item = locate_article(
            [{"page": 1, "text": "Art. 1.- " + "a" * length}],
            "1"
        )["candidates"][0]

        assert item["article_recovery_complete"] is False
        assert item["technical_truncation"] == (length > 12000)


def test_penal_173_following_section_boundary():
    pages = [{
        "page": 1,
        "text": (
            "CODIGO PENAL\n"
            "Art. 173.- Texto del mismo delito.\n"
            "PÁRRAFO II: CONCUSIONES COMETIDAS POR LOS \n"
            "FUNCIONARIOS PÚBLICOS\n"
            "Art. 174.- Texto siguiente."
        )
    }]

    identity = {
        "instrument_number": "CODIGO_PENAL",
        "candidates": [{"page": 1, "offset": 0}]
    }

    result = locate_named_document_article(
        pages, identity, "173"
    )

    item = result["candidates"][0]

    assert item["section_boundary_detected"] is True
    assert item["text"] == "Art. 173.- Texto del mismo delito."
    assert "FUNCIONARIOS" in item["following_section_heading"]


def test_explicit_historical_public_recovery():
    diagnostics = []

    items = asyncio.run(recover_public_articles(
        "Articulo 172 del Codigo Penal historico",
        diagnostics
    ))

    assert items == []
    assert diagnostics[0]["status"] == (
        "EXPLICIT_HISTORICAL_EDITION_SELECTED"
    )
    assert diagnostics[0]["vigency_verified"] is False
