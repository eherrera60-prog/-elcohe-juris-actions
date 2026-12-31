"""Analisis contextual y continuidad documental provisional.

No modifica documentos ni corrige OCR.
No selecciona automaticamente texto normativo.
No certifica estructura, vigencia o identidad legislativa.
"""

from collections import Counter
import re

import documentary_reconstruction_165 as dr
import documentary_selection_165 as ds
import documentary_legislative_structure_165 as ls


CONTEXT_VERSION = "1.0.0"

MAX_CONTEXT = 600

MAX_BOUNDARY_CONTEXT = 400

AMENDING_OPERATIONS = {
    "MODIFICATION",
    "ADDITION",
    "SUBSTITUTION",
    "AMENDMENT",
}

EXTENDED_OPERATIONS = (
    (
        "MODIFICATION",
        r"^se\s+modifica(?:n)?\b",
    ),
    (
        "ADDITION",
        r"^se\s+(?:agrega|adiciona|incorpora|añade|anade)"
        r"(?:n)?\b",
    ),
    (
        "SUBSTITUTION",
        r"^se\s+(?:sustituye|reemplaza)(?:n)?\b",
    ),
    (
        "REPEAL",
        r"^(?:"
        r"queda(?:n)?\s+derogad[oa]s?"
        r"|deroga(?:n)?se"
        r"|se\s+deroga(?:n)?"
        r")\b",
    ),
    (
        "AMENDMENT",
        r"^(?:el\s+)?art[ií]culo\s+\d+"
        r".{0,120}?\bqueda\s+enmendad[oa]\b",
    ),
    (
        "TRANSITIONAL",
        r"^(?:"
        r"los\s+plazos\s+establecidos"
        r"|las\s+disposiciones\s+transitorias"
        r"|disposici[oó]n\s+transitoria"
        r")\b",
    ),
    (
        "ENTRY_INTO_FORCE",
        r"^(?:"
        r"la\s+presente\s+ley\s+entrar"
        r"|esta\s+ley\s+entrar"
        r"|la\s+presente\s+ley\s+regir"
        r")",
    ),
)

CONTINUATION_PREFIX = re.compile(
    r"^(?:"
    r"y|o|de|del|que|en|por|para|"
    r"con|sin|al|la|las|los|el"
    r")\b",
    re.IGNORECASE,
)

CLOSURE_PATTERN = re.compile(
    r"\b(?:"
    r"dada\s+en\s+la\s+sala"
    r"|dado\s+en\s+la\s+sala"
    r"|promulgo\s+la\s+presente"
    r")\b",
    re.IGNORECASE,
)


def contextual_safeguards():

    return {
        **ls.structure_safeguards(),
        "contextual_scope_verified": False,
        "continuity_verified": False,
        "boundary_verified": False,
        "article_recovery_complete": False,
        "automatic_text_join": False,
        "automatic_contextual_selection": False,
        "engine_integration_authorized": False,
    }


def normalized(text):

    return ds.normalized_comparison_text(text)


def operation_evidence(body):

    if not isinstance(body, str):
        raise ValueError("INVALID_BODY")

    sample = normalized(
        re.sub(
            r"^[\s.,:;—–-]+",
            "",
            body[:MAX_CONTEXT],
        )
    )

    for operation, pattern in EXTENDED_OPERATIONS:

        match = re.match(
            pattern,
            sample,
            re.IGNORECASE,
        )

        if match:

            return {
                "operation": operation,
                "matched_formula": match.group(0),
                "operation_verified": False,
            }

    previous = ls.operation_candidate(body)

    return {
        "operation": previous["operation"],
        "matched_formula": previous["matched_formula"],
        "operation_verified": False,
    }


def contextual_classification(record, structure):

    if not dr.verify_representation(record):
        raise ValueError("INVALID_REPRESENTATION")

    if not ls.verify_structure(structure, record):
        raise ValueError("INVALID_STRUCTURE")

    results = []

    active_parent = None

    for original in structure["headings"]:

        body = record["text"][
            original["heading_end_offset"]:
            original["end_offset"]
        ]

        operation = operation_evidence(body)

        operation_name = operation["operation"]

        label = original["label"]

        quoted = original["explicit_quote_prefix"]

        parent_match = False

        parent_formula = False

        parent_instrument = False

        if active_parent is not None:

            parent_match = label in (
                active_parent["reference_labels"]
            )

            parent_formula = active_parent[
                "explicit_reproduction_formula"
            ]

            parent_instrument = active_parent[
                "legal_instrument_mentioned"
            ]

        contextual_parent_support = (
            active_parent is not None
            and parent_match
            and parent_instrument
            and (parent_formula or quoted)
        )

        parent_index = None

        parent_label = None

        if original["ambiguous_label"]:

            classification = "AMBIGUOUS_HEADING"

            reason = "UNCERTAIN_LABEL_PRESERVED"

            active_parent = None

        elif operation_name and contextual_parent_support:

            classification = "INDETERMINATE_HEADING"

            reason = "COMPETING_OWN_AND_REPRODUCED_SIGNALS"

            active_parent = None

        elif operation_name and quoted:

            classification = "INDETERMINATE_HEADING"

            reason = "OPERATION_WITH_UNRESOLVED_QUOTATION"

            active_parent = None

        elif operation_name:

            classification = "OWN_HEADING_CANDIDATE"

            reason = "EXPLICIT_CONTEXTUAL_OPERATION"

        elif contextual_parent_support:

            classification = "REPRODUCED_HEADING_CANDIDATE"

            reason = "REFERENCE_AND_CONTEXTUAL_SUPPORT"

            parent_index = active_parent[
                "heading_index"
            ]

            parent_label = active_parent["label"]

        elif quoted:

            classification = "INDETERMINATE_HEADING"

            reason = "ISOLATED_QUOTATION_INSUFFICIENT"

            active_parent = None

        else:

            classification = "INDETERMINATE_HEADING"

            reason = "INSUFFICIENT_CONTEXTUAL_EVIDENCE"

            active_parent = None

        references = ls.reference_candidates(body)

        indicators = ls.reproduction_indicators(body)

        item = {
            "document_sha256": record["document_sha256"],
            "representation_sha256":
                record["representation_sha256"],
            "previous_classification_sha256":
                original["classification_sha256"],
            "visibility": record["visibility"],
            "page": record["page"],
            "method": record["method"],
            "heading_index": original["heading_index"],
            "label": label,
            "start_offset": original["start_offset"],
            "end_offset": original["end_offset"],
            "fragment_sha256": original["fragment_sha256"],
            "previous_classification":
                original["classification"],
            "classification": classification,
            "reason": reason,
            "operation": operation,
            "quotation_signal": quoted,
            "reference_labels": [
                reference["label"]
                for reference in references
            ],
            "explicit_reproduction_formula":
                indicators["explicit_reproduction_formula"],
            "legal_instrument_mentioned":
                indicators["legal_instrument_mentioned"],
            "parent_heading_index": parent_index,
            "parent_label": parent_label,
            **contextual_safeguards(),
        }

        if classification == "OWN_HEADING_CANDIDATE":

            active_parent = (
                item
                if operation_name in AMENDING_OPERATIONS
                else None
            )

        item["contextual_heading_sha256"] = (
            dr.canonical_digest(item)
        )

        results.append(item)

    own_labels = [
        int(item["label"])
        for item in results
        if item["classification"] == (
            "OWN_HEADING_CANDIDATE"
        )
    ]

    duplicates = sorted(
        label
        for label, count in Counter(own_labels).items()
        if count > 1
    )

    inversions = [
        [left, right]
        for left, right in zip(
            own_labels,
            own_labels[1:],
        )
        if right < left
    ]

    result = {
        "context_version": CONTEXT_VERSION,
        "document_sha256": record["document_sha256"],
        "representation_sha256":
            record["representation_sha256"],
        "previous_structure_sha256":
            structure["structure_sha256"],
        "visibility": record["visibility"],
        "page": record["page"],
        "method": record["method"],
        "headings": results,
        "own_heading_sequence": own_labels,
        "duplicates": duplicates,
        "inversions": inversions,
        "classification_counts": dict(Counter(
            item["classification"]
            for item in results
        )),
        "selected_method": None,
        "status": (
            "STRUCTURAL_CONFLICT"
            if duplicates or inversions
            else "DOCUMENTARY_REVIEW_REQUIRED"
            if results
            else "INSUFFICIENT_STRUCTURAL_EVIDENCE"
        ),
        **contextual_safeguards(),
    }

    result["contextual_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def verify_contextual(result, record, structure):

    try:

        return result == contextual_classification(
            record,
            structure,
        )

    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ):

        return False


def interval_evidence(record, contextual, structure):

    if not verify_contextual(
        contextual,
        record,
        structure,
    ):

        raise ValueError("INVALID_CONTEXTUAL_STRUCTURE")

    headings = contextual["headings"]

    intervals = []

    for index, item in enumerate(headings):

        if item["classification"] != (
            "OWN_HEADING_CANDIDATE"
        ):

            continue

        end = len(record["text"])

        unresolved = []

        reproduced = []

        following = None

        for candidate in headings[index + 1:]:

            if candidate["classification"] == (
                "OWN_HEADING_CANDIDATE"
            ):

                following = candidate

                end = candidate["start_offset"]

                break

            if (
                candidate["classification"]
                == "REPRODUCED_HEADING_CANDIDATE"
                and candidate["parent_heading_index"]
                == item["heading_index"]
            ):

                reproduced.append(
                    candidate["heading_index"]
                )

            else:

                unresolved.append(
                    candidate["heading_index"]
                )

        start = item["start_offset"]

        fragment = record["text"][start:end]

        if contextual["status"] == "STRUCTURAL_CONFLICT":

            status = "STRUCTURAL_CONFLICT"

        elif unresolved:

            status = "UNRESOLVED_INTERNAL_BOUNDARY"

        elif following is None:

            status = "OPEN_PAGE_BOUNDARY"

        elif int(following["label"]) != int(item["label"]) + 1:

            status = "NONADJACENT_HEADING_REVIEW"

        else:

            status = "CONTEXTUAL_INTERVAL_CANDIDATE"

        interval = {
            "document_sha256": record["document_sha256"],
            "representation_sha256":
                record["representation_sha256"],
            "visibility": record["visibility"],
            "page": record["page"],
            "method": record["method"],
            "label": item["label"],
            "start_offset": start,
            "end_offset": end,
            "interval_sha256": dr.digest_text(fragment),
            "following_label": (
                following["label"]
                if following is not None
                else None
            ),
            "reproduced_heading_indices": reproduced,
            "unresolved_heading_indices": unresolved,
            "status": status,
            **contextual_safeguards(),
        }

        interval["evidence_sha256"] = (
            dr.canonical_digest(interval)
        )

        intervals.append(interval)

    return intervals


def boundary_signals(left_text, right_text):

    left = left_text.rstrip()

    right = right_text.lstrip()

    if not left or not right:

        return {
            "nonempty": False,
            "left_open_punctuation": False,
            "right_lowercase": False,
            "right_connector": False,
            "left_hyphen": False,
            "closure_signal": False,
        }

    return {
        "nonempty": True,
        "left_open_punctuation":
            left[-1] not in ".!?;:",
        "right_lowercase":
            right[0].islower(),
        "right_connector": bool(
            CONTINUATION_PREFIX.match(right)
        ),
        "left_hyphen":
            left.endswith(("-", "–", "—")),
        "closure_signal": bool(
            CLOSURE_PATTERN.search(
                normalized(right[:MAX_BOUNDARY_CONTEXT])
            )
        ),
    }


def inspect_continuity(
    left,
    right,
    left_structure,
    right_structure,
    left_context,
    right_context,
):

    if not verify_contextual(
        left_context,
        left,
        left_structure,
    ):

        raise ValueError("INVALID_LEFT_CONTEXT")

    if not verify_contextual(
        right_context,
        right,
        right_structure,
    ):

        raise ValueError("INVALID_RIGHT_CONTEXT")

    if (
        left["document_sha256"]
        != right["document_sha256"]
        or left["visibility"] != right["visibility"]
        or left["method"] != right["method"]
        or right["page"] != left["page"] + 1
    ):

        raise ValueError("INCOMPATIBLE_PAGE_TRANSITION")

    left_headings = left_context["headings"]

    right_headings = right_context["headings"]

    left_start = (
        left_headings[-1]["start_offset"]
        if left_headings
        else 0
    )

    right_end = (
        right_headings[0]["start_offset"]
        if right_headings
        else len(right["text"])
    )

    left_tail = left["text"][left_start:]

    right_prefix = right["text"][:right_end]

    signals = boundary_signals(
        left_tail,
        right_prefix,
    )

    if (
        left_context["status"] == "STRUCTURAL_CONFLICT"
        or right_context["status"] == "STRUCTURAL_CONFLICT"
    ):

        status = "STRUCTURAL_CONFLICT"

    elif not signals["nonempty"]:

        status = "INSUFFICIENT_BOUNDARY_EVIDENCE"

    elif signals["closure_signal"]:

        status = "LEGISLATIVE_CLOSURE_REVIEW"

    elif (
        signals["left_open_punctuation"]
        and (
            signals["right_lowercase"]
            or signals["right_connector"]
            or signals["left_hyphen"]
        )
    ):

        status = "CONTINUITY_SIGNAL_CANDIDATE"

    else:

        status = "BOUNDARY_REVIEW_REQUIRED"

    result = {
        "document_sha256": left["document_sha256"],
        "visibility": left["visibility"],
        "method": left["method"],
        "left_page": left["page"],
        "right_page": right["page"],
        "left_representation_sha256":
            left["representation_sha256"],
        "right_representation_sha256":
            right["representation_sha256"],
        "left_contextual_sha256":
            left_context["contextual_sha256"],
        "right_contextual_sha256":
            right_context["contextual_sha256"],
        "left_interval": [
            left_start,
            len(left["text"]),
        ],
        "right_interval": [
            0,
            right_end,
        ],
        "left_tail_sha256":
            dr.digest_text(left_tail),
        "right_prefix_sha256":
            dr.digest_text(right_prefix),
        "signals": signals,
        "status": status,
        "parent_article_assigned": None,
        "joined_text": None,
        **contextual_safeguards(),
    }

    result["transition_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def compare_contextual(records, structures):

    ds.validate_page_bundle(records)

    if len(records) != len(structures):

        raise ValueError("STRUCTURE_COUNT_MISMATCH")

    by_method = {
        item["method"]: item
        for item in structures
    }

    if len(by_method) != len(structures):

        raise ValueError("DUPLICATE_STRUCTURE_METHOD")

    contexts = []

    for record in records:

        structure = by_method.get(record["method"])

        if structure is None:

            raise ValueError("MISSING_STRUCTURE")

        contexts.append(
            contextual_classification(
                record,
                structure,
            )
        )

    labels = sorted({
        item["label"]
        for context in contexts
        for item in context["headings"]
    })

    comparisons = []

    for label in labels:

        observations = []

        for context in contexts:

            matches = [
                item
                for item in context["headings"]
                if item["label"] == label
            ]

            observations.append({
                "method": context["method"],
                "classifications": [
                    item["classification"]
                    for item in matches
                ],
                "operations": [
                    item["operation"]["operation"]
                    for item in matches
                ],
                "parents": [
                    item["parent_label"]
                    for item in matches
                ],
                "heading_hashes": [
                    item["contextual_heading_sha256"]
                    for item in matches
                ],
            })

        signatures = {
            (
                tuple(item["classifications"]),
                tuple(item["operations"]),
                tuple(item["parents"]),
            )
            for item in observations
        }

        comparisons.append({
            "label": label,
            "observations": observations,
            "contextual_conflict":
                len(signatures) > 1,
            "scope_verified": False,
        })

    result = {
        "context_version": CONTEXT_VERSION,
        "document_sha256": records[0]["document_sha256"],
        "page": records[0]["page"],
        "visibility": records[0]["visibility"],
        "contexts": contexts,
        "comparisons": comparisons,
        "conflict_count": sum(
            item["contextual_conflict"]
            for item in comparisons
        ),
        "selected_method": None,
        "status": (
            "STRUCTURAL_CONFLICT"
            if any(
                item["contextual_conflict"]
                for item in comparisons
            )
            or any(
                item["status"] == "STRUCTURAL_CONFLICT"
                for item in contexts
            )
            else "DOCUMENTARY_REVIEW_REQUIRED"
        ),
        **contextual_safeguards(),
    }

    result["contextual_bundle_sha256"] = (
        dr.canonical_digest(result)
    )

    return result
