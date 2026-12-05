
import pytest
import normative_registry_165 as registry

ACTOR = {"role": "admin", "sub": "test"}

@pytest.mark.parametrize(
    "identity,number",
    [
        ("CODIGO_PENAL", "74-25"),
        ("CODIGO_PROCESAL_PENAL", "97-25"),
    ]
)
def test_linked_penal_versions(
    monkeypatch, identity, number
):
    calls = []

    def recover(query, actor):
        calls.append(query)
        return {
            "status": "ARTICLE_CANDIDATE",
            "items": [{
                "article": "1",
                "text": query,
                "vigency_verified": False
            }]
        }

    monkeypatch.setattr(
        registry,
        "retrieve_normative_evidence",
        recover
    )

    result = registry.retrieve_named_normative_evidence(
        {"references": [{
            "instrument_identity": identity,
            "article": "1"
        }]},
        ACTOR
    )

    assert len(calls) == 2
    assert number in calls[0]
    assert len(result["items"]) == 2
    assert result["temporal_selection"][0][
        "status"
    ] == "TEMPORAL_REVIEW_REQUIRED"
    assert all(
        not item["legal_applicability_verified"]
        for item in result["items"]
    )


def test_missing_historical_text(monkeypatch):
    def recover(query, actor):
        if "74-25" in query:
            return {
                "status": "ARTICLE_CANDIDATE",
                "items": [{"article": "1"}]
            }
        return {
            "status": "ARTICLE_NOT_LOCATED",
            "items": []
        }

    monkeypatch.setattr(
        registry,
        "retrieve_normative_evidence",
        recover
    )

    result = registry.retrieve_named_normative_evidence(
        {"references": [{
            "instrument_identity": "CODIGO_PENAL",
            "article": "1"
        }]},
        ACTOR
    )

    assert len(result["items"]) == 1
    assert result["document_recovered"]
    assert result["temporal_selection"][0][
        "unavailable_references"
    ]
    assert not result["temporal_selection"][0][
        "automatic_version_selection"
    ]


def test_non_penal_retrieval_preserved(monkeypatch):
    calls = []

    def recover(query, actor):
        calls.append(query)
        return {
            "status": "ARTICLE_CANDIDATE",
            "items": [{"article": "1384"}]
        }

    monkeypatch.setattr(
        registry,
        "retrieve_normative_evidence",
        recover
    )

    result = registry.retrieve_named_normative_evidence(
        {"references": [{
            "instrument_identity": "CODIGO_CIVIL",
            "article": "1384"
        }]},
        ACTOR
    )

    assert len(calls) == 1
    assert len(result["items"]) == 1
    assert result["status"] == "NAMED_REFERENCES_RECOVERED"
