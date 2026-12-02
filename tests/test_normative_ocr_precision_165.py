import normative_engine_165 as engine


def test_internal_reference_does_not_end_instrument():
    pages = [
        {
            "page": 1,
            "text": "Ley núm. 2-23"
        },
        {
            "page": 49,
            "text": (
                "Artículo 93.- Régimen transitorio.\n"
                "Ley núm. 3726, del 29 de diciembre de 1953.\n"
                "Continúa la disposición."
            )
        },
        {
            "page": 50,
            "text": (
                "Artículo 94.- Derogaciones.\n"
                "Esta ley deroga las siguientes leyes:\n"
                "Artículo 95.- Entrada en vigencia."
            )
        }
    ]

    for number in ("93", "94", "95"):
        result = engine.locate_instrument_article(
            pages, "ley", "2-23", number
        )
        assert result["status"] == "ARTICLE_CANDIDATE"
        assert not result["article_verified"]


def test_explicit_repeal_formula():
    result = engine.detect_temporal_indicators([
        {
            "page": 50,
            "text": "Esta ley deroga las siguientes leyes:"
        }
    ])

    assert result[0]["type"] == "POSSIBLE_EXPRESS_REPEAL"
    assert not result[0]["legal_effect_verified"]


def test_original_text_preserved():
    original = (
        "CONGRESO NACIONAL\n"
        "ASUNTO: Ley sobre recurso de casación.\n"
        "PÁG. 50\n"
        "Artículo 94.- Derogaciones."
    )

    result = engine.prepare_normative_pages([
        {"page": 50, "text": original}
    ])[0]

    assert result["raw_text"] == original
    assert result["text"] == "Artículo 94.- Derogaciones."


def test_entry_into_force_formula():
    result = engine.detect_temporal_indicators([
        {
            "page": 50,
            "text": "Esta ley entra en vigencia."
        }
    ])

    assert result[0]["type"] == "POSSIBLE_ENTRY_INTO_FORCE"
