"""Evidencia espacial y cotejo documental conservador.

Las coordenadas son indicios de posicion, no certificaciones.
No corrige OCR, no modifica fuentes ni selecciona texto juridico.
"""

from collections import Counter
from math import isfinite
import re

import documentary_reconstruction_165 as dr
import documentary_selection_165 as ds
import documentary_contextual_structure_165 as cs


SPATIAL_VERSION = "1.0.0"

MAX_EVENTS = 20000
MAX_TEXT = 250000
LINE_TOLERANCE = 2.0
MAX_COORDINATE = 100000.0

CLOSURE = re.compile(
    r"(?im)^[ \t]*(?:"
    r"dada\s+en\s+la\s+sala"
    r"|dado\s+en\s+la\s+sala"
    r"|promulgo\s+la\s+presente"
    r")\b"
)


def safeguards():
    return {
        **cs.contextual_safeguards(),
        "spatial_order_verified": False,
        "spatial_association_verified": False,
        "autonomous_article_verified": False,
        "closure_verified": False,
        "documentary_resolution_verified": False,
        "independent_source_corroboration": False,
        "automatic_legal_selection": False,
    }


def finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and abs(value) <= MAX_COORDINATE
    )


def matrix_values(matrix):
    if len(matrix) != 6:
        raise ValueError("INVALID_MATRIX_LENGTH")

    if not all(finite_number(v) for v in matrix):
        raise ValueError("INVALID_MATRIX_VALUE")

    return [float(v) for v in matrix]


def compose_position(cm, tm):
    a, b, c, d, e, f = matrix_values(cm)
    _, _, _, _, x, y = matrix_values(tm)

    px = x * a + y * c + e
    py = x * b + y * d + f

    if not finite_number(px) or not finite_number(py):
        raise ValueError("INVALID_COMPOSED_POSITION")

    return round(px, 4), round(py, 4)


def make_event(index, text, cm, tm, font_size):
    if type(index) is not int or index < 0:
        raise ValueError("INVALID_EVENT_INDEX")

    if not isinstance(text, str):
        raise ValueError("INVALID_EVENT_TEXT")

    if len(text) > MAX_TEXT:
        raise ValueError("EVENT_TEXT_LIMIT")

    if not finite_number(font_size):
        raise ValueError("INVALID_FONT_SIZE")

    cm = matrix_values(cm)
    tm = matrix_values(tm)

    x, y = compose_position(cm, tm)

    a, b, c, d, _, _ = cm
    ta, tb, tc, td, _, _ = tm

    axis_aligned = (
        abs(b) < 0.0001
        and abs(c) < 0.0001
        and abs(tb) < 0.0001
        and abs(tc) < 0.0001
        and a > 0 and d > 0
        and ta > 0 and td > 0
    )

    item = {
        "index": index,
        "text": text,
        "text_sha256": dr.digest_text(text),
        "cm": cm,
        "tm": tm,
        "font_size": float(font_size),
        "x": x,
        "y": y,
        "axis_aligned": axis_aligned,
        "multiline": len(text.strip().splitlines()) > 1,
    }

    item["event_sha256"] = dr.canonical_digest(item)

    return item


def verify_event(item):
    try:
        return item == make_event(
            item["index"],
            item["text"],
            item["cm"],
            item["tm"],
            item["font_size"],
        )
    except (KeyError, TypeError, ValueError):
        return False


def make_lines(events, bounds, rotation=0):
    if not isinstance(events, list):
        raise ValueError("INVALID_EVENTS")

    if len(events) > MAX_EVENTS:
        raise ValueError("EVENT_LIMIT")

    if len(bounds) != 4 or not all(
        finite_number(v) for v in bounds
    ):
        raise ValueError("INVALID_PAGE_BOUNDS")

    x0, y0, x1, y1 = bounds

    if x1 <= x0 or y1 <= y0:
        raise ValueError("INVALID_PAGE_AREA")

    if rotation not in (0, 90, 180, 270):
        raise ValueError("INVALID_ROTATION")

    if not all(verify_event(item) for item in events):
        raise ValueError("INVALID_SPATIAL_EVENT")

    indices = [item["index"] for item in events]

    if len(indices) != len(set(indices)):
        raise ValueError("DUPLICATE_EVENT_INDEX")

    if sum(len(item["text"]) for item in events) > MAX_TEXT:
        raise ValueError("PAGE_TEXT_LIMIT")

    accepted = []
    excluded = []

    for item in events:
        if not item["text"].strip():
            continue

        reason = None

        if rotation != 0:
            reason = "ROTATED_PAGE_REVIEW"

        elif not item["axis_aligned"]:
            reason = "TRANSFORM_REVIEW"

        elif item["multiline"]:
            reason = "MULTILINE_EVENT_REVIEW"

        elif not (
            x0 - 1 <= item["x"] <= x1 + 1
            and y0 - 1 <= item["y"] <= y1 + 1
        ):
            reason = "POSITION_OUTSIDE_PAGE"

        if reason:
            excluded.append({
                "event_index": item["index"],
                "event_sha256": item["event_sha256"],
                "reason": reason,
            })
        else:
            accepted.append(item)

    ordered = sorted(
        accepted,
        key=lambda item: (
            -item["y"],
            item["x"],
            item["index"],
        ),
    )

    groups = []

    for item in ordered:
        if (
            not groups
            or abs(groups[-1][0]["y"] - item["y"])
            > LINE_TOLERANCE
        ):
            groups.append([item])
        else:
            groups[-1].append(item)

    lines = []

    for group in groups:
        group.sort(key=lambda item: (
            item["x"], item["index"]
        ))

        positions = [
            (item["x"], item["y"])
            for item in group
        ]

        duplicate_position = (
            len(positions) != len(set(positions))
        )

        # La separacion es una representacion derivada.
        # Los eventos originales permanecen intactos.
        text = " ".join(
            item["text"].strip()
            for item in group
        )

        line = {
            "line_index": len(lines),
            "x": min(item["x"] for item in group),
            "y": group[0]["y"],
            "event_indices": [
                item["index"] for item in group
            ],
            "event_hashes": [
                item["event_sha256"] for item in group
            ],
            "text": text,
            "text_sha256": dr.digest_text(text),
            "duplicate_position": duplicate_position,
            "derived_spacing": len(group) > 1,
        }

        line["line_sha256"] = dr.canonical_digest(line)

        lines.append(line)

    return {
        "lines": lines,
        "excluded_events": excluded,
        "nonempty_event_count": len(accepted) + len(excluded),
        "accepted_event_count": len(accepted),
        "excluded_event_count": len(excluded),
        "duplicate_position_lines": sum(
            line["duplicate_position"] for line in lines
        ),
    }


def spatial_headings(lines):
    result = []

    for line in lines:
        for heading in dr.inspect_headings(line["text"]):
            item = {
                **heading,
                "line_index": line["line_index"],
                "line_sha256": line["line_sha256"],
                "x": line["x"],
                "y": line["y"],
                "duplicate_position":
                    line["duplicate_position"],
            }

            item["spatial_heading_sha256"] = (
                dr.canonical_digest(item)
            )

            result.append(item)

    return result


def build_spatial_page(
    events,
    *,
    document_sha256,
    page,
    visibility,
    bounds,
    rotation=0,
):
    # Reutiliza la validacion documental existente.
    dr.make_representation(
        document_sha256=document_sha256,
        page=page,
        method="PYPDF_DEFAULT",
        text="",
        visibility=visibility,
    )

    geometry = make_lines(events, bounds, rotation)

    lines = geometry["lines"]

    headings = spatial_headings(lines)

    sequence = [
        int(item["label"])
        for item in headings
        if item["explicit_numeric"]
    ]

    duplicates = sorted(
        label
        for label, count in Counter(sequence).items()
        if count > 1
    )

    closures = []

    for line in lines:
        if CLOSURE.search(line["text"]):
            closures.append({
                "line_index": line["line_index"],
                "line_sha256": line["line_sha256"],
                "y": line["y"],
                "status": "CLOSURE_SIGNAL_CANDIDATE",
            })

    if not lines:
        status = "INSUFFICIENT_SPATIAL_EVIDENCE"

    elif (
        geometry["excluded_event_count"]
        or geometry["duplicate_position_lines"]
    ):
        status = "PARTIAL_SPATIAL_EVIDENCE"

    else:
        status = "SPATIAL_REVIEW_REQUIRED"

    result = {
        "spatial_version": SPATIAL_VERSION,
        "document_sha256": document_sha256,
        "page": page,
        "visibility": visibility,
        "bounds": list(bounds),
        "rotation": rotation,
        "events": events,
        **geometry,
        "headings": headings,
        "numeric_sequence": sequence,
        "duplicate_numeric_labels": duplicates,
        "closure_signals": closures,
        "status": status,
        "selected_method": None,
        **safeguards(),
    }

    result["spatial_page_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def verify_spatial_page(item):
    try:
        return item == build_spatial_page(
            item["events"],
            document_sha256=item["document_sha256"],
            page=item["page"],
            visibility=item["visibility"],
            bounds=item["bounds"],
            rotation=item["rotation"],
        )
    except (KeyError, TypeError, ValueError):
        return False


def extract_spatial_page(
    pdf_page,
    *,
    document_sha256,
    page,
    visibility,
):
    events = []

    characters = 0

    def visitor(text, cm, tm, font, font_size):
        nonlocal characters

        if not text or not text.strip():
            return

        if len(events) >= MAX_EVENTS:
            raise ValueError("EVENT_LIMIT")

        characters += len(text)

        if characters > MAX_TEXT:
            raise ValueError("PAGE_TEXT_LIMIT")

        events.append(make_event(
            len(events),
            text,
            cm,
            tm,
            font_size,
        ))

    if pdf_page.get_contents() is not None:
        pdf_page.extract_text(visitor_text=visitor)

    box = pdf_page.cropbox

    return build_spatial_page(
        events,
        document_sha256=document_sha256,
        page=page,
        visibility=visibility,
        bounds=[
            float(box.left),
            float(box.bottom),
            float(box.right),
            float(box.top),
        ],
        rotation=int(pdf_page.rotation) % 360,
    )


def compare_spatial(spatial, records):
    if not verify_spatial_page(spatial):
        raise ValueError("INVALID_SPATIAL_PAGE")

    ds.validate_page_bundle(records)

    observations = []

    spatial_sequence = spatial["numeric_sequence"]

    for record in records:
        for key in (
            "document_sha256",
            "page",
            "visibility",
        ):
            if record[key] != spatial[key]:
                raise ValueError("INCOMPATIBLE_DOCUMENT")

        sequence = [
            int(item)
            for item in record["numeric_sequence"]
        ]

        sc = Counter(spatial_sequence)
        rc = Counter(sequence)

        common = {
            label
            for label in sc.keys() & rc.keys()
            if sc[label] == rc[label] == 1
        }

        left = [
            label for label in spatial_sequence
            if label in common
        ]

        right = [
            label for label in sequence
            if label in common
        ]

        observations.append({
            "method": record["method"],
            "representation_sha256":
                record["representation_sha256"],
            "numeric_sequence": sequence,
            "common_unique_labels": sorted(common),
            "spatial_common_order": left,
            "representation_common_order": right,
            "relative_order_conflict": left != right,
            "sequence_agreement":
                sequence == spatial_sequence,
            "labels_only_spatial":
                sorted(set(spatial_sequence) - set(sequence)),
            "labels_only_representation":
                sorted(set(sequence) - set(spatial_sequence)),
            "independent_source_corroboration": False,
        })

    result = {
        "document_sha256": spatial["document_sha256"],
        "page": spatial["page"],
        "visibility": spatial["visibility"],
        "spatial_page_sha256":
            spatial["spatial_page_sha256"],
        "observations": observations,
        "selected_method": None,
        "status": (
            "SPATIAL_ORDER_CONFLICT"
            if any(
                item["relative_order_conflict"]
                for item in observations
            )
            else "DOCUMENTARY_REVIEW_REQUIRED"
        ),
        **safeguards(),
    }

    result["comparison_sha256"] = (
        dr.canonical_digest(result)
    )

    return result


def autonomous_candidates(spatial, records, contexts):
    if not verify_spatial_page(spatial):
        raise ValueError("INVALID_SPATIAL_PAGE")

    ds.validate_page_bundle(records)

    if len(contexts) != len(records):
        raise ValueError("CONTEXT_COUNT_MISMATCH")

    context_map = {
        item["method"]: item for item in contexts
    }

    if len(context_map) != len(contexts):
        raise ValueError("DUPLICATE_CONTEXT_METHOD")

    counts = Counter(spatial["numeric_sequence"])

    candidates = []

    for heading in spatial["headings"]:
        if not heading["explicit_numeric"]:
            continue

        label = int(heading["label"])

        supporting = []
        conflicting = []

        for record in records:
            if any(
                record[key] != spatial[key]
                for key in (
                    "document_sha256",
                    "page",
                    "visibility",
                )
            ):
                raise ValueError("INCOMPATIBLE_DOCUMENT")

            context = context_map.get(record["method"])

            if context is None:
                raise ValueError("MISSING_CONTEXT")

            if (
                context["representation_sha256"]
                != record["representation_sha256"]
            ):
                raise ValueError("CONTEXT_IDENTITY_MISMATCH")

            payload = {
                key: value
                for key, value in context.items()
                if key != "contextual_sha256"
            }

            if dr.canonical_digest(payload) != (
                context["contextual_sha256"]
            ):
                raise ValueError("INVALID_CONTEXT_HASH")

            matches = [
                item for item in context["headings"]
                if item["label"] == str(label)
            ]

            if len(matches) == 1:
                supporting.append(record["method"])

            if (
                len(matches) > 1
                or any(
                    item["classification"] in {
                        "REPRODUCED_HEADING_CANDIDATE",
                        "AMBIGUOUS_HEADING",
                    }
                    or item["quotation_signal"]
                    for item in matches
                )
            ):
                conflicting.append(record["method"])

        spatial_sequence = spatial["numeric_sequence"]

        position = spatial_sequence.index(label)

        previous = (
            spatial_sequence[position - 1]
            if position > 0 else None
        )

        following = (
            spatial_sequence[position + 1]
            if position + 1 < len(spatial_sequence)
            else None
        )

        adjacent = (
            previous == label - 1
            or following == label + 1
        )

        families = sorted({
            ds.METHOD_FAMILIES[method]
            for method in supporting
        })

        if (
            counts[label] != 1
            or conflicting
            or heading["duplicate_position"]
        ):
            status = "STRUCTURAL_CONFLICT"

        elif spatial["status"] != "SPATIAL_REVIEW_REQUIRED":
            status = "PARTIAL_GEOMETRY_REVIEW"

        elif len(families) < 2 or not adjacent:
            status = "INSUFFICIENT_CORROBORATING_SIGNALS"

        else:
            status = "AUTONOMOUS_HEADING_REVIEW_CANDIDATE"

        candidate = {
            "document_sha256": spatial["document_sha256"],
            "page": spatial["page"],
            "visibility": spatial["visibility"],
            "label": str(label),
            "spatial_heading_sha256":
                heading["spatial_heading_sha256"],
            "previous_numeric_label": previous,
            "following_numeric_label": following,
            "supporting_methods": supporting,
            "supporting_method_families": families,
            "conflicting_methods": conflicting,
            "status": status,
            **safeguards(),
        }

        candidate["candidate_sha256"] = (
            dr.canonical_digest(candidate)
        )

        candidates.append(candidate)

    return candidates


def inspect_spatial_transition(left, right, transitions):
    if not (
        verify_spatial_page(left)
        and verify_spatial_page(right)
    ):
        raise ValueError("INVALID_SPATIAL_PAGE")

    if (
        left["document_sha256"] != right["document_sha256"]
        or left["visibility"] != right["visibility"]
        or right["page"] != left["page"] + 1
    ):
        raise ValueError("INCOMPATIBLE_PAGE_TRANSITION")

    methods = []

    signals = []

    conflicts = []

    for item in transitions:
        if (
            item["document_sha256"] != left["document_sha256"]
            or item["visibility"] != left["visibility"]
            or item["left_page"] != left["page"]
            or item["right_page"] != right["page"]
        ):
            raise ValueError("INVALID_CONTEXTUAL_TRANSITION")

        payload = {
            key: value
            for key, value in item.items()
            if key != "transition_sha256"
        }

        if dr.canonical_digest(payload) != (
            item["transition_sha256"]
        ):
            raise ValueError("INVALID_TRANSITION_HASH")

        methods.append(item["method"])

        if item["status"] == "CONTINUITY_SIGNAL_CANDIDATE":
            signals.append(item["method"])

        if item["status"] == "STRUCTURAL_CONFLICT":
            conflicts.append(item["method"])

    if len(methods) != len(set(methods)):
        raise ValueError("DUPLICATE_TRANSITION_METHOD")

    if set(methods) != set(dr.METHODS):
        raise ValueError("INCOMPLETE_TRANSITION_SET")

    if left["closure_signals"]:
        status = "CLOSURE_REVIEW_REQUIRED"

    elif conflicts:
        status = "UNRESOLVED_STRUCTURAL_CONFLICT"

    elif not left["lines"] or not right["lines"]:
        status = "INSUFFICIENT_SPATIAL_EVIDENCE"

    elif (
        left["status"] != "SPATIAL_REVIEW_REQUIRED"
        or right["status"] != "SPATIAL_REVIEW_REQUIRED"
    ):
        status = "PARTIAL_GEOMETRY_REVIEW"

    elif signals:
        status = "COMBINED_CONTINUITY_REVIEW_CANDIDATE"

    else:
        status = "BOUNDARY_REVIEW_REQUIRED"

    result = {
        "document_sha256": left["document_sha256"],
        "visibility": left["visibility"],
        "left_page": left["page"],
        "right_page": right["page"],
        "left_spatial_sha256":
            left["spatial_page_sha256"],
        "right_spatial_sha256":
            right["spatial_page_sha256"],
        "left_last_line_sha256": (
            left["lines"][-1]["line_sha256"]
            if left["lines"] else None
        ),
        "right_first_line_sha256": (
            right["lines"][0]["line_sha256"]
            if right["lines"] else None
        ),
        "contextual_signal_methods": signals,
        "conflicting_methods": conflicts,
        "contextual_transition_hashes": [
            item["transition_sha256"]
            for item in transitions
        ],
        "status": status,
        "assigned_article": None,
        "joined_text": None,
        **safeguards(),
    }

    result["spatial_transition_sha256"] = (
        dr.canonical_digest(result)
    )

    return result
