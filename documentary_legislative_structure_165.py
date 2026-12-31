"""Clasificacion documental provisional de estructura legislativa.

No certifica articulos, identidad normativa, vigencia
ni fidelidad literal. No resuelve conflictos mediante
correcciones inferidas del OCR.
"""

from collections import Counter
import re

import documentary_reconstruction_165 as dr
import documentary_selection_165 as ds


STRUCTURE_VERSION = "1.0.0"

MAX_FORMULA_CHARACTERS = 600

MAX_REFERENCE_CHARACTERS = 500

OPERATION_PATTERNS = (
    (
        "MODIFICATION",
        re.compile(
            r"^se\s+modifican?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ADDITION",
        re.compile(
            r"^se\s+(?:agregan?|adicionan?|"
            r"incorporan?|anaden?|añaden?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SUBSTITUTION",
        re.compile(
            r"^se\s+(?:sustituyen?|reemplazan?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "REPEAL",
        re.compile(
            r"^(?:se\s+derogan?|"
            r"quedan?\s+derogados?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "AMENDMENT",
        re.compile(
            r"^el\s+art[ií]culo\s+\d+"
            r".{0,100}?\bqueda\s+enmendad[oa]\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ENTRY_INTO_FORCE",
        re.compile(
            r"^la\s+presente\s+ley\s+entrar",
            re.IGNORECASE,
        ),
    ),
)

ARTICLE_REFERENCE = re.compile(
    r"\bart(?:[ií]culos?|[.,])\s*"
    r"(\d{1,4})(?![\d.,]\d)",
    re.IGNORECASE,
)

REPRODUCTION_FORMULA = re.compile(
    r"(?:"
    r"con\s+el\s+siguiente\s+texto"
    r"|con\s+los\s+siguientes\s+textos"
    r"|cuyos?\s+textos?"
    r"|para\s+que\s+rija"
    r"|para\s+que\s+rijan"
    r"|de\s+la\s+siguiente\s+manera"
    r"|como\s+sigue"
    r"|del\s+tenor\s+siguiente"
    r")",
    re.IGNORECASE,
)

LEGAL_INSTRUMENT_PATTERN = re.compile(
    r"\b(?:"
    r"c[oó]digo"
    r"|ley"
    r"|decreto"
    r"|reglamento"
    r"|constituci[oó]n"
    r")\b",
    re.IGNORECASE,
)


def structure_safeguards():

    return {
        **ds.selection_safeguards(),
        "legislative_structure_verified": False,
        "subordination_verified": False,
        "normative_reference_verified": False,
        "cross_page_parent_inferred": False,
        "automatic_ocr_correction": False,
        "automatic_heading_reordering": False,
    }


def comparison_text(text):

    return ds.normalized_comparison_text(text)


def operation_candidate(body):
    """Reconoce formulas expresas sin corregir OCR."""

    if not isinstance(body, str):
        raise ValueError("INVALID_BODY")

    sample = body[:MAX_FORMULA_CHARACTERS]

    sample = re.sub(
        r"^[\s.,:;—–-]+",
        "",
        sample,
    )

    normalized = comparison_text(sample)

    for operation, pattern in OPERATION_PATTERNS:

        match = pattern.match(normalized)

        if match:

            return {
                "operation": operation,
                "matched_formula": match.group(0),
                "formula_scope": "COMPARISON_TEXT",
                "operation_verified": False,
            }

    return {
        "operation": None,
        "matched_formula": None,
        "formula_scope": "COMPARISON_TEXT",
        "operation_verified": False,
    }


def reference_candidates(body):
    """Localiza referencias expresas sin validar su identidad."""

    sample = body[:MAX_REFERENCE_CHARACTERS]

    references = []

    for match in ARTICLE_REFERENCE.finditer(sample):

        references.append({
            "label": match.group(1),
            "matched_text": match.group(0),
            "relative_start": match.start(),
            "relative_end": match.end(),
            "reference_verified": False,
        })

    return references


def reproduction_indicators(body):

    sample = comparison_text(
        body[:MAX_FORMULA_CHARACTERS]
    )

    return {
        "explicit_reproduction_formula": bool(
            REPRODUCTION_FORMULA.search(sample)
        ),
        "legal_instrument_mentioned": bool(
            LEGAL_INSTRUMENT_PATTERN.search(sample)
        ),
        "colon_present": ":" in sample,
    }


def heading_features(record, index):

    headings = record["headings"]
    heading = headings[index]

    start = heading["offset"]

    end = (
        headings[index + 1]["offset"]
        if index + 1 < len(headings)
        else len(record["text"])
    )

    if not 0 <= start < end <= len(record["text"]):
        raise ValueError("INVALID_HEADING_INTERVAL")

    fragment = record["text"][start:end]

    body = record["text"][
        heading["end_offset"]:end
    ]

    prefix = heading["matched_text"]

    explicit_quote = any(
        character in prefix
        for character in ('"', "'", "“", "«")
    )

    operation = operation_candidate(body)

    references = reference_candidates(body)

    indicators = reproduction_indicators(body)

    result = {
        "document_sha256": record["document_sha256"],
        "representation_sha256":
            record["representation_sha256"],
        "page": record["page"],
        "method": record["method"],
        "visibility": record["visibility"],
        "heading_index": index,
        "label": heading["label"],
        "explicit_numeric":
            heading["explicit_numeric"],
        "ambiguous_label":
            heading["ambiguous_label"],
        "start_offset": start,
        "end_offset": end,
        "heading_end_offset":
            heading["end_offset"],
        "matched_heading": prefix,
        "fragment": fragment,
        "fragment_sha256":
            dr.digest_text(fragment),
        "explicit_quote_prefix":
            explicit_quote,
        "operation_candidate":
            operation,
        "reference_candidates":
            references,
        "reproduction_indicators":
            indicators,
        "classification": None,
        "classification_reason": None,
        "parent_heading_index": None,
        "parent_label": None,
        "candidate_boundary_only": True,
        **structure_safeguards(),
    }

    return result


def classify_representation(record):
    """Clasifica encabezados sin seleccionar una representacion."""

    if not dr.verify_representation(record):
        raise ValueError("INVALID_REPRESENTATION")

    features = [
        heading_features(record, index)
        for index in range(len(record["headings"]))
    ]

    active_parent = None

    for item in features:

        operation = item[
            "operation_candidate"
        ]["operation"]

        if item["ambiguous_label"]:

            item["classification"] = (
                "AMBIGUOUS_HEADING"
            )

            item["classification_reason"] = (
                "NON_NUMERIC_OR_UNCERTAIN_LABEL"
            )

            active_parent = None

            continue

        if item["explicit_quote_prefix"]:

            item["classification"] = (
                "REPRODUCED_HEADING_CANDIDATE"
            )

            item["classification_reason"] = (
                "EXPLICIT_QUOTATION_PREFIX"
            )

            if active_parent is not None:

                item["parent_heading_index"] = (
                    active_parent["heading_index"]
                )

                item["parent_label"] = (
                    active_parent["label"]
                )

            continue

        if operation is not None:

            if active_parent is not None:

                parent_references = {
                    reference["label"]
                    for reference in active_parent[
                        "reference_candidates"
                    ]
                }

                if item["label"] in parent_references:

                    item["classification"] = (
                        "INDETERMINATE_HEADING"
                    )

                    item["classification_reason"] = (
                        "AMENDING_FORMULA_AND_PARENT_REFERENCE"
                    )

                    active_parent = None

                    continue

            item["classification"] = (
                "OWN_HEADING_CANDIDATE"
            )

            item["classification_reason"] = (
                "EXPLICIT_LEGISLATIVE_OPERATION"
            )

            if operation in {
                "MODIFICATION",
                "ADDITION",
                "SUBSTITUTION",
                "AMENDMENT",
            }:

                active_parent = item

            else:

                active_parent = None

            continue

        if active_parent is not None:

            parent_references = {
                reference["label"]
                for reference in active_parent[
                    "reference_candidates"
                ]
            }

            indicators = active_parent[
                "reproduction_indicators"
            ]

            if (
                item["label"] in parent_references
                and indicators[
                    "explicit_reproduction_formula"
                ]
                and indicators[
                    "legal_instrument_mentioned"
                ]
            ):

                item["classification"] = (
                    "REPRODUCED_HEADING_CANDIDATE"
                )

                item["classification_reason"] = (
                    "PARENT_REFERENCE_AND_REPRODUCTION_FORMULA"
                )

                item["parent_heading_index"] = (
                    active_parent["heading_index"]
                )

                item["parent_label"] = (
                    active_parent["label"]
                )

                continue

        item["classification"] = (
            "INDETERMINATE_HEADING"
        )

        item["classification_reason"] = (
            "INSUFFICIENT_SCOPE_EVIDENCE"
        )

        active_parent = None

    for item in features:

        item["classification_sha256"] = (
            dr.canonical_digest(item)
        )

    own_labels = [
        int(item["label"])
        for item in features
        if item["classification"] == (
            "OWN_HEADING_CANDIDATE"
        )
    ]

    counts = Counter(own_labels)

    duplicate_own_labels = sorted(
        label
        for label, count in counts.items()
        if count > 1
    )

    inversions = [
        {
            "previous_label": previous,
            "next_label": following,
        }
        for previous, following in zip(
            own_labels, own_labels[1:]
        )
        if following < previous
    ]

    result = {
        "structure_version": STRUCTURE_VERSION,
        "document_sha256":
            record["document_sha256"],
        "representation_sha256":
            record["representation_sha256"],
        "page": record["page"],
        "method": record["method"],
        "visibility": record["visibility"],
        "headings": features,
        "classification_counts": dict(Counter(
            item["classification"]
            for item in features
        )),
        "own_heading_candidate_sequence":
            own_labels,
        "duplicate_own_labels":
            duplicate_own_labels,
        "own_heading_inversions":
            inversions,
        "selected_method": None,
        "status": (
            "STRUCTURAL_CONFLICT"
            if duplicate_own_labels or inversions
            else "DOCUMENTARY_REVIEW_REQUIRED"
            if features
            else "INSUFFICIENT_STRUCTURAL_EVIDENCE"
        ),
        **structure_safeguards(),
    }

    result["structure_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def verify_structure(result, record):

    try:

        return result == classify_representation(
            record
        )

    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ):

        return False


def compare_structure_bundle(records):

    metadata = ds.validate_page_bundle(records)

    structures = [
        classify_representation(record)
        for record in records
    ]

    labels = sorted({
        item["label"]
        for structure in structures
        for item in structure["headings"]
    })

    comparisons = []

    for label in labels:

        observations = []

        for structure in structures:

            matches = [
                item
                for item in structure["headings"]
                if item["label"] == label
            ]

            observations.append({
                "method": structure["method"],
                "count": len(matches),
                "classifications": [
                    item["classification"]
                    for item in matches
                ],
                "classification_sha256": [
                    item["classification_sha256"]
                    for item in matches
                ],
            })

        signatures = {
            (
                observation["count"],
                tuple(
                    observation["classifications"]
                ),
            )
            for observation in observations
        }

        comparisons.append({
            "label": label,
            "observations": observations,
            "classification_conflict":
                len(signatures) > 1,
            "scope_verified": False,
            "independent_source_corroboration":
                False,
        })

    result = {
        **metadata,
        "structure_version": STRUCTURE_VERSION,
        "structures": structures,
        "label_comparisons": comparisons,
        "classification_conflict_count": sum(
            item["classification_conflict"]
            for item in comparisons
        ),
        "selected_method": None,
        "status": (
            "STRUCTURAL_CONFLICT"
            if any(
                item["classification_conflict"]
                for item in comparisons
            )
            or any(
                structure["status"]
                == "STRUCTURAL_CONFLICT"
                for structure in structures
            )
            else "DOCUMENTARY_REVIEW_REQUIRED"
        ),
        **structure_safeguards(),
    }

    result["bundle_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def verify_structure_bundle(result, records):

    try:

        return result == compare_structure_bundle(
            records
        )

    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ):

        return False
