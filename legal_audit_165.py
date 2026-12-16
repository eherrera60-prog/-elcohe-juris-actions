
"""Auditoria documental conservadora de afirmaciones juridicas."""

import hashlib
import json
import unicodedata


def normalize_text(value):
    return " ".join(
        unicodedata.normalize("NFKC",str(value)).casefold().split()
    )


def evidence_identifier(kind, record):
    if kind == "KNOWLEDGE":
        fields = (
            "id", "name", "version", "sha256",
            "position", "content", "text"
        )

    elif kind == "NORMATIVE":
        fields = (
            "instrument_type", "instrument_number",
            "version", "document_sha256",
            "article", "start_page", "end_page",
            "text", "candidate_text", "article_text",
            "reviewed_sha256", "truncated"
        )

    elif kind == "PUBLIC_NORMATIVE":
        fields = ("id", "instrument_type", "instrument_number", "title",
                  "article", "sha256", "source_url", "start_page", "end_page", "text")

    elif kind == "NORMATIVE_PAGE":
        fields = ("instrument_type", "instrument_number", "version_id",
                  "document_sha256", "page", "text", "text_truncated")

    elif kind == "JURISPRUDENCE":
        fields = (
            "court", "decision_number", "sha256",
            "page", "end_page", "foundation_number",
            "text", "truncated"
        )

    else:
        raise ValueError("Tipo de evidencia desconocido.")

    identity = {
        key: record[key]
        for key in fields
        if key in record
    }

    data = json.dumps(
        [kind, identity],
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )

    return kind + "-" + hashlib.sha256(
        data.encode("utf-8")
    ).hexdigest()


def _build_evidence_catalog_base(context):
    catalog = {}

    def add(kind,record,permissions):
        identifier = evidence_identifier(kind,record)

        catalog[identifier] = {
            "evidence_id":identifier,
            "kind":kind,
            "record":record,
            "permissions":permissions,
            "legal_conclusion_verified":False,
            "review_required":True
        }

    for item in context.get("knowledge",{}).get("items",[]):
        add("KNOWLEDGE",item,{
            "internal_reference":True,
            "official_authority":False
        })

    for item in context.get(
        "normative_evidence",{}
    ).get("items",[]):
        add("NORMATIVE",item,{
            "documentary_reference":True,
            "article_verified":
                item.get("article_verified") is True,
            "official_source_verified":
                item.get("official_source_verified") is True,
            "vigency_verified":
                item.get("vigency_verified") is True,
            "legal_applicability_verified":
                item.get("legal_applicability_verified") is True
        })

    for page in context.get("normative_evidence", {}).get("page_candidates", []):
        add("NORMATIVE_PAGE", page, {
            "documentary_reference": True,
            "article_verified": False,
            "official_source_verified": False,
            "vigency_verified": False,
            "legal_applicability_verified": False
        })

    for item in context.get("public_document_extracts", []):
        if (item.get("reference_kind") == "PUBLIC_DOCUMENT_EXTRACT"
                and item.get("id") and item.get("sha256") and item.get("text")):
            add("PUBLIC_NORMATIVE", item, {
                "documentary_reference": True, "article_verified": False,
                "official_source_verified": False, "vigency_verified": False,
                "legal_applicability_verified": False})

    jurisprudence = context.get("jurisprudential_evidence",{})

    decisions = (
        jurisprudence.get("items",[])
        + jurisprudence.get("verified_external_documents",[])
    )

    for decision in decisions:
        payload = decision.get("foundation_evidence",{})

        verified = (
            decision.get("official_document_verified") is True
            and payload.get("official_document_verified") is True
            and payload.get("identity_status") == "VERIFIED_IDENTITY"
            and bool(decision.get("sha256"))
            and decision.get("sha256") == payload.get("sha256_pdf")
        )

        if not verified:
            continue

        for passage in payload.get("foundations",[]):
            if passage.get("status") != "VERIFIED_PASSAGE":
                continue

            own_candidate = (
                passage.get("reasoning_origin")
                    == "POSSIBLE_DECIDING_COURT_REASONING"
                and passage.get("passage_truncated") is False
                and "mixed_source_review_required" not in
                    passage.get("origin_classification_indicators",[])
            )

            add("JURISPRUDENCE",{
                "court":decision.get("court"),
                "decision_number":decision.get("decision_number"),
                "source_url":decision.get("source_url"),
                "sha256":decision.get("sha256"),
                "page":passage.get("page"),
                "end_page":passage.get("end_page"),
                "foundation_number":passage.get("foundation_number"),
                "text":passage.get("passage"),
                "reasoning_origin":passage.get("reasoning_origin"),
                "truncated":passage.get("passage_truncated")
            },{
                "documentary_reference":True,
                "official_document_verified":True,
                "own_reasoning_candidate":own_candidate,
                "judicial_authorship_verified":False,
                "ratio_decidendi_verified":False
            })

    return catalog


def build_evidence_catalog(context):
    normative = context.get("normative_evidence") or {}

    items = list(normative.get("items") or [])

    for relation in normative.get(
        "related_normative_evidence", []
    ):
        for item in relation.get("items", []):
            items.append({
                **item,
                "retrieval_basis":
                    "RELATED_NORMATIVE_EVIDENCE",
                "normative_relationship":
                    relation.get("relationship"),
                "relationship_verified": False,
                "legal_applicability_verified": False,
                "review_required": True
            })

    expanded = {
        **context,
        "normative_evidence": {
            **normative,
            "items": items
        }
    }

    return _build_evidence_catalog_base(expanded)


def prepare_audit(context):
    catalog = build_evidence_catalog(context)

    return {
        "status":"AUDIT_PREPARED",
        "mode":context.get("mode"),
        "evidence_count":len(catalog),
        "evidence_catalog":catalog,
        "claim_audit_executed":False,
        "semantic_verification_executed":False,
        "automatic_legal_certification":False,
        "review_required":True,
        "instructions":[
            "Vincular cada afirmacion juridica con evidence_id.",
            "Distinguir cita textual, interpretacion e inferencia.",
            "Identificar expresamente afirmaciones sin evidencia.",
            "No equiparar coincidencia textual con validez juridica.",
            "No atribuir ratio decidendi sin revision especializada."
        ]
    }


def audit_claims(context,claims,*,catalog=None):
    if not isinstance(claims,list) or len(claims)>100:
        raise ValueError("Lista de afirmaciones invalida.")

    if catalog is None:
        catalog = build_evidence_catalog(context)

    results = []

    allowed_types = {
        "DOCUMENTARY_REFERENCE",
        "TEXTUAL_QUOTATION",
        "NORMATIVE_VALIDITY",
        "JUDICIAL_ATTRIBUTION",
        "RATIO_DECIDENDI",
        "INTERPRETATION",
        "INFERENCE"
    }

    for index,claim in enumerate(claims,1):
        if not isinstance(claim,dict):
            raise ValueError("Afirmacion invalida.")

        statement = claim.get("statement","")
        kind = claim.get("type")
        references = claim.get("evidence_ids",[])

        if (
            not isinstance(statement,str)
            or not 1 <= len(statement.strip()) <= 10000
            or kind not in allowed_types
            or not isinstance(references,list)
            or len(references)>30
            or any(not isinstance(r,str) for r in references)
        ):
            raise ValueError("Estructura de afirmacion invalida.")

        missing = [r for r in references if r not in catalog]
        found = [catalog[r] for r in references if r in catalog]

        status = "REVIEW_REQUIRED"
        # Optional structured identity constrains the cited evidence; never
        # infer legal identity from an unstructured statement.
        identity = claim.get("normative_identity")
        if identity is not None:
            if (not isinstance(identity, dict) or set(identity) != {"instrument_type", "instrument_number", "article"}
                    or any(not isinstance(v, str) or not v.strip() for v in identity.values())):
                raise ValueError("Identidad normativa invalida.")
            matching = [item for item in found if item["kind"] in {"NORMATIVE", "PUBLIC_NORMATIVE"}
                        and all(normalize_text(str(item["record"].get(k, ""))) == normalize_text(v) for k, v in identity.items())]
        else:
            matching = found

        if missing:
            status = "UNKNOWN_EVIDENCE_REFERENCE"

        elif not found:
            status = "UNSUPPORTED_CLAIM"

        elif identity is not None and not matching:
            status = "NORMATIVE_IDENTITY_MISMATCH"

        elif kind in {
            "TEXTUAL_QUOTATION",
            "NORMATIVE_VALIDITY",
            "JUDICIAL_ATTRIBUTION"
        }:
            status = evaluate_documentary_claim(
                claim, matching
            )

        elif kind == "RATIO_DECIDENDI":
            status = "RATIO_REVIEW_REQUIRED"

        elif kind in {"INTERPRETATION","INFERENCE"}:
            status = "SEMANTIC_REVIEW_REQUIRED"

        elif kind == "DOCUMENTARY_REFERENCE":
            status = "REFERENCE_EXISTS_RELEVANCE_UNVERIFIED"

        results.append({
            "claim_id":index,
            "statement":statement,
            "type":kind,
            "status":status,
            "evidence_ids":references,
            "missing_evidence_ids":missing,
            "resolved_evidence_ids":[
                item["evidence_id"] for item in found
            ],
            "legal_conclusion_verified":False,
            "review_required":True
        })

    return {
        "status":"CLAIM_AUDIT_COMPLETED",
        "claim_count":len(results),
        "results":results,
        "report":build_audit_report(results),
        "semantic_verification_executed":False,
        "automatic_legal_certification":False,
        "review_required":True
    }


def documentary_texts(item):
    record = item["record"]

    if item["kind"] == "JURISPRUDENCE":
        if record.get("truncated") is False:
            return [record.get("text") or ""]
        return []

    if item["kind"] == "NORMATIVE":
        independently_verified = (
            item["permissions"].get("article_verified") is True
        )

        administrator_reviewed = (
            record.get("article_text_reviewed") is True
            and record.get("text_status")
                == "ADMINISTRATOR_TEXT_REVIEWED"
            and bool(record.get("reviewed_sha256"))
        )

        if not (
            independently_verified or administrator_reviewed
        ):
            return []

        if any(record.get(k) is True for k in (
            "truncated", "text_truncated", "passage_truncated"
        )):
            return []

        return [
            record[k] for k in (
                "article_text", "text"
            )
            if isinstance(record.get(k), str)
            and record[k].strip()
        ]

    return []


def evaluate_documentary_claim(claim, found):
    kind = claim["type"]

    if kind == "TEXTUAL_QUOTATION":
        quote = claim.get("quotation", "")

        if not isinstance(quote, str) or not quote.strip():
            return "QUOTATION_MISSING"

        matches = [
            item for item in found
            if any(
                normalize_text(quote) in normalize_text(text)
                for text in documentary_texts(item)
            )
        ]

        if matches:
            return "TEXTUAL_MATCH_CONFIRMED"

        return "TEXTUAL_MATCH_NOT_ESTABLISHED"

    if kind == "JUDICIAL_ATTRIBUTION":
        judicial = [
            item for item in found
            if item["kind"] == "JURISPRUDENCE"
        ]

        if not judicial:
            return "JUDICIAL_SOURCE_MISSING"

        excluded = {
            "PARTY_ARGUMENT",
            "LOWER_COURT_QUOTATION",
            "CITED_PRECEDENT",
            "CITED_PRECEDENT_OR_MIXED_REVIEW",
            "STATUTORY_QUOTATION",
            "FACTUAL_BACKGROUND",
            "NON_DECIDING_SECTION",
            "OPERATIVE_PART"
        }

        if all(
            item["record"].get("reasoning_origin") in excluded
            for item in judicial
        ):
            return "ATTRIBUTION_CONFLICT_CANDIDATE"

        return "JUDICIAL_AUTHORSHIP_REVIEW_REQUIRED"

    if kind == "NORMATIVE_VALIDITY":
        normative = [
            item for item in found
            if item["kind"] in {"NORMATIVE", "PUBLIC_NORMATIVE"}
        ]

        if not normative:
            return "NORMATIVE_SOURCE_MISSING"

        required = (
            "article_verified",
            "official_source_verified",
            "vigency_verified",
            "legal_applicability_verified"
        )

        if not any(
            all(item["permissions"].get(k) is True
                for k in required)
            for item in normative
        ):
            return "NORMATIVE_EVIDENCE_INSUFFICIENT"

        return "NORMATIVE_VALIDITY_REVIEW_REQUIRED"

    return None


def build_audit_report(results):
    from collections import Counter

    counts = dict(Counter(
        item["status"] for item in results
    ))

    alerts = {
        "UNKNOWN_EVIDENCE_REFERENCE",
        "UNSUPPORTED_CLAIM",
        "QUOTATION_MISSING",
        "TEXTUAL_MATCH_NOT_ESTABLISHED",
        "ATTRIBUTION_CONFLICT_CANDIDATE",
        "JUDICIAL_SOURCE_MISSING",
        "NORMATIVE_SOURCE_MISSING",
        "NORMATIVE_IDENTITY_MISMATCH",
        "NORMATIVE_EVIDENCE_INSUFFICIENT"
    }

    flagged = [
        item["claim_id"] for item in results
        if item["status"] in alerts
    ]

    return {
        "total_claims": len(results),
        "status_counts": counts,
        "flagged_claim_ids": flagged,
        "flagged_claim_count": len(flagged),
        "documentary_matches": counts.get(
            "TEXTUAL_MATCH_CONFIRMED", 0
        ),
        "legal_conclusions_certified": 0,
        "semantic_contradiction_detection": False,
        "documentary_conflict_detection": True,
        "review_required": True
    }
