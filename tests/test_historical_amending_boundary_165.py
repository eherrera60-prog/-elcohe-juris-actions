from normative_engine_165 import locate_article


def test_historical_amending_introduction():
    pages = [{
        "page": 1,
        "text": (
            "Art, 1.—Se modifican los Artículos del Código "
            "1 e Proce”\n\ndimiento Civil:\n\n"
            "Art. 1.-Los Jueces de Paz conocen las acciones.\n\n"
            "Art. 2.-Otra disposición."
        )
    }]

    r = locate_article(pages, "1", "845", historical=True)

    assert r["status"] == "ARTICLE_AMBIGUOUS"
    assert r["boundary_review_required"] is True
    assert r["article_recovery_complete"] is False
    assert r["article_verified"] is False
    assert len(r["candidates"]) == 2
    assert r["preferred_candidate"]["boundary_role"] == (
        "AMENDING_INTRODUCTION_CANDIDATE"
    )


def test_unrelated_instrument():
    pages = [{
        "page": 1,
        "text": (
            "Art. 1.-Se modifican los Artículos del Código Civil.\n"
            "Art. 1.-Texto reproducido.\n"
            "Art. 2.-Otra disposición."
        )
    }]

    r = locate_article(pages, "1", "999", historical=True)
    assert "preferred_candidate" not in r
