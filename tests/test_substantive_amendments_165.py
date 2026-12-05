
import pytest
from normative_registry_165 import (
    normative_modification_links
)


@pytest.mark.parametrize(
    "affected, modifying",
    [
        ("8", "3"),
        ("11", "4"),
        ("104", "5"),
        ("121", "6")
    ]
)
def test_substantive_amendment(affected, modifying):
    links = normative_modification_links(
        "74-25", affected
    )

    matches = [
        x for x in links
        if x["relationship"] == "SUBSTANTIVE_AMENDMENT"
    ]

    assert len(matches) == 1
    assert matches[0]["instrument_number"] == "44-26"
    assert matches[0]["article"] == modifying
    assert matches[0]["affected_article"] == affected


@pytest.mark.parametrize("article", ["9", "10"])
def test_temporal_only(article):
    links = normative_modification_links(
        "74-25", article
    )

    assert len(links) == 2

    assert all(
        x["relationship"] != "SUBSTANTIVE_AMENDMENT"
        for x in links
    )
