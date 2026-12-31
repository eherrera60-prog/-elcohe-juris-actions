"""Selector conservador de evidencia documental.

No sustituye el OCR almacenado.
No certifica disposiciones normativas.
No modifica documentos ni indices persistentes.
"""

from collections import Counter
from itertools import combinations
import re
import unicodedata

import documentary_reconstruction_165 as dr


SELECTION_VERSION = "1.0.0"

MAX_FRAGMENT_CHARACTERS = 12000

METHOD_ORDER = (
    "STORED_RAW_TEXT",
    "STORED_PREPARED_TEXT",
    "PYPDF_DEFAULT",
    "PYPDF_LAYOUT",
)

METHOD_FAMILIES = {
    "STORED_RAW_TEXT": "STORED_OCR",
    "STORED_PREPARED_TEXT": "STORED_OCR",
    "PYPDF_DEFAULT": "PDF_EXTRACTION",
    "PYPDF_LAYOUT": "PDF_EXTRACTION",
}


def selection_safeguards():
    return {
        **dr.safeguards(),
        "heading_scope_verified": False,
        "heading_content_association_verified": False,
        "cross_page_continuity_verified": False,
        "independent_source_corroboration": False,
        "article_recovery_complete": False,
        "automatic_text_join": False,
        "engine_integration_authorized": False,
    }


def normalized_comparison_text(text):
    """Normalizacion exclusiva para comparacion.

    No altera ni sustituye el fragmento original.
    """

    if not isinstance(text, str):
        raise ValueError("INVALID_TEXT")

    text = unicodedata.normalize("NFC", text)

    return re.sub(r"\s+", " ", text).strip()


def validate_page_bundle(records):

    if not isinstance(records, list) or not records:
        raise ValueError("INVALID_PAGE_BUNDLE")

    if len(records) > len(METHOD_ORDER):
        raise ValueError("TOO_MANY_REPRESENTATIONS")

    methods = set()
    first = records[0]

    for record in records:

        if not dr.verify_representation(record):
            raise ValueError("INVALID_REPRESENTATION")

        for field in (
            "document_sha256",
            "page",
            "visibility",
        ):

            if record[field] != first[field]:
                raise ValueError(
                    "INCOMPATIBLE_REPRESENTATIONS"
                )

        method = record["method"]

        if method in methods:
            raise ValueError("DUPLICATE_METHOD")

        methods.add(method)

    return {
        "document_sha256": first["document_sha256"],
        "page": first["page"],
        "visibility": first["visibility"],
    }


def verify_reconstruction(result):
    """Comprueba integridad interna y coherencia derivada.

    No autentica el documento ni concede acceso.
    """

    try:

        if not isinstance(result, dict):
            return False

        payload = dict(result)

        recorded = payload.pop(
            "reconstruction_sha256"
        )

        if dr.canonical_digest(payload) != recorded:
            return False

        for key, value in dr.safeguards().items():

            if result.get(key) is not value:
                return False

        if result.get("selected_method") is not None:
            return False

        if result.get(
            "cross_page_continuity_verified"
        ) is not False:
            return False

        pages = result["pages"]

        if type(result["page_count"]) is not int:
            return False

        if not 1 <= result["page_count"] <= (
            dr.MAX_DOCUMENT_PAGES
        ):
            return False

        if len(pages) != result["page_count"]:
            return False

        previous = {}
        expected_transitions = []

        for number, page in enumerate(
            pages, start=1
        ):

            if page["page"] != number:
                return False

            if page.get("selected_method") is not None:
                return False

            for key, value in dr.safeguards().items():

                if page.get(key) is not value:
                    return False

            records = page["representations"]

            metadata = validate_page_bundle(records)

            if metadata["page"] != number:
                return False

            if metadata["document_sha256"] != (
                result["document_sha256"]
            ):
                return False

            if metadata["visibility"] != (
                result["visibility"]
            ):
                return False

            if page["visibility"] != result["visibility"]:
                return False

            expected_comparisons = [
                dr.compare_representations(
                    records[0], other
                )
                for other in records[1:]
            ]

            if page["comparisons"] != (
                expected_comparisons
            ):
                return False

            current = {
                record["method"]: record
                for record in records
            }

            for method in METHOD_ORDER:

                if method in previous and method in current:

                    expected_transitions.append(
                        dr.inspect_page_transition(
                            previous[method],
                            current[method],
                        )
                    )

            previous = current

        if result["page_transitions"] != (
            expected_transitions
        ):
            return False

        return True

    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        AttributeError,
    ):

        return False


def fragment_candidate(
    record,
    target,
    following,
):
    """Extrae un intervalo literal dentro de una pagina.

    No presupone que los encabezados sean articulos
    propios del instrumento legislativo.
    """

    if not dr.verify_representation(record):
        raise ValueError("INVALID_REPRESENTATION")

    if type(target) is not int or target < 1:
        raise ValueError("INVALID_TARGET")

    if type(following) is not int:
        raise ValueError("INVALID_FOLLOWING")

    if following != target + 1:
        raise ValueError("NONCONSECUTIVE_TARGETS")

    result = {
        "document_sha256": record["document_sha256"],
        "page": record["page"],
        "visibility": record["visibility"],
        "method": record["method"],
        "method_family": METHOD_FAMILIES[
            record["method"]
        ],
        "representation_sha256":
            record["representation_sha256"],
        "target_label": target,
        "following_label": following,
        "fragment": None,
        "start_offset": None,
        "end_offset": None,
        "fragment_sha256": None,
        "comparison_sha256": None,
        "status": None,
        **selection_safeguards(),
    }

    def finish(status):

        result["status"] = status

        result["candidate_sha256"] = (
            dr.canonical_digest(result)
        )

        return result

    if not record["text"].strip():

        return finish(
            "INSUFFICIENT_STRUCTURAL_EVIDENCE"
        )

    headings = record["headings"]

    starts = [
        heading
        for heading in headings
        if heading["explicit_numeric"]
        and int(heading["label"]) == target
    ]

    ends = [
        heading
        for heading in headings
        if heading["explicit_numeric"]
        and int(heading["label"]) == following
    ]

    if len(starts) > 1 or len(ends) > 1:

        return finish(
            "AMBIGUOUS_BOUNDARY"
        )

    if not starts:

        return finish(
            "TARGET_NOT_LOCATED"
        )

    if not ends:

        return finish(
            "FOLLOWING_BOUNDARY_NOT_LOCATED"
        )

    start = starts[0]["offset"]
    end = ends[0]["offset"]

    if end <= start:

        return finish(
            "REVERSED_BOUNDARY"
        )

    internal = [
        heading
        for heading in headings
        if start < heading["offset"] < end
    ]

    if internal:

        return finish(
            "INTERVENING_HEADING_REVIEW_REQUIRED"
        )

    fragment = record["text"][start:end]

    if len(fragment) > MAX_FRAGMENT_CHARACTERS:

        return finish(
            "FRAGMENT_LIMIT_EXCEEDED"
        )

    body = record["text"][
        starts[0]["end_offset"]:end
    ]

    if not any(character.isalpha() for character in body):

        return finish(
            "INSUFFICIENT_FRAGMENT_CONTENT"
        )

    normalized = normalized_comparison_text(fragment)

    result.update({
        "fragment": fragment,
        "start_offset": start,
        "end_offset": end,
        "fragment_sha256":
            dr.digest_text(fragment),
        "comparison_sha256":
            dr.digest_text(normalized),
    })

    return finish(
        "BOUNDED_FRAGMENT_CANDIDATE"
    )


def compare_fragments(left, right):

    for field in (
        "document_sha256",
        "page",
        "visibility",
        "target_label",
        "following_label",
    ):

        if left[field] != right[field]:
            raise ValueError(
                "INCOMPATIBLE_FRAGMENTS"
            )

    if (
        left["status"] != "BOUNDED_FRAGMENT_CANDIDATE"
        or right["status"] != "BOUNDED_FRAGMENT_CANDIDATE"
    ):
        raise ValueError(
            "UNBOUNDED_FRAGMENT"
        )

    literal_match = (
        left["fragment"] == right["fragment"]
    )

    normalized_match = (
        normalized_comparison_text(
            left["fragment"]
        )
        == normalized_comparison_text(
            right["fragment"]
        )
    )

    return {
        "left_method": left["method"],
        "right_method": right["method"],
        "left_candidate_sha256":
            left["candidate_sha256"],
        "right_candidate_sha256":
            right["candidate_sha256"],
        "literal_match": literal_match,
        "normalized_match": normalized_match,
        "different_method_families": (
            left["method_family"]
            != right["method_family"]
        ),
        "independent_source_corroboration": False,
    }


def select_fragment(
    records,
    target,
    following,
):
    """Selecciona un candidato estructural conservador.

    La seleccion no constituye recuperacion juridica
    completa ni autorizacion de integracion.
    """

    metadata = validate_page_bundle(records)

    candidates = [
        fragment_candidate(
            record,
            target,
            following,
        )
        for record in records
    ]

    bounded = [
        candidate
        for candidate in candidates
        if candidate["status"] == (
            "BOUNDED_FRAGMENT_CANDIDATE"
        )
    ]

    comparisons = [
        compare_fragments(left, right)
        for left, right in combinations(bounded, 2)
    ]

    result = {
        **metadata,
        "target_label": target,
        "following_label": following,
        "selection_version": SELECTION_VERSION,
        "candidate_count": len(candidates),
        "bounded_candidate_count": len(bounded),
        "candidate_statuses": dict(Counter(
            candidate["status"]
            for candidate in candidates
        )),
        "candidates": candidates,
        "comparisons": comparisons,
        "selected_candidate": None,
        "selected_method": None,
        "structural_candidate_selected": False,
        "selection_reason": None,
        "status": None,
        **selection_safeguards(),
    }

    def finish(status, reason):

        result["status"] = status
        result["selection_reason"] = reason

        result["selection_sha256"] = (
            dr.canonical_digest(result)
        )

        return result

    methods = {
        record["method"]
        for record in records
    }

    if methods != set(METHOD_ORDER):

        return finish(
            "SELECTION_ABSTAINED",
            "INCOMPLETE_REPRESENTATION_SET",
        )

    blocking_statuses = {
        "AMBIGUOUS_BOUNDARY",
        "REVERSED_BOUNDARY",
        "INTERVENING_HEADING_REVIEW_REQUIRED",
        "FRAGMENT_LIMIT_EXCEEDED",
        "INSUFFICIENT_FRAGMENT_CONTENT",
    }

    if any(
        candidate["status"] in blocking_statuses
        for candidate in candidates
    ):

        return finish(
            "SELECTION_ABSTAINED",
            "UNRESOLVED_BOUNDARY_CONFLICT",
        )

    if len(bounded) < 2:

        return finish(
            "SELECTION_ABSTAINED",
            "INSUFFICIENT_BOUNDED_CANDIDATES",
        )

    if any(
        not comparison["normalized_match"]
        for comparison in comparisons
    ):

        return finish(
            "SELECTION_ABSTAINED",
            "FRAGMENT_CONTENT_CONFLICT",
        )

    families = {
        candidate["method_family"]
        for candidate in bounded
    }

    if len(families) < 2:

        return finish(
            "SELECTION_ABSTAINED",
            "SINGLE_METHOD_FAMILY",
        )

    if len(bounded) != len(METHOD_ORDER):

        return finish(
            "SELECTION_ABSTAINED",
            "INCOMPLETE_BOUNDARY_AGREEMENT",
        )

    selected = min(
        bounded,
        key=lambda candidate: METHOD_ORDER.index(
            candidate["method"]
        ),
    )

    result.update({
        "selected_candidate": selected,
        "selected_method": selected["method"],
        "structural_candidate_selected": True,
    })

    return finish(
        "STRUCTURAL_CANDIDATE_SELECTED",
        "BOUNDED_CONTENT_AGREEMENT_PENDING_REVIEW",
    )


def verify_selection(result, records):
    """Reproduce la decision a partir de sus entradas."""

    try:

        expected = select_fragment(
            records,
            result["target_label"],
            result["following_label"],
        )

        return result == expected

    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
    ):

        return False
