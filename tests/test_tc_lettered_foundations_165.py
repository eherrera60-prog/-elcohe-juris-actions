
from app import (
    extract_numbered_foundations,
    annotate_foundation_attribution,
)
from foundation_origin_165 import classify_contextual_origin


def sample_pages():
    return [
        {
            "page": 22,
            "text": (
                "II. Consideraciones y fundamentos\n"
                "10. El fondo del presente recurso\n"
                "a. El recurrente alega una violacion.\n"
                "b. Este tribunal considera que procede "
                "examinar la cuestion de fondo.\n"
                "La motivacion continua en la pagina siguiente."
            )
        },
        {
            "page": 23,
            "text": (
                "El razonamiento conserva su continuidad.\n"
                "c. El Tribunal Constitucional estima "
                "que corresponde resolver la controversia.\n"
                "DECIDE:\nPRIMERO: ACOGER el recurso."
            )
        }
    ]


def test_tc_lettered_foundations_and_pages():
    units = extract_numbered_foundations(sample_pages(), "TC")

    assert [u["foundation_number"] for u in units] == [
        "10", "10.a", "10.b", "10.c"
    ]

    assert units[2]["page"] == 22
    assert units[2]["end_page"] == 23
    assert units[3]["page"] == 23
    assert units[3]["end_page"] == 23
    assert "continuidad" in units[2]["text"]
    assert "DECIDE:" not in units[3]["text"]


def test_inline_lettered_boundaries():
    pages = [{
        "page": 22,
        "text": (
            "II. Consideraciones y fundamentos\n"
            "10. El fondo del recurso\n"
            "a. El recurrente alega una violacion. "
            "b. Este tribunal considera procedente el examen. "
            "c. El tribunal estima necesario decidir."
        )
    }]

    units = extract_numbered_foundations(pages, "TC")

    assert [u["foundation_number"] for u in units] == [
        "10", "10.a", "10.b", "10.c"
    ]


def test_nonsequential_literal_is_not_new_foundation():
    pages = [{
        "page": 22,
        "text": (
            "II. Consideraciones y fundamentos\n"
            "10. El fondo del recurso\n"
            "a. Este tribunal examina el caso.\n"
            "d. Enumeracion interna no consecutiva."
        )
    }]

    units = extract_numbered_foundations(pages, "TC")

    assert [u["foundation_number"] for u in units] == [
        "10", "10.a"
    ]


def test_admissibility_literals_are_not_promoted():
    pages = [{
        "page": 20,
        "text": (
            "II. Consideraciones y fundamentos\n"
            "9. Admisibilidad del recurso\n"
            "a. Primer requisito.\n"
            "b. Segundo requisito."
        )
    }]

    units = extract_numbered_foundations(pages, "TC")

    assert len(units) == 1
    assert units[0]["foundation_number"] == "9"


def test_lettered_party_argument_remains_excluded():
    units = extract_numbered_foundations(sample_pages(), "TC")
    units = annotate_foundation_attribution(units, "TC")

    party = classify_contextual_origin(units[1])

    assert party["reasoning_origin"] == "PARTY_ARGUMENT"
    assert party["origin_verified"] is False


def test_literal_does_not_certify_judicial_authorship():
    units = extract_numbered_foundations(sample_pages(), "TC")
    units = annotate_foundation_attribution(units, "TC")

    for unit in units:
        origin = classify_contextual_origin(unit)
        assert origin["origin_verified"] is False
        assert origin["origin_review_required"] is True


def test_scj_numbered_extraction_unchanged():
    pages = [{
        "page": 1,
        "text": (
            "LA SALA, DESPUÉS DE HABER DELIBERADO:\n"
            "1) Esta Sala examina la demanda.\n"
            "2) Esta Sala analiza el recurso.\n"
            "FALLA:"
        )
    }]

    units = extract_numbered_foundations(pages, "SCJ")

    assert [u["foundation_number"] for u in units] == ["1", "2"]



def test_transcribed_external_dispositive_is_excluded():
    unit = {
        "foundation_number": "10.p",
        "text": (
            "p. En este orden, la Sentencia núm. 203 "
            "decidió lo siguiente: PRIMERO: Rechaza el recurso."
        ),
        "attribution": "DECIDING_COURT_SECTION_REVIEW",
    }

    result = classify_contextual_origin(unit)

    assert result["reasoning_origin"] == "LOWER_COURT_QUOTATION"
    assert result["origin_verified"] is False


def test_reported_party_submission_is_excluded():
    unit = {
        "foundation_number": "10.j",
        "text": (
            "j. Como se observa, el recurrente plantea "
            "que se le violó su derecho de defensa."
        ),
        "attribution": "DECIDING_COURT_SECTION_REVIEW",
    }

    result = classify_contextual_origin(unit)

    assert result["reasoning_origin"] == "PARTY_ARGUMENT"
    assert result["origin_verified"] is False


def test_preliminary_issue_is_not_decisional_conclusion():
    unit = {
        "foundation_number": "10.k",
        "text": (
            "k. El referido artículo establece una regla, "
            "por lo que resulta pertinente al caso verificar, "
            "por una parte, si se cumple el requisito. "
            "De ser así, determinar sus consecuencias."
        ),
        "attribution": "DECIDING_COURT_SECTION_REVIEW",
    }

    result = classify_contextual_origin(unit)

    assert "preliminary_issue_delimitation" in (
        result["origin_classification_indicators"]
    )
    assert result["origin_verified"] is False
