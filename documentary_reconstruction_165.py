"""Reconstruccion documental conservadora y trazable.

El componente no concede permisos, no certifica
contenido juridico y no selecciona automaticamente
representaciones para el motor normativo.
"""

from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import re

import pypdf
from pypdf import PdfReader


RECONSTRUCTION_VERSION = "1.0.1"

MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_PAGES = 500
MAX_PAGE_CHARACTERS = 250000

METHODS = (
    "STORED_RAW_TEXT",
    "STORED_PREPARED_TEXT",
    "PYPDF_DEFAULT",
    "PYPDF_LAYOUT",
)

HEADING_PATTERN = re.compile(
    r"(?im)^[ \t]*[^\w\n]{0,8}"
    r"art[.,]?[ \t]+"
    r"([0-9]{1,4}|[$|Il])"
    r"(?=[ \t]*[.,:—–-])"
)


def digest_bytes(value):
    return sha256(value).hexdigest()


def digest_text(value):
    return digest_bytes(value.encode("utf-8"))


def canonical_digest(value):
    return digest_text(json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ))


def safeguards():
    return {
        "review_required": True,
        "article_verified": False,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "literal_fidelity_verified": False,
        "legal_applicability_verified": False,
        "automatic_legal_certification": False,
        "automatic_selection": False,
        "external_transfer_authorized": False,
    }


def inspect_headings(text):
    if not isinstance(text, str):
        raise ValueError("INVALID_TEXT")

    headings = []

    for match in HEADING_PATTERN.finditer(text):

        label = match.group(1)

        numeric = (
            label.isascii()
            and label.isdigit()
        )

        headings.append({
            "label": label,
            "offset": match.start(),
            "end_offset": match.end(),
            "explicit_numeric": numeric,
            "ambiguous_label": not numeric,
            "matched_text": match.group(0),
        })

    return headings


def make_representation(
    *,
    document_sha256,
    page,
    method,
    text,
    visibility,
    extraction_status=None,
):
    if not isinstance(document_sha256, str):
        raise ValueError("INVALID_DOCUMENT_DIGEST")

    if not re.fullmatch(
        r"[0-9a-f]{64}", document_sha256
    ):
        raise ValueError("INVALID_DOCUMENT_DIGEST")

    if type(page) is not int or page < 1:
        raise ValueError("INVALID_PAGE")

    if method not in METHODS:
        raise ValueError("INVALID_METHOD")

    if visibility not in {"PUBLIC", "ADMIN"}:
        raise ValueError("INVALID_VISIBILITY")

    if not isinstance(text, str):
        raise ValueError("INVALID_TEXT")

    if len(text) > MAX_PAGE_CHARACTERS:
        raise ValueError("PAGE_TEXT_LIMIT_EXCEEDED")

    if extraction_status is None:

        extraction_status = (
            "TEXT_AVAILABLE"
            if text.strip()
            else "EMPTY_TEXT"
        )

    allowed = {
        "TEXT_AVAILABLE",
        "EMPTY_TEXT",
        "NO_CONTENT_STREAM",
    }

    if extraction_status not in allowed:
        raise ValueError("INVALID_EXTRACTION_STATUS")

    if (
        extraction_status == "TEXT_AVAILABLE"
    ) != bool(text.strip()):
        raise ValueError("INCONSISTENT_EXTRACTION_STATUS")

    if (
        extraction_status == "NO_CONTENT_STREAM"
        and (
            text != ""
            or not method.startswith("PYPDF_")
        )
    ):
        raise ValueError("INCONSISTENT_CONTENT_STREAM")

    headings = inspect_headings(text)

    numbers = [
        int(h["label"])
        for h in headings
        if h["explicit_numeric"]
    ]

    counts = Counter(numbers)

    record = {
        "document_sha256": document_sha256,
        "page": page,
        "method": method,
        "extractor_version": (
            pypdf.__version__
            if method.startswith("PYPDF_")
            else None
        ),
        "reconstruction_version":
            RECONSTRUCTION_VERSION,
        "visibility": visibility,
        "text": text,
        "text_sha256": digest_text(text),
        "characters": len(text),
        "extraction_status": extraction_status,
        "headings": headings,
        "numeric_sequence": numbers,
        "ambiguous_heading_count": sum(
            h["ambiguous_label"]
            for h in headings
        ),
        "repeated_numeric_labels": sorted(
            number
            for number, count in counts.items()
            if count > 1
        ),
        "heading_scope_verified": False,
        "status": (
            "STRUCTURAL_CANDIDATE"
            if text.strip()
            else "INSUFFICIENT_STRUCTURAL_EVIDENCE"
        ),
        **safeguards(),
    }

    record["representation_sha256"] = (
        canonical_digest(record)
    )

    return record


def verify_representation(record):
    """Verifica consistencia interna, no autenticidad."""

    try:

        expected = make_representation(
            document_sha256=record["document_sha256"],
            page=record["page"],
            method=record["method"],
            text=record["text"],
            visibility=record["visibility"],
            extraction_status=record["extraction_status"],
        )

        return record == expected

    except (KeyError, TypeError, ValueError):
        return False


def extract_page_representation(page, method):
    """Distingue ausencia de flujo, texto vacio y fallo.

    Las excepciones reales se propagan al llamador.
    No se transforman en extracciones exitosas.
    """

    if method not in {
        "PYPDF_DEFAULT",
        "PYPDF_LAYOUT",
    }:
        raise ValueError("INVALID_EXTRACTION_METHOD")

    contents = page.get_contents()

    if contents is None:

        return {
            "text": "",
            "extraction_status": "NO_CONTENT_STREAM",
        }

    if method == "PYPDF_DEFAULT":
        text = page.extract_text()
    else:
        text = page.extract_text(
            extraction_mode="layout"
        )

    if text is None:
        text = ""

    if not isinstance(text, str):
        raise ValueError("INVALID_EXTRACTED_TEXT")

    if len(text) > MAX_PAGE_CHARACTERS:
        raise ValueError("PAGE_TEXT_LIMIT_EXCEEDED")

    return {
        "text": text,
        "extraction_status": (
            "TEXT_AVAILABLE"
            if text.strip()
            else "EMPTY_TEXT"
        ),
    }


def compare_representations(left, right):

    if not verify_representation(left):
        raise ValueError("INVALID_LEFT_REPRESENTATION")

    if not verify_representation(right):
        raise ValueError("INVALID_RIGHT_REPRESENTATION")

    for field in (
        "document_sha256",
        "page",
        "visibility",
    ):

        if left[field] != right[field]:
            raise ValueError(
                "INCOMPATIBLE_REPRESENTATIONS"
            )

    a = left["numeric_sequence"]
    b = right["numeric_sequence"]

    ca = Counter(a)
    cb = Counter(b)

    common = {
        number
        for number in ca.keys() & cb.keys()
        if ca[number] == cb[number] == 1
    }

    order_a = [
        number for number in a
        if number in common
    ]

    order_b = [
        number for number in b
        if number in common
    ]

    order_conflict = order_a != order_b

    if (
        not left["text"].strip()
        or not right["text"].strip()
    ):
        status = "INSUFFICIENT_STRUCTURAL_EVIDENCE"

    elif (
        order_conflict
        or a != b
        or left["ambiguous_heading_count"]
        != right["ambiguous_heading_count"]
    ):
        status = "STRUCTURAL_CONFLICT"

    else:
        status = "DOCUMENTARY_REVIEW_REQUIRED"

    return {
        "status": status,
        "document_sha256": left["document_sha256"],
        "page": left["page"],
        "visibility": left["visibility"],
        "left_method": left["method"],
        "right_method": right["method"],
        "left_representation_sha256":
            left["representation_sha256"],
        "right_representation_sha256":
            right["representation_sha256"],
        "common_unique_labels": sorted(common),
        "left_common_order": order_a,
        "right_common_order": order_b,
        "relative_order_conflict": order_conflict,
        "labels_only_left": sorted(
            ca.keys() - cb.keys()
        ),
        "labels_only_right": sorted(
            cb.keys() - ca.keys()
        ),
        "text_identical": (
            left["text_sha256"]
            == right["text_sha256"]
        ),
        "heading_scope_verified": False,
        "heading_content_association_verified": False,
        "selected_method": None,
        **safeguards(),
    }


def inspect_page_transition(left, right):
    """Registra indicios entre paginas, sin unir textos."""

    if not verify_representation(left):
        raise ValueError("INVALID_LEFT_REPRESENTATION")

    if not verify_representation(right):
        raise ValueError("INVALID_RIGHT_REPRESENTATION")

    for field in (
        "document_sha256",
        "visibility",
        "method",
    ):
        if left[field] != right[field]:
            raise ValueError("INCOMPATIBLE_PAGE_TRANSITION")

    if right["page"] != left["page"] + 1:
        raise ValueError("NON_CONSECUTIVE_PAGES")

    a = left["numeric_sequence"]
    b = right["numeric_sequence"]

    last_label = a[-1] if a else None
    first_label = b[0] if b else None

    if (
        not left["text"].strip()
        or not right["text"].strip()
    ):
        status = "INSUFFICIENT_STRUCTURAL_EVIDENCE"

    elif last_label is None or first_label is None:
        status = "BOUNDARY_REVIEW_REQUIRED"

    elif first_label == last_label + 1:
        status = "NUMERIC_ADJACENCY_CANDIDATE"

    else:
        status = "BOUNDARY_REVIEW_REQUIRED"

    return {
        "status": status,
        "document_sha256": left["document_sha256"],
        "visibility": left["visibility"],
        "method": left["method"],
        "left_page": left["page"],
        "right_page": right["page"],
        "left_representation_sha256":
            left["representation_sha256"],
        "right_representation_sha256":
            right["representation_sha256"],
        "last_numeric_label": last_label,
        "first_numeric_label": first_label,
        "cross_page_continuity_verified": False,
        "automatic_text_join": False,
        **safeguards(),
    }


def build_documentary_representations(
    pdf_bytes,
    stored_pages,
    *,
    expected_sha256,
    visibility,
):
    """Procesamiento en memoria.

    El llamador debe autorizar previamente el acceso.
    La visibilidad no sustituye un control de acceso.
    """

    if not isinstance(pdf_bytes, bytes):
        raise ValueError("INVALID_PDF_BYTES")

    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("INVALID_PDF")

    if len(pdf_bytes) > MAX_DOCUMENT_BYTES:
        raise ValueError("DOCUMENT_TOO_LARGE")

    actual_sha256 = digest_bytes(pdf_bytes)

    if actual_sha256 != expected_sha256:
        raise ValueError("DOCUMENT_DIGEST_MISMATCH")

    if visibility not in {"PUBLIC", "ADMIN"}:
        raise ValueError("INVALID_VISIBILITY")

    reader = PdfReader(BytesIO(pdf_bytes))

    if reader.is_encrypted:
        raise ValueError("ENCRYPTED_PDF")

    page_count = len(reader.pages)

    if not 1 <= page_count <= MAX_DOCUMENT_PAGES:
        raise ValueError("PAGE_LIMIT_EXCEEDED")

    if not isinstance(stored_pages, list):
        raise ValueError("INVALID_STORED_PAGES")

    stored = {}

    for item in stored_pages:

        if not isinstance(item, dict):
            raise ValueError("INVALID_STORED_PAGE")

        number = item.get("page")

        if (
            type(number) is not int
            or not 1 <= number <= page_count
            or number in stored
        ):
            raise ValueError(
                "INVALID_STORED_PAGE_SEQUENCE"
            )

        for field in (
            "raw_text",
            "prepared_text",
        ):

            value = item.get(field)

            if not isinstance(value, str):
                raise ValueError("INVALID_STORED_TEXT")

            if len(value) > MAX_PAGE_CHARACTERS:
                raise ValueError("PAGE_TEXT_LIMIT_EXCEEDED")

            if digest_text(value) != item.get(
                field + "_sha256"
            ):
                raise ValueError(
                    "STORED_TEXT_DIGEST_MISMATCH"
                )

        stored[number] = item

    if set(stored) != set(
        range(1, page_count + 1)
    ):
        raise ValueError(
            "INCOMPLETE_STORED_PAGE_SEQUENCE"
        )

    pages = []
    incidents = []
    transitions = []
    previous = {}

    for number, page in enumerate(
        reader.pages, start=1
    ):

        item = stored[number]

        texts = {
            "STORED_RAW_TEXT": {
                "text": item["raw_text"],
            },
            "STORED_PREPARED_TEXT": {
                "text": item["prepared_text"],
            },
        }

        for method in (
            "PYPDF_DEFAULT",
            "PYPDF_LAYOUT",
        ):

            try:

                texts[method] = (
                    extract_page_representation(
                        page, method
                    )
                )

            except Exception as exc:

                incidents.append({
                    "page": number,
                    "method": method,
                    "error_type": type(exc).__name__,
                    "message": str(exc)[:500],
                    "status": "EXTRACTION_FAILED",
                })

        representations = [
            make_representation(
                document_sha256=actual_sha256,
                page=number,
                method=method,
                visibility=visibility,
                **texts[method],
            )
            for method in METHODS
            if method in texts
        ]

        base = representations[0]

        comparisons = [
            compare_representations(base, other)
            for other in representations[1:]
        ]

        current = {
            record["method"]: record
            for record in representations
        }

        for method in METHODS:

            if method in previous and method in current:

                transitions.append(
                    inspect_page_transition(
                        previous[method],
                        current[method],
                    )
                )

        previous = current

        pages.append({
            "page": number,
            "representations": representations,
            "comparisons": comparisons,
            "selected_method": None,
            "visibility": visibility,
            **safeguards(),
        })

    result = {
        "status": (
            "DOCUMENTARY_REVIEW_REQUIRED"
            if not incidents
            else "PARTIAL_EXTRACTION"
        ),
        "document_sha256": actual_sha256,
        "visibility": visibility,
        "page_count": page_count,
        "pages": pages,
        "incidents": incidents,
        "page_transitions": transitions,
        "reconstruction_version":
            RECONSTRUCTION_VERSION,
        "cross_page_continuity_verified": False,
        "selected_method": None,
        **safeguards(),
    }

    result["reconstruction_sha256"] = (
        canonical_digest(result)
    )

    return result
