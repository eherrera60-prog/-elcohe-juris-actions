
import legal_audit_165 as audit


def test_related_evidence_reaches_catalog(monkeypatch):
    monkeypatch.setattr(
        audit,
        "_build_evidence_catalog_base",
        lambda context: context["normative_evidence"]["items"]
    )

    context = {
        "normative_evidence": {
            "items": [{
                "instrument_number": "74-25",
                "article": "8"
            }],
            "related_normative_evidence": [{
                "relationship": "TEMPORAL_PROVISION",
                "items": [{
                    "instrument_number": "44-26",
                    "article": "31",
                    "vigency_verified": False
                }]
            }, {
                "relationship": "MODIFYING_PROVISION",
                "items": [{
                    "instrument_number": "88-26",
                    "article": "3",
                    "vigency_verified": False
                }]
            }]
        }
    }

    result = audit.build_evidence_catalog(context)

    assert len(result) == 3

    assert [
        x["instrument_number"] for x in result
    ] == ["74-25", "44-26", "88-26"]

    assert all(
        not x["legal_applicability_verified"]
        for x in result[1:]
    )

    assert all(
        not x["relationship_verified"]
        for x in result[1:]
    )

    assert len(
        context["normative_evidence"]["items"]
    ) == 1


def test_empty_related_evidence(monkeypatch):
    monkeypatch.setattr(
        audit,
        "_build_evidence_catalog_base",
        lambda context: context["normative_evidence"]["items"]
    )

    assert audit.build_evidence_catalog({
        "normative_evidence": {
            "items": [],
            "related_normative_evidence": []
        }
    }) == []
