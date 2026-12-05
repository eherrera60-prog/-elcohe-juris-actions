
import normative_engine_165 as engine


def synthetic_law():
    parts = [
        "Articulo 1.- Objeto.",
        "Articulo 2.- Ambito."
    ]

    for number in range(3, 31):
        parts.append(
            f"Articulo {number}.- Modificacion "
            f"del articulo {number + 100}."
        )
        parts.append(
            f"Articulo {number + 100}.- "
            "Contenido sustitutivo completo."
        )

    parts.extend([
        "Articulo 31.- Entrada en vigencia diferida.",
        "Articulo 32.- Entrada en vigencia."
    ])

    return "\n".join(parts)


def test_complete_substitutive_text():
    evidence = engine.locate_article(
        [{"page": 1, "text": synthetic_law()}],
        "3", instrument_number="44-26"
    )
    assert evidence["status"] == "ARTICLE_CANDIDATE"
    text = evidence["candidates"][0]["text"]
    assert "Contenido sustitutivo completo." in text
    assert "Articulo 103" in text
    assert "Articulo 4.-" not in text


def test_nested_article_not_independent():
    evidence = engine.locate_article(
        [{"page": 1, "text": synthetic_law()}],
        "103", instrument_number="44-26"
    )
    assert evidence["status"] == "ARTICLE_NOT_LOCATED"


def test_ordinary_extraction_preserved():
    evidence = engine.locate_article(
        [{"page": 1, "text": synthetic_law()}],
        "103"
    )
    assert evidence["status"] == "ARTICLE_CANDIDATE"


def test_header_cleanup():
    text = (
        "Texto anterior.\n"
        "CONGRESO NAOlONAL\n"
        "Ley que modifica varias disposiciones\n"
        "PAG. 27\n"
        "Texto posterior."
    )
    cleaned = engine.clean_interleaved_legislative_headers(text)
    assert "CONGRESO" not in cleaned
    assert "PAG. 27" not in cleaned
    assert "Texto anterior." in cleaned
    assert "Texto posterior." in cleaned


def test_incomplete_sequence_requires_review():
    evidence = engine.locate_article(
        [{"page": 1, "text": "Articulo 1.- Objeto."}],
        "1", instrument_number="44-26"
    )
    assert evidence["status"] == "AMENDING_BOUNDARY_REVIEW_REQUIRED"


def test_cross_page_substitutive_text():
    first, second = synthetic_law().split(
        "Contenido sustitutivo completo.", 1
    )
    evidence = engine.locate_article(
        [
            {"page": 1, "text": first},
            {"page": 2, "text":
                "Contenido sustitutivo completo." + second}
        ],
        "3", instrument_number="44-26"
    )
    assert evidence["status"] == "ARTICLE_CANDIDATE"
    candidate = evidence["candidates"][0]
    assert candidate["start_page"] == 1
    assert candidate["end_page"] == 2
    assert "Contenido sustitutivo completo." in candidate["text"]


def test_individual_amendment_without_full_sequence():
    text = (
        "Articulo 3.- Modificacion del articulo 8.\n"
        "Articulo 8.- Texto sustitutivo completo.\n"
        "Articulo 4.- Modificacion del articulo 11.\n"
        "Articulo 11.- Texto sustitutivo siguiente."
    )
    result = engine.locate_article(
        [{"page": 1, "text": text}],
        "3", instrument_number="44-26"
    )
    assert result["status"] == "ARTICLE_CANDIDATE"
    assert "Texto sustitutivo completo." in (
        result["candidates"][0]["text"]
    )


def test_missing_next_boundary_requires_review():
    text = (
        "Articulo 3.- Modificacion del articulo 8.\n"
        "Articulo 8.- Texto sustitutivo.\n"
        "Articulo 5.- Modificacion del articulo 104."
    )
    result = engine.locate_article(
        [{"page": 1, "text": text}],
        "3", instrument_number="44-26"
    )
    assert result["status"] == (
        "AMENDING_BOUNDARY_REVIEW_REQUIRED"
    )
