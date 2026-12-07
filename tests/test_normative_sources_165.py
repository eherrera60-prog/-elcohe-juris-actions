
import pytest

from normative_engine_165 import (
    allowed_source,
    identify_instrument,
    INSTRUMENT_HEADER
)


@pytest.mark.parametrize("host", [
    "ri.gob.do",
    "www.ri.gob.do",
    "sb.gob.do",
    "www.sb.gob.do",
    "dida.gob.do",
    "www.dida.gob.do",
    "tribunalconstitucional.gob.do",
    "www.tribunalconstitucional.gob.do",
    "www.poderjudicial.gob.do",
])
def test_institutional_hosts(host):
    assert allowed_source(f"https://{host}/document.pdf")


@pytest.mark.parametrize("url", [
    "http://ri.gob.do/document.pdf",
    "https://ri.gob.do.example.com/document.pdf",
    "https://example.com/ri.gob.do/document.pdf",
    "https://ri.gob.do@127.0.0.1/document.pdf",
    "https://ri.gob.do:8080/document.pdf",
    "https://127.0.0.1/document.pdf",
    "https://169.254.169.254/document.pdf",
    "https://ri.gob.do/document.pdf#fragment",
])
def test_reject_unsafe_sources(url):
    assert not allowed_source(url)


@pytest.mark.parametrize("heading", [
    "Ley num. 137-11",
    "Ley Núm. 137-11",
    "LEY NO. 137-11",
    "LEY 137-11",
    "Ley Orgánica No. 137-11",
    "Ley Orgánica núm. 137-11",
    "Ley N.º 137-11",
    "Ley N° 137-11",
    "Ley núm. 137 - 11",
])
def test_legislative_heading_variants(heading):
    result = identify_instrument(
        [{"page": 1, "text": heading}],
        "ley", "137-11"
    )
    assert result["status"] == "INSTRUMENT_CANDIDATE"


@pytest.mark.parametrize("heading", [
    "Conforme a la Ley 137-11",
    "Visto el articulo de la Ley 137-11",
    "La Ley 137-11 dispone",
    "Articulo 137-11",
])
def test_reject_incidental_references(heading):
    assert not INSTRUMENT_HEADER.search(heading)


def test_wrong_number():
    result = identify_instrument(
        [{"page": 1, "text": "Ley No. 145-11"}],
        "ley", "137-11"
    )
    assert result["status"] == "INSTRUMENT_NOT_LOCATED"


def test_ambiguous_identity():
    result = identify_instrument(
        [
            {"page": 1, "text": "Ley No. 137-11"},
            {"page": 2, "text": "Ley No. 137-11"}
        ],
        "ley", "137-11"
    )
    assert result["status"] == "INSTRUMENT_AMBIGUOUS"
