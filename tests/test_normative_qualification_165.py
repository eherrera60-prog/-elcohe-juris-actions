
import pytest
from normative_assessment_165 import (
    prepare_legal_qualification
)

def evidence(i, kind, status=None, event=None):
    return {
        "evidence_id": i,
        "evidence_type": kind,
        "evidence_status": status or
            "INDEPENDENT_EVIDENCE_REVIEWED",
        "event_date": event,
    }

def qualify(rows):
    return prepare_legal_qualification(
        rows, "2026-12-04"
    )

def test_empty_evidence():
    result = qualify([])
    assert not result["vigency_verified"]
    assert all(
        x["status"] == "INSUFFICIENT_REVIEWED_EVIDENCE"
        for x in result["dimensions"].values()
    )

def test_pending_evidence():
    result = qualify([
        evidence(1, "OFFICIAL_SOURCE",
                 "PENDING_VERIFICATION")
    ])
    assert not result["dimensions"][
        "OFFICIAL_AUTHENTICITY"
    ]["supporting_evidence_ids"]

def test_documentary_sufficiency():
    result = qualify([
        evidence(1, "OFFICIAL_SOURCE"),
        evidence(2, "INSTRUMENT_IDENTITY"),
    ])
    assert result["dimensions"][
        "OFFICIAL_AUTHENTICITY"
    ]["status"] == "READY_FOR_REASONED_LEGAL_REVIEW"
    assert not result["official_source_verified"]

def test_revoked_evidence():
    result = qualify([
        evidence(1, "OFFICIAL_SOURCE",
                 "EVIDENCE_REVOKED")
    ])
    assert not result["dimensions"][
        "OFFICIAL_AUTHENTICITY"
    ]["supporting_evidence_ids"]

def test_future_event():
    result = qualify([
        evidence(1, "ENTRY_INTO_FORCE",
                 event="2027-01-01")
    ])
    assert "ENTRY_INTO_FORCE" in result["dimensions"][
        "FORMAL_VALIDITY"
    ]["missing_reviewed_categories"]

def test_duplicate_evidence():
    with pytest.raises(ValueError):
        qualify([
            evidence(1, "OFFICIAL_SOURCE"),
            evidence(1, "INSTRUMENT_IDENTITY"),
        ])

def test_temporal_alert():
    result = qualify([
        evidence(1, "REPEAL",
                 event="2025-01-01")
    ])
    assert result["temporal_alerts"]
    assert not result["vigency_verified"]

def test_invalid_date():
    result = qualify([
        evidence(1, "ENTRY_INTO_FORCE",
                 event="invalid")
    ])
    assert "ENTRY_INTO_FORCE" in result["dimensions"][
        "FORMAL_VALIDITY"
    ]["missing_reviewed_categories"]

def test_wrong_applicability_date():
    result = qualify([
        evidence(1, "TEMPORAL_APPLICABILITY",
                 event="2025-01-01")
    ])
    assert "TEMPORAL_APPLICABILITY" in result[
        "dimensions"
    ]["TEMPORAL_APPLICABILITY"][
        "missing_reviewed_categories"
    ]

def test_complete_categories_no_certification():
    rows = [
        evidence(1, "OFFICIAL_SOURCE"),
        evidence(2, "INSTRUMENT_IDENTITY"),
        evidence(3, "PROMULGATION",
                 event="2023-01-17"),
        evidence(4, "OFFICIAL_PUBLICATION",
                 event="2023-01-20"),
        evidence(5, "ENTRY_INTO_FORCE",
                 event="2023-01-21"),
        evidence(6, "TEMPORAL_APPLICABILITY",
                 event="2026-12-04"),
    ]
    result = qualify(rows)
    assert all(
        x["status"] == "READY_FOR_REASONED_LEGAL_REVIEW"
        for x in result["dimensions"].values()
    )
    for key in (
        "official_source_verified",
        "instrument_identity_verified",
        "vigency_verified",
        "temporal_applicability_verified",
        "temporal_search_complete",
    ):
        assert result[key] is False
