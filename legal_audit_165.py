
"""Auditoria documental conservadora de afirmaciones juridicas."""

import hashlib
import json
import unicodedata


def normalize_text(value):
    return " ".join(
        unicodedata.normalize("NFKC",str(value)).casefold().split()
    )


def evidence_identifier(kind, record):
    data = json.dumps(
        [kind,record],
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )
    return kind + "-" + hashlib.sha256(
        data.encode("utf-8")
    ).hexdigest()


def build_evidence_catalog(context):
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


def audit_claims(context,claims):
    if not isinstance(claims,list) or len(claims)>100:
        raise ValueError("Lista de afirmaciones invalida.")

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

        if missing:
            status = "UNKNOWN_EVIDENCE_REFERENCE"

        elif not found:
            status = "UNSUPPORTED_CLAIM"

        elif kind == "TEXTUAL_QUOTATION":
            quote = claim.get("quotation","")

            if not isinstance(quote,str) or not quote.strip():
                status = "QUOTATION_MISSING"

            else:
                matched = any(
                    item["kind"] == "JURISPRUDENCE"
                    and item["record"].get("truncated") is False
                    and normalize_text(quote) in normalize_text(
                        item["record"].get("text") or ""
                    )
                    for item in found
                )

                status = (
                    "TEXTUAL_MATCH_CONFIRMED"
                    if matched else "TEXTUAL_MATCH_NOT_ESTABLISHED"
                )

        elif kind == "NORMATIVE_VALIDITY":
            status = "NORMATIVE_VALIDITY_REVIEW_REQUIRED"

        elif kind == "JUDICIAL_ATTRIBUTION":
            status = "JUDICIAL_AUTHORSHIP_REVIEW_REQUIRED"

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
            "legal_conclusion_verified":False,
            "review_required":True
        })

    return {
        "status":"CLAIM_AUDIT_COMPLETED",
        "claim_count":len(results),
        "results":results,
        "semantic_verification_executed":False,
        "automatic_legal_certification":False,
        "review_required":True
    }
