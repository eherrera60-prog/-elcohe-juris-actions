from app import strip_running_furniture
from document_continuity_165 import (
    identify_page_continuities,
    merge_verified_page_continuities,
)


def test_tc_complete_footer():
    raw = (
        "TRIBUNAL CONSTITUCIONAL\n"
        "Expediente núm. TC-04-2023-0274, relativo al recurso\n"
        "el señor recurrente contra la Sentencia núm. 557\n"
        "veintitrés (23) de mayo de dos mil dieciocho (2018).\n"
        "Página 19 de 34\n"
        "desde su notificación todos los días del calendario.\n"
        "9.4 El tribunal considera la Sentencia núm. 557."
    )
    result = strip_running_furniture(raw)
    assert "Expediente" not in result
    assert "el señor recurrente" not in result
    assert "Página 19" not in result
    assert "desde su notificación" in result
    assert "9.4 El tribunal considera la Sentencia núm. 557." in result


def test_nonconsecutive_pages():
    assert identify_page_continuities([
        {"page": 5, "text": "Los elementos de la"},
        {"page": 8, "text": "responsabilidad civil."},
    ]) == []


def test_independent_foundations():
    for beginning in (
        "Considerando, que procede decidir.",
        "9.4 El tribunal considera.",
        "El recurrente sostiene.",
    ):
        assert identify_page_continuities([
            {"page": 5, "text": "Los elementos de la"},
            {"page": 6, "text": beginning},
        ]) == []


def test_historical_continuity():
    units = [
        {
            "page": 5,
            "section": "DECIDING_COURT",
            "historical_unnumbered": True,
            "text": "Los elementos de la",
        },
        {
            "page": 6,
            "section": "DECIDING_COURT",
            "historical_unnumbered": True,
            "text": "responsabilidad civil.",
        },
    ]
    original = [dict(unit) for unit in units]
    result = merge_verified_page_continuities(units)

    assert len(result) == 1
    assert result[0]["page"] == 5
    assert result[0]["end_page"] == 6
    assert result[0]["review_required"] is True
    assert units == original
