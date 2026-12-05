
from legal_audit_165 import (
    prepare_audit,
    audit_claims,
    build_evidence_catalog
)


def context():
    return {
        "mode":"PROFESIONAL",
        "knowledge":{"items":[{"text":"Material interno"}]},
        "normative_evidence":{"items":[]},
        "jurisprudential_evidence":{
            "items":[{
                "court":"TC",
                "decision_number":"TEST",
                "sha256":"a"*64,
                "official_document_verified":True,
                "foundation_evidence":{
                    "official_document_verified":True,
                    "identity_status":"VERIFIED_IDENTITY",
                    "sha256_pdf":"a"*64,
                    "foundations":[{
                        "status":"VERIFIED_PASSAGE",
                        "page":10,
                        "passage":"Texto documental de prueba.",
                        "passage_truncated":False,
                        "reasoning_origin":"PARTY_ARGUMENT"
                    }]
                }
            }]
        }
    }


def claim(kind,refs,**extra):
    return dict(
        statement="Afirmacion de prueba",
        type=kind,
        evidence_ids=refs,
        **extra
    )


def test_catalog_reproducible():
    c = context()
    assert build_evidence_catalog(c)==build_evidence_catalog(c)
    assert prepare_audit(c)["evidence_count"]==2


def test_missing_reference():
    result = audit_claims(context(),[
        claim("DOCUMENTARY_REFERENCE",["inventada"])
    ])
    assert result["results"][0]["status"]=="UNKNOWN_EVIDENCE_REFERENCE"


def test_unsupported_claim():
    result = audit_claims(context(),[
        claim("INTERPRETATION",[])
    ])
    assert result["results"][0]["status"]=="UNSUPPORTED_CLAIM"


def test_internal_knowledge_not_official():
    catalog = build_evidence_catalog(context())
    item = next(v for v in catalog.values()
                if v["kind"]=="KNOWLEDGE")
    assert not item["permissions"]["official_authority"]


def test_documentary_quote():
    c = context()
    ref = next(k for k,v in build_evidence_catalog(c).items()
               if v["kind"]=="JURISPRUDENCE")

    result = audit_claims(c,[
        claim("TEXTUAL_QUOTATION",[ref],
              quotation="Texto documental de prueba."),
        claim("TEXTUAL_QUOTATION",[ref],
              quotation="Texto inexistente.")
    ])

    assert result["results"][0]["status"]=="TEXTUAL_MATCH_CONFIRMED"
    assert result["results"][1]["status"]=="TEXTUAL_MATCH_NOT_ESTABLISHED"
    assert not result["results"][0]["legal_conclusion_verified"]


def test_party_argument_not_judicial_reasoning():
    catalog = build_evidence_catalog(context())
    item = next(v for v in catalog.values()
                if v["kind"]=="JURISPRUDENCE")
    assert not item["permissions"]["own_reasoning_candidate"]


def test_ratio_never_certified():
    c = context()
    refs = list(build_evidence_catalog(c))
    result = audit_claims(c,[claim("RATIO_DECIDENDI",refs)])
    assert result["results"][0]["status"]=="RATIO_REVIEW_REQUIRED"
    assert not result["automatic_legal_certification"]


def test_hash_mismatch_excluded():
    c = context()
    c["jurisprudential_evidence"]["items"][0]["sha256"]="b"*64
    assert len(build_evidence_catalog(c))==1


def test_all_modes():
    for mode in ("PROFESIONAL","DOCENTE","INVESTIGACION","REVISION"):
        c = context()
        c["mode"]=mode
        result = prepare_audit(c)
        assert result["mode"]==mode
        assert not result["claim_audit_executed"]


def test_normative_textual_match():
    c = context()
    c["normative_evidence"]["items"] = [{
        "article_verified": True,
        "article_text": "El recurso se interpondra por escrito."
    }]

    ref = next(
        k for k, v in build_evidence_catalog(c).items()
        if v["kind"] == "NORMATIVE"
    )

    result = audit_claims(c, [
        claim(
            "TEXTUAL_QUOTATION", [ref],
            quotation="El recurso se interpondra por escrito."
        )
    ])

    assert result["results"][0]["status"] == (
        "TEXTUAL_MATCH_CONFIRMED"
    )
    assert result["report"]["legal_conclusions_certified"] == 0


def test_unreviewed_normative_quote():
    c = context()
    c["normative_evidence"]["items"] = [{
        "article_verified": False,
        "article_text": "Texto normativo candidato."
    }]

    ref = next(
        k for k, v in build_evidence_catalog(c).items()
        if v["kind"] == "NORMATIVE"
    )

    result = audit_claims(c, [
        claim(
            "TEXTUAL_QUOTATION", [ref],
            quotation="Texto normativo candidato."
        )
    ])

    assert result["results"][0]["status"] == (
        "TEXTUAL_MATCH_NOT_ESTABLISHED"
    )


def test_documentary_attribution_conflict():
    c = context()
    ref = next(
        k for k, v in build_evidence_catalog(c).items()
        if v["kind"] == "JURISPRUDENCE"
    )

    result = audit_claims(c, [
        claim("JUDICIAL_ATTRIBUTION", [ref])
    ])

    assert result["results"][0]["status"] == (
        "ATTRIBUTION_CONFLICT_CANDIDATE"
    )
    assert result["report"]["flagged_claim_count"] == 1


def test_normative_evidence_insufficient():
    c = context()
    c["normative_evidence"]["items"] = [{
        "article_verified": True,
        "official_source_verified": False,
        "vigency_verified": False
    }]

    ref = next(
        k for k, v in build_evidence_catalog(c).items()
        if v["kind"] == "NORMATIVE"
    )

    result = audit_claims(c, [
        claim("NORMATIVE_VALIDITY", [ref])
    ])

    assert result["results"][0]["status"] == (
        "NORMATIVE_EVIDENCE_INSUFFICIENT"
    )


def test_audit_report():
    result = audit_claims(context(), [
        claim("INTERPRETATION", []),
        claim("DOCUMENTARY_REFERENCE", ["inexistente"])
    ])

    report = result["report"]

    assert report["total_claims"] == 2
    assert report["flagged_claim_count"] == 2
    assert report["flagged_claim_ids"] == [1, 2]
    assert not report["semantic_contradiction_detection"]
    assert report["legal_conclusions_certified"] == 0
