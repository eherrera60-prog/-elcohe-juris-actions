
from normative_engine_165 import (
    locate_instrument_article,
    locate_named_document_article,
)


def test_labor_code_preserves_constitutive_law():
    pages = [{
        "page": 1,
        "text": (
            "CODIGO DE TRABAJO\n"
            "Ley No. 16-92\n"
            "Principios fundamentales\n"
            "Articulo 1. Contrato de trabajo.\n"
            "Articulo 2. Definiciones."
        )
    }]

    result = locate_instrument_article(
        pages, "instrumento", "CODIGO_TRABAJO", "1"
    )

    assert result["status"] == "ARTICLE_CANDIDATE"
    assert result["article_verified"] is False


def test_internal_reference_does_not_end_code():
    pages = [{
        "page": 1,
        "text": (
            "CODIGO PENAL\n"
            "Ley No. 24-97 modifica disposiciones.\n"
            "Articulo 1. Clasificacion.\n"
            "Articulo 2. Aplicacion."
        )
    }]

    result = locate_instrument_article(
        pages, "instrumento", "CODIGO_PENAL", "1"
    )

    assert result["status"] == "ARTICLE_CANDIDATE"
    assert result["vigency_verified"] is False


def test_separate_instrument_remains_boundary():
    pages = [{
        "page": 1,
        "text": (
            "CODIGO CIVIL\n"
            "Articulo 1. Disposicion inicial.\n"
            "Ley No. 99-99\n"
            "Articulo 2. Otro instrumento."
        )
    }]

    identity = {
        "instrument_number": "CODIGO_CIVIL",
        "candidates": [{"page": 1, "offset": 0}]
    }

    result = locate_named_document_article(
        pages, identity, "2"
    )

    assert result["status"] == "ARTICLE_NOT_LOCATED"
