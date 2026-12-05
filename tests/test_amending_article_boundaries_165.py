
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


def test_real_terminal_article_31():
    text = (
        "Articulo 30.- Entrada en vigencia.\n"
        "Texto de vigencia general.\n"
        "Articulo 31. Entrada en vigencia diferida.\n"
        "Los articulos 8, 9, 10 y 11.\n"
        "CONGRESO NAOlONAL\n"
        "Ley que modifica varias disposiciones\n"
        "PAG. 27\n"
        "Continuacion del texto normativo."
    )

    evidence = engine.locate_article(
        [{"page": 26, "text": text}],
        "31", instrument_number="44-26"
    )

    assert evidence["status"] == "ARTICLE_CANDIDATE"

    passage = evidence["candidates"][0]["text"]

    assert "Continuacion del texto normativo." in passage
    assert "CONGRESO" not in passage


def test_real_ocr_header_variants():
    for heading in (
        "CONGRE NACIONAL",
        "CONGRESO NAOlONAL",
        "CONGRESO NACIONAL"
    ):
        passage = (
            "Texto anterior.\n" + heading + "\n"
            "Ley que modifica varias disposiciones\n"
            "PAG, 13\n"
            "Texto posterior."
        )

        cleaned = engine.clean_interleaved_legislative_headers(
            passage
        )

        assert heading not in cleaned
        assert "Texto anterior." in cleaned
        assert "Texto posterior." in cleaned


def test_real_joined_amendment_heading():
    text = (
        "Articulo 9.- Modificacióndel articulo 124.\n"
        "Articulo 124.- Texto sustitutivo.\n"
        "Articulo 10.- Modificacion del articulo 141."
    )

    evidence = engine.locate_article(
        [{"page": 1, "text": text}],
        "9", instrument_number="44-26"
    )

    assert evidence["status"] == "ARTICLE_CANDIDATE"
    assert "Texto sustitutivo." in (
        evidence["candidates"][0]["text"]
    )


def test_documented_amendment_mapping():
    from normative_registry_165 import (
        SUBSTANTIVE_AMENDMENTS_44_26
    )

    expected = {'8': '3', '11': '4', '104': '5', '121': '6', '122': '7', '123': '8', '124': '9', '141': '10', '142': '11', '144': '12', '170': '13', '173': '14', '176': '15', '177': '16', '192': '17', '207': '18', '208': '19', '209': '20', '214': '22', '215': '23', '238': '24', '248': '25', '269': '26', '303': '27', '310': '28', '354': '29'}

    for article, amendment in expected.items():
        assert (
            SUBSTANTIVE_AMENDMENTS_44_26[article]
            == amendment
        )


def test_real_article_21_ocr():
    text = (
        "Articulo 21.“ Modificacion del articulo 211.\n"
        "Articulo 211.- Texto sustitutivo completo.\n"
        "Articulo 22.- Modificacion del articulo 214."
    )
    evidence = engine.locate_article(
        [{"page": 21, "text": text}],
        "21", instrument_number="44-26"
    )
    assert evidence["status"] == "ARTICLE_CANDIDATE"
    passage = evidence["candidates"][0]["text"]
    assert "Articulo 21.“" in passage
    assert "Texto sustitutivo completo." in passage


def test_final_amendment_mapping():
    from normative_registry_165 import (
        SUBSTANTIVE_AMENDMENTS_44_26
    )
    assert SUBSTANTIVE_AMENDMENTS_44_26["211"] == "21"
    assert len(SUBSTANTIVE_AMENDMENTS_44_26) == 27


def test_residual_real_header():
    text = (
        "Texto anterior.\n"
        "CONGRE NAC ONAL\n"
        "Ley que modifica varias disposiciones de la Ley\n"
        "Organica que instituye el Codigo Penal\n"
        "Republica Dominicana num. 74-25, del 3 de agosto de\n"
        "2025.                    PAG, 22\n"
        "Texto posterior."
    )
    cleaned = engine.clean_interleaved_legislative_headers(text)
    assert "PAG," not in cleaned
    assert "CONGRE" not in cleaned
    assert "Texto anterior." in cleaned
    assert "Texto posterior." in cleaned
