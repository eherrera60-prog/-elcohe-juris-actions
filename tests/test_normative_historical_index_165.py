from normative_engine_165 import (
    documentary_article_headings,
    locate_instrument_article,
)
from normative_registry_165 import (
    build_normative_article_index,
)


def test_historical_discovery_matches_locator():
    pages = [{
        "page": 1,
        "text": (
            "EL CONGRESO NACIONAL\n"
            "En Nombre de la República\n"
            "NUMERO 834\n"
            "HA DADO LA SIGUIENTE LEY\n"
            "¿ Art, 2.—Texto sintetico.\n"
            "Art. 3.—Segundo texto.\n"
            "Art, 4.—Tercer texto."
        )
    }]

    items = build_normative_article_index(
        pages, "ley", "834"
    )

    assert {item["article"] for item in items} == {
        "2", "3"
    }


def test_damaged_digits_are_not_reconstructed():
    text = (
        "Art, |—Texto deteriorado.\n"
        "Art, $45.—Texto deteriorado.\n"
        "Art. 12,3.—Numeracion dudosa.\n"
        "Art. 13.—Texto reconocible."
    )

    headings = documentary_article_headings(
        text, historical=True
    )

    assert [h.group(1) for h in headings] == ["13"]


def amending_pages():
    return [{
        "page": 1,
        "text": (
            "Ley No. 845, que modifica disposiciones\n"
            "Art, 1.—Se modifican los Artículos "
            "del Código de Procedimiento Civil.\n"
            "Art. 1.—Texto modificado.\n"
            "Art. 150.—Otra disposición modificada.\n"
            "Art. 2.—Se agrega un párrafo.\n"
            "Art. 3.—Se modifica una disposición."
        )
    }]


def test_845_distinguishes_amending_article():
    result = locate_instrument_article(
        amending_pages(), "ley", "845", "1"
    )

    assert result["status"] == "ARTICLE_CANDIDATE"

    text = result["candidates"][0]["text"]

    assert text.startswith(
        "Art, 1.—Se modifican"
    )
    assert "Art. 150." in text
    assert "Art. 2." not in text
    assert result["article_verified"] is False


def test_845_embedded_article_not_indexed():
    items = build_normative_article_index(
        amending_pages(), "ley", "845"
    )

    assert {item["article"] for item in items} == {
        "1", "2"
    }


def test_845_missing_boundary_requires_review():
    result = locate_instrument_article(
        amending_pages(), "ley", "845", "3"
    )

    assert result["status"] == (
        "AMENDING_BOUNDARY_REVIEW_REQUIRED"
    )
