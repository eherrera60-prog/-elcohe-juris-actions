import normative_engine_165 as engine


def test_legislative_closure_separated():
    pages = [
        {
            "page": 50,
            "text": (
                "Artículo 95.- Entrada en vigencia.\n"
                "Esta ley entra en vigencia.\n"
                "Dada en la Sala de Sesiones del Senado,"
                " Palacio del Congreso Nacional."
            )
        },
        {
            "page": 51,
            "text": "PROMULGO la presente Ley."
        }
    ]

    result = engine.separate_legislative_closure(pages)

    assert result["closure_candidate_detected"]
    assert "Dada en" not in result["body_pages"][0]["text"]
    assert "PROMULGO" in result["closure_pages"][1]["text"]
    assert "Dada en" in pages[0]["text"]


def test_document_without_closure_preserved():
    pages = [
        {"page": 1, "text": "Artículo 1.- Objeto."}
    ]

    result = engine.separate_legislative_closure(pages)

    assert not result["closure_candidate_detected"]
    assert result["body_pages"] == pages
    assert result["closure_pages"] == []


def test_inline_reference_not_removed():
    pages = [{
        "page": 1,
        "text": (
            "Artículo 1.- Referencia a una ley "
            "Dada en la Sala de Sesiones del Senado."
        )
    }]

    result = engine.separate_legislative_closure(pages)

    assert not result["closure_candidate_detected"]
