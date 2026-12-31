"""Restricted, request-scoped documentary recovery candidate."""

from copy import deepcopy
from contextvars import ContextVar
from contextlib import contextmanager
import hashlib
import json
import secrets

from documentary_context_bridge_165 import (
    require_admin,
    normalize_references,
)

VERSION = "1.0.0"

_ACTIVE_REQUEST = ContextVar(
    "documentary_active_request_c104",
    default=None,
)

FALSE_FLAGS = {
    "article_verified",
    "official_source_verified",
    "vigency_verified",
    "automatic_legal_certification",
    "persistent_index_authorized",
    "external_transfer_authorized",
    "public_exposure_authorized",
    "automatic_text_selection",
    "automatic_text_join",
    "automatic_character_replacement",
    "literal_fidelity_verified",
    "boundary_verified",
}

RESTRICTED_VISIBILITIES = {
    "ADMIN","RESTRICTED","PRIVATE","INTERNAL"
}

def canonical_digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",",":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()

@contextmanager
def documentary_request(actor):
    """Internal request scope.

    The caller must supply a server-authenticated actor.
    This function does not authenticate credentials.
    """

    require_admin(actor)

    if _ACTIVE_REQUEST.get() is not None:
        raise PermissionError(
            "DOCUMENTARY_NESTED_REQUEST_DENIED"
        )

    request = {
        "subject":actor["sub"],
        "nonce":secrets.token_hex(32),
    }

    token = _ACTIVE_REQUEST.set(request)

    try:
        yield
    finally:
        _ACTIVE_REQUEST.reset(token)

def require_request(actor):
    require_admin(actor)

    request = _ACTIVE_REQUEST.get()

    if request is None:
        raise PermissionError(
            "DOCUMENTARY_REQUEST_REQUIRED"
        )

    if request["subject"] != actor["sub"]:
        raise PermissionError(
            "DOCUMENTARY_SUBJECT_MISMATCH"
        )

    return request

def validate_tree(value,depth=0):

    if depth > 32:
        raise ValueError(
            "DOCUMENTARY_STRUCTURE_DEPTH_EXCEEDED"
        )

    if isinstance(value,dict):

        for key,item in value.items():

            if not isinstance(key,str):
                raise ValueError(
                    "INVALID_DOCUMENTARY_KEY"
                )

            if key in FALSE_FLAGS and item is not False:
                raise ValueError(
                    "DOCUMENTARY_SAFEGUARD_VIOLATION:"+key
                )

            if key == "visibility":
                if item != "ADMIN":
                    raise ValueError(
                        "INVALID_DOCUMENTARY_VISIBILITY"
                    )

            if key == "review_required":
                if item is not True:
                    raise ValueError(
                        "DOCUMENTARY_REVIEW_REQUIRED"
                    )

            validate_tree(item,depth+1)

    elif isinstance(value,list):

        for item in value:
            validate_tree(item,depth+1)

    elif value is not None and not isinstance(
        value,(str,int,float,bool)
    ):
        raise ValueError(
            "INVALID_DOCUMENTARY_VALUE"
        )

def validate_extension(extension):

    if not isinstance(extension,dict):
        raise ValueError(
            "INVALID_DOCUMENTARY_EXTENSION"
        )

    for key in (
        "article_verified",
        "official_source_verified",
        "vigency_verified",
        "external_transfer_authorized",
        "persistent_index_authorized",
    ):
        if extension.get(key) is not False:
            raise ValueError(
                "MISSING_OR_INVALID_SAFEGUARD:"+key
            )

    validate_tree(extension)

    return deepcopy(extension)

def recover_real_reference(reference,actor):

    require_request(actor)

    from normative_registry_165 import (
        retrieve_normative_evidence
    )

    law = reference["instrument_number"]
    article = reference["article"]

    query = f"Articulo {article} de la Ley {law}-78"

    response = retrieve_normative_evidence(
        query,
        deepcopy(actor),
        documentary_enabled=True,
    )

    if not isinstance(response,dict):
        raise ValueError(
            "INVALID_REGISTRY_RESPONSE"
        )

    extension = response.get("documentary_extension")

    if extension is None:
        return {
            "reference":deepcopy(reference),
            "status":"DOCUMENTARY_EXTENSION_UNAVAILABLE",
            "extension":None,
        }

    return {
        "reference":deepcopy(reference),
        "status":"DOCUMENTARY_EXTENSION_RECOVERED",
        "extension":validate_extension(extension),
    }

def recover_multiple(references,actor):

    request = require_request(actor)

    references = normalize_references(references)

    results = [
        recover_real_reference(reference,actor)
        for reference in references
    ]

    payload = {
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
        "public_exposure_authorized":False,
        "review_required":True,
    }

    validate_tree(payload)

    return {
        "subject":request["subject"],
        "request_nonce":request["nonce"],
        "payload":payload,
        "payload_sha256":canonical_digest(payload),
    }

def attach_scoped_context(context,envelope,actor):

    request = require_request(actor)

    if not isinstance(context,dict):
        raise ValueError(
            "INVALID_LEGAL_CONTEXT"
        )

    if not isinstance(envelope,dict):
        raise ValueError(
            "INVALID_DOCUMENTARY_ENVELOPE"
        )

    if envelope.get("subject") != request["subject"]:
        raise PermissionError(
            "DOCUMENTARY_SUBJECT_MISMATCH"
        )

    if envelope.get("request_nonce") != request["nonce"]:
        raise PermissionError(
            "DOCUMENTARY_REQUEST_MISMATCH"
        )

    payload = envelope.get("payload")

    if canonical_digest(payload) != envelope.get(
        "payload_sha256"
    ):
        raise ValueError(
            "DOCUMENTARY_PAYLOAD_INTEGRITY_FAILURE"
        )

    validate_tree(payload)

    if "documentary_extension" in context:
        raise ValueError(
            "DOCUMENTARY_EXTENSION_ALREADY_PRESENT"
        )

    result = deepcopy(context)
    result["documentary_extension"] = deepcopy(payload)

    return result

def reject_restricted_external_context(value,depth=0):
    """Compatibility name; the external policy has one implementation."""
    from documentary_output_guard_165 import require_safe_output
    return require_safe_output(value)


def recover_authenticated_multiple(references,actor):

    from documentary_request_auth_165 import (
        authenticate_payload,
    )

    envelope = recover_multiple(references,actor)

    return authenticate_payload(
        envelope["payload"],
        actor,
    )


def attach_authenticated_context(context,envelope,actor):

    from documentary_request_auth_165 import verify_payload

    require_request(actor)

    if not isinstance(context,dict):
        raise ValueError("INVALID_LEGAL_CONTEXT")

    if "documentary_extension" in context:
        raise ValueError("DOCUMENTARY_EXTENSION_ALREADY_PRESENT")

    payload = verify_payload(envelope,actor)

    result = deepcopy(context)

    result["documentary_extension"] = payload

    return result
