
from datetime import date

EVIDENCE_TYPES = {
    "OFFICIAL_SOURCE",
    "INSTRUMENT_IDENTITY",
    "PROMULGATION",
    "OFFICIAL_PUBLICATION",
    "ENTRY_INTO_FORCE",
    "AMENDMENT",
    "REPEAL",
    "TRANSITIONAL_PROVISION",
    "TEMPORAL_APPLICABILITY",
}

def assess_normative_evidence(evidence, as_of=None):
    if not isinstance(evidence, list):
        raise ValueError("INVALID_EVIDENCE")

    if as_of is None:
        as_of = date.today()
    elif isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)

    if type(as_of) is not date:
        raise ValueError("INVALID_ASSESSMENT_DATE")

    grouped = {
        kind: [] for kind in sorted(EVIDENCE_TYPES)
    }

    pending = []
    reviewed = []
    excluded = []
    temporal = []

    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError("INVALID_EVIDENCE_ITEM")

        evidence_id = item.get("evidence_id")
        kind = item.get("evidence_type")
        status = item.get("evidence_status")

        if kind not in EVIDENCE_TYPES:
            excluded.append(evidence_id)
            continue

        if status not in {
            "PENDING_VERIFICATION",
            "INDEPENDENT_EVIDENCE_REVIEWED"
        }:
            excluded.append(evidence_id)
            continue

        grouped[kind].append(evidence_id)

        if status == "PENDING_VERIFICATION":
            pending.append(evidence_id)
        else:
            reviewed.append(evidence_id)

        if kind in {
            "ENTRY_INTO_FORCE",
            "AMENDMENT",
            "REPEAL",
            "TRANSITIONAL_PROVISION",
            "TEMPORAL_APPLICABILITY"
        }:
            event = item.get("event_date")
            relation = "DATE_UNDETERMINED"

            if event:
                try:
                    event_date = date.fromisoformat(event)
                    relation = (
                        "ON_OR_BEFORE_REFERENCE_DATE"
                        if event_date <= as_of
                        else "AFTER_REFERENCE_DATE"
                    )
                except (ValueError, TypeError):
                    relation = "INVALID_EVENT_DATE"

            temporal.append({
                "evidence_id": evidence_id,
                "evidence_type": kind,
                "event_date": event,
                "date_relation": relation,
                "legal_effect_verified": False,
            })

    missing = [
        kind for kind in (
            "OFFICIAL_SOURCE",
            "INSTRUMENT_IDENTITY",
            "PROMULGATION",
            "OFFICIAL_PUBLICATION",
            "ENTRY_INTO_FORCE",
        )
        if not grouped[kind]
    ]

    return {
        "status": "NORMATIVE_ASSESSMENT_PREPARED",
        "assessment_date": as_of.isoformat(),
        "evidence_by_type": grouped,
        "pending_evidence_ids": pending,
        "independently_reviewed_evidence_ids": reviewed,
        "excluded_evidence_ids": excluded,
        "missing_evidence_categories": missing,
        "temporal_indicators": temporal,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "vigency_status": "VIGENCY_UNDETERMINED",
        "temporal_applicability_verified": False,
        "temporal_search_complete": False,
        "review_required": True,
        "notice": (
            "La existencia o revision independiente de "
            "evidencias no acredita por si sola autenticidad, "
            "vigencia ni aplicabilidad temporal."
        ),
    }


QUALIFICATION_REQUIREMENTS = {
    "OFFICIAL_AUTHENTICITY": {
        "OFFICIAL_SOURCE",
        "INSTRUMENT_IDENTITY",
    },
    "FORMAL_VALIDITY": {
        "INSTRUMENT_IDENTITY",
        "PROMULGATION",
        "OFFICIAL_PUBLICATION",
        "ENTRY_INTO_FORCE",
    },
    "TEMPORAL_APPLICABILITY": {
        "OFFICIAL_SOURCE",
        "INSTRUMENT_IDENTITY",
        "PROMULGATION",
        "OFFICIAL_PUBLICATION",
        "ENTRY_INTO_FORCE",
        "TEMPORAL_APPLICABILITY",
    },
}


def prepare_legal_qualification(evidence, as_of=None):
    assessment = assess_normative_evidence(
        evidence, as_of
    )

    reference_date = date.fromisoformat(
        assessment["assessment_date"]
    )

    reviewed = {}
    seen = set()

    for item in evidence:
        evidence_id = item.get("evidence_id")

        if type(evidence_id) is not int or evidence_id < 1:
            raise ValueError("INVALID_EVIDENCE_ID")

        if evidence_id in seen:
            raise ValueError("DUPLICATE_EVIDENCE_ID")

        seen.add(evidence_id)

        if item.get("evidence_status") != (
            "INDEPENDENT_EVIDENCE_REVIEWED"
        ):
            continue

        kind = item.get("evidence_type")

        if kind not in EVIDENCE_TYPES:
            continue

        if kind in {
            "PROMULGATION",
            "OFFICIAL_PUBLICATION",
            "ENTRY_INTO_FORCE",
            "TEMPORAL_APPLICABILITY"
        }:
            try:
                event = date.fromisoformat(
                    item.get("event_date")
                )
            except (TypeError, ValueError):
                continue

            if event > reference_date:
                continue

            if (
                kind == "TEMPORAL_APPLICABILITY"
                and event != reference_date
            ):
                continue

        reviewed.setdefault(kind, []).append(
            evidence_id
        )

    dimensions = {}

    for dimension, required in (
        QUALIFICATION_REQUIREMENTS.items()
    ):
        missing = sorted(
            required.difference(reviewed)
        )

        supporting = sorted(
            evidence_id
            for kind in required
            for evidence_id in reviewed.get(kind, [])
        )

        dimensions[dimension] = {
            "status": (
                "INSUFFICIENT_REVIEWED_EVIDENCE"
                if missing else
                "READY_FOR_REASONED_LEGAL_REVIEW"
            ),
            "supporting_evidence_ids": supporting,
            "missing_reviewed_categories": missing,
            "legal_conclusion_verified": False,
        }

    temporal_alerts = [
        item for item in assessment["temporal_indicators"]
        if item["evidence_type"] in {
            "AMENDMENT",
            "REPEAL",
            "TRANSITIONAL_PROVISION"
        }
    ]

    return {
        "status": "LEGAL_QUALIFICATION_PREPARED",
        "reference_date": reference_date.isoformat(),
        "dimensions": dimensions,
        "temporal_alerts": temporal_alerts,
        "reasoned_decision_required": True,
        "independent_confirmation_required": True,
        "temporal_search_complete": False,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "temporal_applicability_verified": False,
        "review_required": True,
        "notice": (
            "La suficiencia de categorias documentales "
            "no equivale a suficiencia juridica. "
            "Se requiere una decision motivada y "
            "comprobacion independiente."
        ),
    }
