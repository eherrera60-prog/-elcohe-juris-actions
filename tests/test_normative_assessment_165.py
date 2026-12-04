
import pytest
from normative_assessment_165 import assess_normative_evidence

def evidence(kind, status="PENDING_VERIFICATION", **kwargs):
    return {
        "evidence_id": 1,
        "evidence_type": kind,
        "evidence_status": status,
        **kwargs,
    }

def test_empty_evidence():
    result = assess_normative_evidence([], "2026-12-04")
    assert len(result["missing_evidence_categories"]) == 5
    assert result["vigency_status"] == "VIGENCY_UNDETERMINED"

def test_pending_source():
    result = assess_normative_evidence([
        evidence("OFFICIAL_SOURCE")
    ])
    assert result["pending_evidence_ids"] == [1]
    assert not result["official_source_verified"]

def test_independent_review_is_not_certification():
    result = assess_normative_evidence([
        evidence(
            "OFFICIAL_SOURCE",
            "INDEPENDENT_EVIDENCE_REVIEWED"
        )
    ])
    assert result["independently_reviewed_evidence_ids"] == [1]
    assert not result["official_source_verified"]

def test_revoked_excluded():
    result = assess_normative_evidence([
        evidence("REPEAL", "EVIDENCE_REVOKED")
    ])
    assert result["excluded_evidence_ids"] == [1]
    assert result["temporal_indicators"] == []

@pytest.mark.parametrize("event,expected", [
    ("2023-01-17", "ON_OR_BEFORE_REFERENCE_DATE"),
    ("2027-01-01", "AFTER_REFERENCE_DATE"),
    (None, "DATE_UNDETERMINED"),
    ("invalid", "INVALID_EVENT_DATE"),
])
def test_temporal_relation(event, expected):
    result = assess_normative_evidence([
        evidence("ENTRY_INTO_FORCE", event_date=event)
    ], "2026-12-04")
    indicator = result["temporal_indicators"][0]
    assert indicator["date_relation"] == expected
    assert not indicator["legal_effect_verified"]
    assert not result["vigency_verified"]

def test_repeal_does_not_establish_legal_effect():
    result = assess_normative_evidence([
        evidence(
            "REPEAL",
            "INDEPENDENT_EVIDENCE_REVIEWED",
            event_date="2025-01-01"
        )
    ], "2026-12-04")
    assert result["vigency_status"] == "VIGENCY_UNDETERMINED"

def test_complete_categories_are_not_certification():
    result = assess_normative_evidence([
        evidence(kind, "INDEPENDENT_EVIDENCE_REVIEWED")
        for kind in (
            "OFFICIAL_SOURCE",
            "INSTRUMENT_IDENTITY",
            "PROMULGATION",
            "OFFICIAL_PUBLICATION",
            "ENTRY_INTO_FORCE"
        )
    ])
    assert result["missing_evidence_categories"] == []
    assert not result["official_source_verified"]
    assert not result["instrument_identity_verified"]
    assert not result["vigency_verified"]
    assert not result["temporal_search_complete"]

def test_invalid_reference_date():
    with pytest.raises(ValueError):
        assess_normative_evidence([], "invalid")
