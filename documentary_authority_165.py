"""Internal documentary authorization.

Not a replacement for OAuth.
Not a security boundary against arbitrary in-process code.
"""

import copy
import hashlib
import hmac
import json
import secrets
import threading

from contextlib import asynccontextmanager
from contextvars import ContextVar

_ACTIVE = ContextVar(
    "elcohe_documentary_authority",
    default=None,
)

def _canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",",":"),
        allow_nan=False,
    ).encode("utf-8")

class _RequestState:

    __slots__ = (
        "subject",
        "actor",
        "nonce",
        "key",
        "active",
        "consumed",
        "lock",
    )

    def __init__(self,actor):

        self.subject = actor["sub"]
        self.actor = copy.deepcopy(actor)
        self.nonce = secrets.token_hex(32)
        self.key = secrets.token_bytes(32)
        self.active = True
        self.consumed = set()
        self.lock = threading.RLock()

def _state(actor):

    state = _ACTIVE.get()

    if state is None:
        raise PermissionError(
            "DOCUMENTARY_AUTHENTICATION_REQUIRED"
        )

    with state.lock:

        if not state.active or state.key is None:
            raise PermissionError(
                "DOCUMENTARY_REQUEST_REVOKED"
            )

        if not isinstance(actor,dict):
            raise PermissionError(
                "INVALID_DOCUMENTARY_ACTOR"
            )

        if actor != state.actor:
            raise PermissionError(
                "DOCUMENTARY_ACTOR_MISMATCH"
            )

        if actor.get("role") != "admin":
            raise PermissionError(
                "DOCUMENTARY_ADMIN_REQUIRED"
            )

    return state

def require_authority(actor):

    _state(actor)

    return True

@asynccontextmanager
async def authenticated_documentary_request(
    request,
    *,
    token,
):

    from auth_access import require_active_user

    if _ACTIVE.get() is not None:
        raise PermissionError(
            "NESTED_DOCUMENTARY_REQUEST"
        )

    if not isinstance(token,str) or not token.strip():
        raise PermissionError(
            "DOCUMENTARY_TOKEN_REQUIRED"
        )

    actor = await require_active_user(
        request,
        token=token,
    )

    if (
        not isinstance(actor,dict)
        or actor.get("role") != "admin"
        or not isinstance(actor.get("sub"),str)
        or not actor["sub"].strip()
    ):
        raise PermissionError(
            "DOCUMENTARY_ADMIN_REQUIRED"
        )

    state = _RequestState(actor)
    reset_token = _ACTIVE.set(state)

    try:
        yield copy.deepcopy(actor)

    finally:

        with state.lock:
            state.active = False
            state.key = None
            state.consumed.clear()

        _ACTIVE.reset(reset_token)

def seal(actor,payload):

    state = _state(actor)

    with state.lock:

        _state(actor)

        envelope = {
            "subject":state.subject,
            "request_nonce":state.nonce,
            "evidence_nonce":secrets.token_hex(32),
            "payload":copy.deepcopy(payload),
        }

        envelope["tag"] = hmac.new(
            state.key,
            _canonical(envelope),
            hashlib.sha256,
        ).hexdigest()

        return envelope

def consume(actor,envelope):

    state = _state(actor)

    with state.lock:

        _state(actor)

        if not isinstance(envelope,dict):
            raise ValueError(
                "INVALID_DOCUMENTARY_ENVELOPE"
            )

        if set(envelope) != {
            "subject",
            "request_nonce",
            "evidence_nonce",
            "payload",
            "tag",
        }:
            raise ValueError(
                "INVALID_DOCUMENTARY_ENVELOPE"
            )

        if (
            envelope["subject"] != state.subject
            or envelope["request_nonce"] != state.nonce
        ):
            raise PermissionError(
                "DOCUMENTARY_REQUEST_MISMATCH"
            )

        nonce = envelope["evidence_nonce"]

        if not isinstance(nonce,str) or len(nonce) != 64:
            raise ValueError(
                "INVALID_DOCUMENTARY_NONCE"
            )

        if nonce in state.consumed:
            raise PermissionError(
                "DOCUMENTARY_EVIDENCE_REPLAY"
            )

        unsigned = {
            key:value
            for key,value in envelope.items()
            if key != "tag"
        }

        expected = hmac.new(
            state.key,
            _canonical(unsigned),
            hashlib.sha256,
        ).hexdigest()

        tag = envelope["tag"]

        if (
            not isinstance(tag,str)
            or not hmac.compare_digest(expected,tag)
        ):
            raise PermissionError(
                "DOCUMENTARY_INTEGRITY_FAILURE"
            )

        if len(state.consumed) >= 1024:
            raise PermissionError("DOCUMENTARY_REQUEST_LIMIT_EXCEEDED")

        state.consumed.add(nonce)

        return copy.deepcopy(
            envelope["payload"]
        )
