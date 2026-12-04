
import json
from pathlib import Path

import pytest

import normative_engine_165 as e
import normative_registry_165 as r


@pytest.mark.parametrize("text",[
    "artículo 38 de esta ley",
    "Artículo 38 del Código Civil",
    "artículo 38 en materia civil",
    "artículo 38 que establece",
    "artículo 38 citado anteriormente"
])
def test_internal_reference(text):
    assert e.ARTICLE_HEADER.search(text) is None


@pytest.mark.parametrize("text",[
    "Artículo 38.- Fallo de casación",
    "Artículo 38. Fallo de casación",
    "Artículo 38: Fallo de casación",
    "Artículo 38-A.- Disposición especial",
    "Art. 38. Disposición especial"
])
def test_real_heading(text):
    assert e.ARTICLE_HEADER.search(text)


def test_reference_does_not_split_article():
    pages = [{
        "page":1,
        "text":"Ley núm. 999-26\n"
               "Artículo 37.- Primera disposición.\n"
               "Conforme al\n"
               "artículo 38 de esta ley.\n"
               "Artículo 38.- Segunda disposición.\n"
               "Contenido de la disposición."
    }]

    result = e.locate_instrument_article(
        pages,"ley","999-26","38"
    )

    assert result["status"] == "ARTICLE_CANDIDATE"
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["text"].startswith(
        "Artículo 38.-"
    )

    previous = e.locate_instrument_article(
        pages,"ley","999-26","37"
    )

    assert "artículo 38 de esta ley" in (
        previous["candidates"][0]["text"]
    )


def test_mixed_unrecognized_instrument():
    result = r.parse_multiple_normative_references(
        "Artículo 1382 del Código Civil y "
        "artículo 14 de la Ley 2-23"
    )

    assert result["references"] == []


def test_unsupported_range():
    result = r.parse_multiple_normative_references(
        "Artículos 14 al 27 de la Ley 2-23"
    )

    assert result["references"] == []


def test_real_law_cached():
    sha = (
        "02561227a778fa3a0c58e9c78a9d91859"
        "00a857efa48576516f2d5fc91991c37"
    )

    cache = (
        Path.home()/".elcohe"/"normative"/
        f"{sha}.json"
    )

    if not cache.exists():
        pytest.skip("Documento local no disponible")

    data = json.loads(cache.read_text())

    pages = e.prepare_normative_pages(data["pages"])
    body = e.separate_legislative_closure(
        pages
    )["body_pages"]

    for article in ["14","27","38"]:
        result = e.locate_instrument_article(
            body,"ley","2-23",article
        )

        assert result["status"] == "ARTICLE_CANDIDATE"

        if article == "38":
            item = result["candidates"][0]
            assert item["start_page"] == 25
            assert item["end_page"] == 27
            assert "sentencia directa" in item["text"]

    indexed = r.build_normative_article_index(
        pages,"ley","2-23"
    )

    assert any(
        item["article"] == "38"
        for item in indexed
    )
