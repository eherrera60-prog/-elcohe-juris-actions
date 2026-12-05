
import pytest
import normative_registry_165 as registry


@pytest.mark.parametrize("article", ["8", "9", "10", "11"])
def test_penal_chain(article):
    links = registry.normative_modification_links(
        "74-25", article
    )
    temporal = [
        x for x in links
        if x["relationship"] != "SUBSTANTIVE_AMENDMENT"
    ]
    assert [x["instrument_number"] for x in temporal] == [
        "44-26", "88-26"
    ]


def test_direct_modification():
    links = registry.normative_modification_links(
        "44-26", "31"
    )
    assert links[0]["instrument_number"] == "88-26"
    assert links[0]["article"] == "3"


def test_unrelated_provisions():
    assert registry.normative_modification_links(
        "74-25", "1"
    ) == []
    assert registry.normative_modification_links(
        "2-23", "14"
    ) == []


def test_integrated_retrieval(monkeypatch):
    monkeypatch.setattr(
        registry,
        "_retrieve_normative_context_base",
        lambda q, a: {
            "items": [{
                "instrument_type": "ley",
                "instrument_number": "74-25",
                "article": "8"
            }]
        }
    )

    monkeypatch.setattr(
        registry,
        "retrieve_normative_evidence",
        lambda q, a: {
            "status": "ARTICLE_CANDIDATE",
            "items": [{"text": q}]
        }
    )

    result = registry.retrieve_normative_context(
        "test", {"role": "admin", "sub": "test"}
    )

    assert len(result["related_normative_evidence"]) == 3
    assert result["temporal_review_required"]
    assert not result["modification_search_complete"]
    assert all(
        not x["vigency_verified"]
        for x in result["related_normative_evidence"]
    )
