"""Restricted complementary documentary recovery.

This module does not register documents, verify legal texts,
modify persistent indexes or certify legal applicability.
"""

import hashlib
import os

from pathlib import Path

import documentary_normative_adapter_165 as adapter_module
import documentary_source_binding_165 as binding_module

VERSION = "1.0.0"

DOSSIER_SHA256 = (
    "40ac90115e339776cc38c1725a8cd50d09"
    "1c9bf558dd4d68170f84729e393362"
)

SOURCE_FILES = {
    "834": (
        (
            "fuente-01-d1bb306a60c3.pdf",
            "d1bb306a60c32df70920c5e0a07e4e555"
            "fe7e394758069fecb0093e945245797",
        ),
        (
            "fuente-02-68f4920073fe.pdf",
            "68f4920073fe7c7589e1b19aa339fd0ff"
            "4d9d995599e849a5db86126f2734cfd",
        ),
    ),
    "845": (
        (
            "fuente-03-9987085a3366.pdf",
            "9987085a336646f3ca9e242adb0212b131"
            "367cd423499e8bd3a77054a3599587",
        ),
    ),
}

def authorized(actor):

    return (
        isinstance(actor, dict)
        and actor.get("role") == "admin"
        and isinstance(actor.get("sub"), str)
        and bool(actor["sub"].strip())
    )

def digest(path):

    return hashlib.sha256(path.read_bytes()).hexdigest()

def recover_complementary_documentary(
    reference,
    actor,
    registered_sha,
    *,
    enabled=False,
):

    if enabled is not True and enabled is not False:
        raise ValueError("INVALID_DOCUMENTARY_ACTIVATION")
    if enabled is True:
        from documentary_authority_165 import require_authority
        require_authority(actor)
    if enabled is not True or not authorized(actor):
        return None

    if not isinstance(reference,dict):
        return None

    if reference.get("instrument_type") != "ley":
        return None

    try:
        law = adapter_module.normalize_law(
            reference.get("instrument_number")
        )
        article = adapter_module.normalize_article(
            reference.get("article")
        )
    except (TypeError,ValueError):
        return None

    if law not in SOURCE_FILES:
        return None

    if not isinstance(registered_sha,str):
        raise ValueError("INVALID_REGISTERED_SOURCE_SHA")

    if (
        len(registered_sha) != 64
        or any(c not in "0123456789abcdef" for c in registered_sha)
    ):
        raise ValueError("INVALID_REGISTERED_SOURCE_SHA")

    configured = os.environ.get(
        "ELCOHE_DOCUMENTARY_CANDIDATE_ROOT"
    )

    if not configured:
        return None

    root = Path(configured).resolve()

    dossier = (
        root/"evidence/consolidacion-documental.json"
    ).resolve()

    if not dossier.is_relative_to(root):
        raise ValueError("INVALID_DOSSIER_PATH")

    if digest(dossier) != DOSSIER_SHA256:
        raise ValueError("DOCUMENTARY_DOSSIER_MISMATCH")

    adapter = adapter_module.DocumentaryAdapter(
        dossier,DOSSIER_SHA256
    )

    lookup = adapter.lookup(law,article)

    candidates = lookup["documentary_candidates"]

    editions = []

    for filename,expected_sha in SOURCE_FILES[law]:

        path = (root/"sources"/filename).resolve()

        if not path.is_relative_to(root):
            raise ValueError("INVALID_DOCUMENTARY_SOURCE_PATH")

        binding = binding_module.bind_source(path,law)

        if binding["source_sha256"] != expected_sha:
            raise ValueError("DOCUMENTARY_SOURCE_MISMATCH")

        selected = []

        for candidate in candidates:

            if candidate["source_sha256"] != expected_sha:
                continue

            if not binding_module.validate_candidate(
                candidate,binding
            ):
                raise ValueError("DOCUMENTARY_CANDIDATE_MISMATCH")

            selected.append({
                "article_label":article,
                "source_sha256":expected_sha,
                "source_start":candidate["source_start"],
                "source_end":candidate["source_end"],
                "documentary_text":candidate["documentary_text"],
                "text_sha256":candidate["text_sha256"],
                "article_verified":False,
                "official_source_verified":False,
                "vigency_verified":False,
                "legal_applicability_verified":False,
                "literal_fidelity_verified":False,
                "boundary_verified":False,
                "review_required":True,
                "reference_kind":"RESTRICTED_DOCUMENTARY_CANDIDATE",
            })

        if selected:

            editions.append({
                "source_sha256":expected_sha,
                "same_registered_source_bytes":(
                    expected_sha == registered_sha
                ),
                "candidate_count":len(selected),
                "candidates":selected,
                "source_byte_identity_checked":True,
                "candidate_source_reproduction_checked":True,
                "review_required":True,
            })

    return {
        "status":"DOCUMENTARY_COMPLEMENT_PENDING_REVIEW",
        "instrument_type":"ley",
        "instrument_number":law,
        "article_label":article,
        "registered_document_sha256":registered_sha,
        "editions":editions,
        "candidate_count":sum(
            e["candidate_count"] for e in editions
        ),
        "visibility":"ADMIN",
        "public_exposure_authorized":False,
        "external_transfer_authorized":False,
        "persistent_index_authorized":False,
        "automatic_text_selection":False,
        "selected_fragment":None,
        "article_verified":False,
        "official_source_verified":False,
        "vigency_verified":False,
        "legal_applicability_verified":False,
        "review_required":True,
    }
