from normative_engine_165 import (
    separate_penal_embedded_law_712,
    historical_834_safe_numbers,
)


def test_embedded_law_preserves_original_pages():
    pages = [
        {
            "page": 51,
            "text": (
                "Art. 172.- Derogado.\n"
                "LEY 712 DEL 27 DE JUNIO DEL 1927, G.O. 3872\n"
                "Art. 1.- Texto de otra ley."
            ),
        },
        {
            "page": 52,
            "text": "Art. 3.- Disposicion intercalada.",
        },
        {
            "page": 53,
            "text": (
                "Art. 5.- Otra disposicion.\n"
                "Art. 173.- Texto del Codigo Penal."
            ),
        },
    ]

    scoped = separate_penal_embedded_law_712(pages)

    assert "Art. 172" in scoped[0]["text"]
    assert "Art. 1." not in scoped[0]["text"]
    assert scoped[1]["text"] == ""
    assert scoped[2]["text"].startswith("Art. 173")
    assert "Art. 1." in pages[0]["text"]
    assert [p["page"] for p in scoped] == [51, 52, 53]


def test_embedded_law_without_end_is_not_removed():
    pages = [{
        "page": 1,
        "text": (
            "Art. 172.- Derogado.\n"
            "LEY 712 DEL 27 DE JUNIO DEL 1927\n"
            "Art. 1.- Texto."
        ),
    }]

    assert separate_penal_embedded_law_712(pages) == pages


def test_834_rejects_uncertain_numbers_and_boundaries():
    pages = [{
        "page": 1,
        "text": (
            "Art. 2.- Primero.\n"
            "Art. 3.- Segundo.\n"
            "Art. 4.- Tercero.\n"
            "Art. 7.- OCR inseguro.\n"
            "Art. 94.- OCR inseguro.\n"
            "Art. 79.- Texto.\n"
            "Art. 80.- Texto.\n"
            "Art. 181.- OCR inseguro."
        ),
    }]

    safe = historical_834_safe_numbers(pages)

    assert {"2", "3"} <= safe
    assert not {"4", "7", "94", "181"} & safe


def test_834_direct_retrieval_respects_boundary_control():
    from normative_engine_165 import locate_instrument_article

    pages = [{
        "page": 1,
        "text": (
            "EL CONGRESO NACIONAL\n"
            "En Nombre de la República\n"
            "NUMERO 834\n"
            "HA DADO LA SIGUIENTE LEY\n"
            "Art. 2.- Primer texto.\n"
            "Art. 3.- Segundo texto.\n"
            "Art. 4.- Texto sin limite posterior."
        ),
    }]

    valid = locate_instrument_article(
        pages, "ley", "834", "2"
    )

    uncertain = locate_instrument_article(
        pages, "ley", "834", "4"
    )

    assert valid["status"] == "ARTICLE_CANDIDATE"

    assert uncertain["status"] == (
        "HISTORICAL_BOUNDARY_REVIEW_REQUIRED"
    )

    assert uncertain["candidates"] == []
    assert uncertain["documentary_candidates"]
    assert uncertain["article_verified"] is False
    assert uncertain["review_required"] is True
