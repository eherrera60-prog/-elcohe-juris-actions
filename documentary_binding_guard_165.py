import hashlib
import copy

def require_sha(value):

    if (
        not isinstance(value,str)
        or len(value) != 64
        or any(c not in "0123456789abcdef" for c in value)
    ):
        raise ValueError("INVALID_DOCUMENTARY_SHA256")

    return value

def validate_registered_binding(
    reference,
    version_id,
    version,
    registered_sha,
    extension,
):

    from documentary_secure_context_165 import (
        validate_extension,
    )

    require_sha(registered_sha)

    if type(version_id) is not int or version_id < 1:
        raise ValueError(
            "INVALID_REGISTERED_VERSION_ID"
        )

    if type(version) is not int or version < 1:
        raise ValueError(
            "INVALID_REGISTERED_VERSION"
        )

    if reference.get("instrument_type") != "ley":
        raise ValueError(
            "INVALID_DOCUMENTARY_INSTRUMENT"
        )

    law = str(reference.get("instrument_number"))
    article = str(reference.get("article"))

    if law not in {"834","845"}:
        raise ValueError(
            "INVALID_DOCUMENTARY_INSTRUMENT"
        )

    if not article.isdigit() or int(article) < 1:
        raise ValueError(
            "INVALID_DOCUMENTARY_ARTICLE"
        )

    limit = 144 if law == "834" else 11

    if int(article) > limit:
        raise ValueError(
            "INVALID_DOCUMENTARY_ARTICLE"
        )

    checked = validate_extension(extension)
    from documentary_classification_165 import require_restricted_classification
    require_restricted_classification(checked)

    if checked.get("visibility") != "ADMIN":
        raise ValueError(
            "DOCUMENTARY_CLASSIFICATION_REQUIRED"
        )

    if checked.get("review_required") is not True:
        raise ValueError(
            "DOCUMENTARY_REVIEW_REQUIRED"
        )

    if (
        checked.get("instrument_type") != "ley"
        or str(checked.get("instrument_number")) != law
        or str(checked.get("article_label")) != article
        or checked.get("registered_document_sha256") != registered_sha
    ):
        raise ValueError("DOCUMENTARY_REGISTERED_REFERENCE_MISMATCH")

    editions = checked.get("editions")

    if not isinstance(editions,list) or not editions:
        raise ValueError(
            "DOCUMENTARY_EDITIONS_REQUIRED"
        )

    from documentary_registry_bridge_165 import (
        SOURCE_FILES,
    )

    allowed_sources = {
        sha for _,sha in SOURCE_FILES[law]
    }

    seen_sources = set()
    total_candidates = 0
    for edition in editions:

        if not isinstance(edition, dict):
            raise ValueError("INVALID_DOCUMENTARY_EDITION")
        source_sha = require_sha(
            edition.get("source_sha256")
        )

        if source_sha in seen_sources:
            raise ValueError("DUPLICATE_DOCUMENTARY_EDITION")
        seen_sources.add(source_sha)

        if source_sha not in allowed_sources:
            raise ValueError(
                "DOCUMENTARY_SOURCE_NOT_AUTHORIZED"
            )

        if edition.get(
            "same_registered_source_bytes"
        ) is not (source_sha == registered_sha):
            raise ValueError(
                "DOCUMENTARY_SOURCE_RELATION_MISMATCH"
            )

        if edition.get(
            "source_byte_identity_checked"
        ) is not True:
            raise ValueError(
                "DOCUMENTARY_SOURCE_CHECK_REQUIRED"
            )

        if edition.get(
            "candidate_source_reproduction_checked"
        ) is not True:
            raise ValueError(
                "DOCUMENTARY_REPRODUCTION_REQUIRED"
            )

        candidates = edition.get("candidates")

        if not isinstance(candidates,list) or not candidates:
            raise ValueError(
                "DOCUMENTARY_CANDIDATES_REQUIRED"
            )

        if type(edition.get("candidate_count")) is not int or edition["candidate_count"] != len(candidates):
            raise ValueError(
                "DOCUMENTARY_CANDIDATE_COUNT_MISMATCH"
            )

        total_candidates += len(candidates)
        for candidate in candidates:

            if not isinstance(candidate, dict):
                raise ValueError("INVALID_DOCUMENTARY_CANDIDATE")
            if str(candidate.get("article_label")) != article:
                raise ValueError(
                    "DOCUMENTARY_ARTICLE_MISMATCH"
                )

            if candidate.get("source_sha256") != source_sha:
                raise ValueError(
                    "DOCUMENTARY_SOURCE_MISMATCH"
                )

            start = candidate.get("source_start")
            end = candidate.get("source_end")
            text = candidate.get("documentary_text")

            if (
                type(start) is not int
                or type(end) is not int
                or start < 0
                or end <= start
                or not isinstance(text,str)
                or not text
                or end - start != len(text)
            ):
                raise ValueError(
                    "INVALID_DOCUMENTARY_FRAGMENT"
                )

            actual = hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest()

            if actual != candidate.get("text_sha256"):
                raise ValueError(
                    "DOCUMENTARY_FRAGMENT_MISMATCH"
                )

            for flag in (
                "article_verified",
                "official_source_verified",
                "vigency_verified",
                "legal_applicability_verified",
                "literal_fidelity_verified",
                "boundary_verified",
            ):

                if candidate.get(flag) is not False:
                    raise ValueError(
                        "DOCUMENTARY_CERTIFICATION_FORBIDDEN"
                    )

            if candidate.get("review_required") is not True:
                raise ValueError(
                    "DOCUMENTARY_REVIEW_REQUIRED"
                )

    if type(checked.get("candidate_count")) is not int or checked["candidate_count"] != total_candidates:
        raise ValueError("DOCUMENTARY_TOTAL_COUNT_MISMATCH")

    result = copy.deepcopy(checked)

    result["registered_binding"] = {
        "instrument_type":"ley",
        "instrument_number":law,
        "article":article,
        "version_id":version_id,
        "version":version,
        "registered_sha256":registered_sha,
        "visibility":"ADMIN",
        "external_transfer_authorized":False,
        "persistent_index_authorized":False,
        "article_verified":False,
        "official_source_verified":False,
        "vigency_verified":False,
        "review_required":True,
    }

    return result
