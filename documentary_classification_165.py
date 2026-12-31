"""Explicit classification of complementary documentary evidence."""

from collections.abc import Mapping

DOCUMENTARY_KEYS = frozenset({
    "documentary_extension",
    "documentary_text",
    "documentary_candidates",
    "registered_binding",
})

REQUIRED_FALSE_FLAGS = (
    "article_verified",
    "official_source_verified",
    "vigency_verified",
    "external_transfer_authorized",
    "persistent_index_authorized",
)

def require_restricted_classification(record):

    if not isinstance(record,Mapping):
        raise ValueError(
            "INVALID_DOCUMENTARY_RECORD"
        )

    if record.get("visibility") != "ADMIN":
        raise ValueError(
            "DOCUMENTARY_CLASSIFICATION_REQUIRED"
        )

    if record.get("review_required") is not True:
        raise ValueError(
            "DOCUMENTARY_REVIEW_REQUIRED"
        )

    for flag in REQUIRED_FALSE_FLAGS:

        if record.get(flag) is not False:
            raise ValueError(
                "DOCUMENTARY_SAFEGUARD_REQUIRED:"+flag
            )

    return True

def require_external_classification(record):

    if not isinstance(record,Mapping):
        raise PermissionError(
            "INVALID_EXTERNAL_DOCUMENTARY_RECORD"
        )

    if record.get("visibility") != "GENERAL":
        raise PermissionError(
            "EXTERNAL_DOCUMENTARY_CLASSIFICATION_REQUIRED"
        )

    if record.get(
        "external_transfer_authorized"
    ) is not True:

        raise PermissionError(
            "DOCUMENTARY_TRANSFER_NOT_AUTHORIZED"
        )

    return True
