"""Experimental, isolated documentary context propagation."""

from copy import deepcopy
import re

VERSION = "1.0.0"

MAX_REFERENCES = 12

def require_admin(actor):
    if (
        not isinstance(actor,dict)
        or actor.get("role") != "admin"
        or not isinstance(actor.get("sub"),str)
        or not actor["sub"].strip()
    ):
        raise PermissionError(
            "DOCUMENTARY_ADMIN_REQUIRED"
        )

def normalize_references(references):
    if not isinstance(references,(list,tuple)):
        raise ValueError("INVALID_DOCUMENTARY_REFERENCES")

    if len(references) > MAX_REFERENCES:
        raise ValueError("DOCUMENTARY_REFERENCE_LIMIT")

    result = []
    seen = set()

    for item in references:
        if not isinstance(item,dict):
            raise ValueError("INVALID_DOCUMENTARY_REFERENCE")

        law = str(item.get("instrument_number",""))
        article = str(item.get("article",""))

        if item.get("instrument_type") != "ley":
            raise ValueError("UNSUPPORTED_DOCUMENTARY_INSTRUMENT")

        if law not in {"834","845"}:
            raise ValueError("UNSUPPORTED_DOCUMENTARY_LAW")

        if not re.fullmatch(r"[1-9][0-9]{0,2}",article):
            raise ValueError("INVALID_DOCUMENTARY_ARTICLE")

        if int(article) > {"834":144,"845":11}[law]:
            raise ValueError("DOCUMENTARY_ARTICLE_OUT_OF_RANGE")

        key = (law,article)

        if key not in seen:
            seen.add(key)
            result.append({
                "instrument_type":"ley",
                "instrument_number":law,
                "article":article,
            })

    return result

def aggregate_documentary(
    references,
    actor,
    retrieve_one,
    *,
    enabled=False
):
    if enabled is False:
        return None

    if enabled is not True:
        raise ValueError("INVALID_DOCUMENTARY_ACTIVATION")

    require_admin(actor)

    references = normalize_references(references)
    results = []

    for reference in references:
        response = retrieve_one(
            deepcopy(reference),
            deepcopy(actor)
        )

        if not isinstance(response,dict):
            raise ValueError("INVALID_DOCUMENTARY_RESPONSE")

        extension = response.get("documentary_extension")

        if extension is None:
            results.append({
                "reference":reference,
                "status":"DOCUMENTARY_EXTENSION_UNAVAILABLE",
                "extension":None,
            })
            continue

        if not isinstance(extension,dict):
            raise ValueError("INVALID_DOCUMENTARY_EXTENSION")

        results.append({
            "reference":reference,
            "status":"DOCUMENTARY_EXTENSION_RECOVERED",
            "extension":deepcopy(extension),
        })

    return {
        "status":"DOCUMENTARY_CONTEXT_CANDIDATE",
        "reference_count":len(references),
        "results":results,
        "visibility":"ADMIN",
        "article_verified":False,
        "official_source_verified":False,
        "vigency_verified":False,
        "automatic_legal_certification":False,
        "persistent_index_authorized":False,
        "external_transfer_authorized":False,
        "review_required":True,
    }

def attach_documentary_context(context,extension,actor):
    if extension is None:
        return context

    require_admin(actor)

    if not isinstance(context,dict):
        raise ValueError("INVALID_LEGAL_CONTEXT")

    if "documentary_extension" in context:
        raise ValueError("DOCUMENTARY_EXTENSION_ALREADY_PRESENT")

    if (
        not isinstance(extension,dict)
        or extension.get("visibility") != "ADMIN"
        or extension.get("external_transfer_authorized") is not False
        or extension.get("persistent_index_authorized") is not False
        or extension.get("automatic_legal_certification") is not False
        or extension.get("review_required") is not True
    ):
        raise ValueError("INVALID_DOCUMENTARY_SAFEGUARDS")

    result = deepcopy(context)
    result["documentary_extension"] = deepcopy(extension)

    return result

def prepare_public_projection(context):
    """Fail closed for experimental documentary material.

    This projection is not a substitute for server-side
    retrieval under public-only document permissions.
    """
    if not isinstance(context,dict):
        raise ValueError("INVALID_PUBLIC_CONTEXT")

    result = deepcopy(context)

    result.pop("documentary_extension",None)

    normative = result.get("normative_evidence")

    if isinstance(normative,dict):
        normative.pop("documentary_extension",None)
        normative.pop("complementary_documentary_sources",None)
        normative.pop("complementary_boundary_status",None)

    audit = result.get("legal_audit")

    if not isinstance(audit,dict):
        return result

    catalog = audit.get("evidence_catalog")

    if not isinstance(catalog,dict):
        return result

    restricted = {
        "ADMIN","RESTRICTED","PRIVATE","INTERNAL"
    }

    def admissible(entry):
        if not isinstance(entry,dict):
            return False

        record = entry.get("record") or {}
        permissions = entry.get("permissions") or {}

        if not isinstance(record,dict):
            return False

        if not isinstance(permissions,dict):
            return False

        for obj in (entry,record,permissions):
            if str(obj.get("visibility","")).upper() in restricted:
                return False

            if obj.get("external_transfer_authorized") is False:
                return False

            if "documentary_extension" in obj:
                return False

            if "documentary_text" in obj:
                return False

            if "documentary_candidates" in obj:
                return False

            kind = obj.get("reference_kind")
            if isinstance(kind, str) and "RESTRICTED" in kind.upper():
                return False

            if "registered_binding" in obj:
                return False

        return True

    audit["evidence_catalog"] = {
        key:entry for key,entry in catalog.items()
        if admissible(entry)
    }

    return result
