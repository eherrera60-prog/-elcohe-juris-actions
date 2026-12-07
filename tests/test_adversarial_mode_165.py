
from legal_engine_165 import MODES, normalize_mode

def test_adversarial_mode_available():
    assert normalize_mode("ADVERSARIAL") == "ADVERSARIAL"

def test_previous_modes_preserved():
    assert {
        "PROFESIONAL", "DOCENTE",
        "INVESTIGACION", "REVISION"
    }.issubset(MODES)

def test_adversarial_instructions():
    mode = MODES["ADVERSARIAL"]
    text = " ".join(mode["instructions"]).lower()
    for term in (
        "contraparte", "tribunal", "prueba",
        "jurisprudencial", "confidenciales",
        "correcciones", "verificacion"
    ):
        assert term in text

def test_adversarial_no_fabrication():
    text = " ".join(
        MODES["ADVERSARIAL"]["instructions"]
    ).lower()
    assert "no inventar" in text
    assert "revision profesional" in text
