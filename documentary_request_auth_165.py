"""Internal request authentication for documentary envelopes."""

import hashlib
import hmac
import json
import secrets

from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy

VERSION = "1.0.0"

_ACTIVE = ContextVar(
    "documentary_authenticated_scope",
    default=None,
)

def canonical(value):

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",",":"),
        allow_nan=False,
    ).encode("utf-8")

@contextmanager
def authenticated_scope(actor):

    from documentary_context_bridge_165 import require_admin

    require_admin(actor)

    if _ACTIVE.get() is not None:
        raise PermissionError("NESTED_AUTH_SCOPE_DENIED")

    state = {
        "subject":actor["sub"],
        "nonce":secrets.token_hex(32),
        "key":secrets.token_bytes(32),
        "active":True,
    }

    token = _ACTIVE.set(state)

    try:
        yield
    finally:
        state["active"] = False
        state["key"] = None
        _ACTIVE.reset(token)

def require_scope(actor):

    from documentary_context_bridge_165 import require_admin

    require_admin(actor)

    state = _ACTIVE.get()

    if state is None or state["active"] is not True:
        raise PermissionError("AUTH_SCOPE_REQUIRED")

    if state["subject"] != actor["sub"]:
        raise PermissionError("AUTH_SUBJECT_MISMATCH")

    return state

def authenticate_payload(payload,actor):

    from documentary_secure_context_165 import validate_tree

    state = require_scope(actor)

    validate_tree(payload)

    if not isinstance(payload,dict):
        raise ValueError("INVALID_AUTH_PAYLOAD")

    envelope = {
        "subject":state["subject"],
        "nonce":state["nonce"],
        "payload":deepcopy(payload),
    }

    envelope["authentication_tag"] = hmac.new(
        state["key"],
        canonical(envelope),
        hashlib.sha256,
    ).hexdigest()

    return envelope

def verify_payload(envelope,actor):

    from documentary_secure_context_165 import validate_tree

    state = require_scope(actor)

    if not isinstance(envelope,dict):
        raise ValueError("INVALID_AUTH_ENVELOPE")

    if set(envelope) != {
        "subject","nonce","payload","authentication_tag"
    }:
        raise ValueError("INVALID_AUTH_ENVELOPE_FIELDS")

    if envelope["subject"] != state["subject"]:
        raise PermissionError("AUTH_SUBJECT_MISMATCH")

    if envelope["nonce"] != state["nonce"]:
        raise PermissionError("AUTH_REQUEST_MISMATCH")

    tag = envelope["authentication_tag"]

    if not isinstance(tag,str) or len(tag) != 64:
        raise PermissionError("INVALID_AUTH_TAG")

    signed = {
        key:value
        for key,value in envelope.items()
        if key != "authentication_tag"
    }

    expected = hmac.new(
        state["key"],
        canonical(signed),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(tag,expected):
        raise PermissionError("AUTH_TAG_MISMATCH")

    payload = envelope["payload"]

    validate_tree(payload)

    return deepcopy(payload)
