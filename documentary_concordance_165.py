"""Documentary concordance with complete representation integrity."""

import math
import re

from collections import Counter
from difflib import SequenceMatcher

import documentary_reconstruction_165 as dr
import documentary_resolution_165 as rr
import documentary_selection_165 as ds
import documentary_optical_recovery_165 as op


CONCORDANCE_VERSION = "1.0.2"

MAX_TOKENS = 3000
MAX_DIFFERENCES = 300

TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def safeguards():
    return {
        **op.safeguards(),
        "semantic_equivalence_verified": False,
        "automatic_consensus_text": False,
        "automatic_number_correction": False,
        "automatic_boundary_resolution": False,
        "documentary_certification_authorized": False,
    }


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(record, field):
    require(
        rr.verify(record, field),
        "INTEGRITY_FAILURE:" + field,
    )


def verify_representation(rep):
    verify(rep, "representation_sha256")

    lines = rep["lines"]

    require(
        isinstance(lines, list),
        "INVALID_REPRESENTATION_LINES",
    )

    for index, line in enumerate(lines):
        require(
            dr.digest_text(line["text"])
            == line["text_sha256"],
            f"LINE_TEXT_HASH_FAILURE:{index}",
        )

        coordinates = [
            line["left"],
            line["top"],
            line["right"],
            line["bottom"],
        ]

        require(
            all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
                for value in coordinates
            ),
            f"INVALID_LINE_COORDINATES:{index}",
        )

        require(
            coordinates[2] > coordinates[0]
            and coordinates[3] > coordinates[1],
            f"INVALID_LINE_DIMENSIONS:{index}",
        )

    if "text_sha256" in rep:
        require(
            dr.digest_text(
                "\n".join(
                    line["text"] for line in lines
                )
            ) == rep["text_sha256"],
            "REPRESENTATION_TEXT_HASH_FAILURE",
        )

    return True


def reproduce_segment(segment, rep):
    # Verify complete representation before using any line.
    verify_representation(rep)
    verify(segment, "segment_sha256")

    for key in (
        "document_sha256",
        "law",
        "page",
        "visibility",
        "representation_sha256",
        "tsv_sha256",
        "source",
        "region",
        "language",
        "mode",
    ):
        require(
            segment[key] == rep[key],
            "SEGMENT_CONTEXT_MISMATCH:" + key,
        )

    start = segment["start_line"]
    end = segment["end_line_exclusive"]

    require(
        type(start) is int
        and type(end) is int
        and 0 <= start < end <= len(rep["lines"]),
        "INVALID_SEGMENT_INTERVAL",
    )

    rebuilt = op.segment(
        rep,
        start,
        end,
        segment["boundary_type"],
    )

    require(
        rebuilt == segment,
        "SEGMENT_REPRODUCTION_FAILURE:"
        + segment["segment_sha256"],
    )

    line_evidence = []

    for index in range(start, end):
        line = rep["lines"][index]

        line_evidence.append({
            "line_index": index,
            "complete_line_sha256":
                dr.canonical_digest(line),
            "text_sha256":
                line["text_sha256"],
            "geometry": [
                line["left"],
                line["top"],
                line["right"],
                line["bottom"],
            ],
        })

    return rr.seal({
        "segment_sha256": segment["segment_sha256"],
        "representation_sha256":
            rep["representation_sha256"],
        "tsv_sha256": rep["tsv_sha256"],
        "text_sha256": segment["text_sha256"],
        "line_evidence": line_evidence,
        "reproduction_exact": True,
        "representation_integrity_checked": True,
        "status": "EXACT_TECHNICAL_REPRODUCTION",
        **safeguards(),
    }, "reproduction_sha256")


def canonical_target(label):
    require(
        isinstance(label, str)
        and re.fullmatch(
            r"[1-9][0-9]{0,3}", label
        ) is not None,
        "NONCANONICAL_ARTICLE_LABEL:" + str(label),
    )

    return int(label)


def scope_status(law, label):
    if law == "845" and label not in {
        str(n) for n in range(1, 12)
    }:
        return "OUTSIDE_845_TARGET_SCOPE"

    try:
        canonical_target(label)
    except ValueError:
        return "NONCANONICAL_LABEL_REVIEW"

    return "TARGET_SCOPE_CANDIDATE"


def textual_candidate(record, label):
    number = canonical_target(label)

    return ds.fragment_candidate(
        record, number, number + 1
    )


def reconcile(generated, stored):
    a = Counter(generated)
    b = Counter(stored)

    return {
        "generated": sum(a.values()),
        "stored": sum(b.values()),
        "missing": list((a - b).elements()),
        "unexpected": list((b - a).elements()),
        "exact_accounting": a == b,
    }


def tokens(text):
    result = TOKEN_PATTERN.findall(text)

    require(
        len(result) <= MAX_TOKENS,
        "TOKEN_LIMIT",
    )

    return result


def align_text(left, right):
    a = tokens(left)
    b = tokens(right)

    matcher = SequenceMatcher(
        None, a, b, autojunk=False
    )

    differences = []
    difference_count = 0
    numeric_conflicts = 0

    for tag, i, j, k, l in matcher.get_opcodes():
        if tag == "equal":
            continue

        difference_count += 1

        aa = a[i:j]
        bb = b[k:l]

        numeric = any(
            re.search(r"\d", token)
            for token in aa + bb
        )

        numeric_conflicts += int(numeric)

        if len(differences) < MAX_DIFFERENCES:
            differences.append({
                "operation": tag,
                "left_interval": [i, j],
                "right_interval": [k, l],
                "left_tokens": aa,
                "right_tokens": bb,
                "numeric_difference": numeric,
            })

    return rr.seal({
        "left_text_sha256": dr.digest_text(left),
        "right_text_sha256": dr.digest_text(right),
        "similarity": round(matcher.ratio(), 6),
        "literal_match": left == right,
        "normalized_match":
            op.normalize(left) == op.normalize(right),
        "numeric_conflicts": numeric_conflicts,
        "difference_count": difference_count,
        "differences": differences,
        "differences_truncated":
            difference_count > MAX_DIFFERENCES,
        "consensus_text": None,
        **safeguards(),
    }, "alignment_sha256")


def normalized_geometry(line, region):
    dpi = region.get("dpi", 300)

    require(
        dpi in (300, 400, 600),
        "UNSUPPORTED_DPI",
    )

    box = region.get("box")

    if box is None:
        x, y = 0, 0
    else:
        require(
            len(box) == 4,
            "INVALID_REGION",
        )
        x, y = box[:2]

    factor = 300 / dpi

    return [
        round((line["left"] + x) * factor, 3),
        round((line["top"] + y) * factor, 3),
        round((line["right"] + x) * factor, 3),
        round((line["bottom"] + y) * factor, 3),
    ]


def overlap(a, b):
    require(
        len(a) == 4 and len(b) == 4,
        "INVALID_GEOMETRY",
    )

    require(
        all(math.isfinite(v) for v in a + b),
        "INVALID_COORDINATE",
    )

    require(
        a[2] > a[0] and a[3] > a[1]
        and b[2] > b[0] and b[3] > b[1],
        "INVALID_GEOMETRY",
    )

    width = max(
        0,
        min(a[2], b[2]) - max(a[0], b[0]),
    )

    height = max(
        0,
        min(a[3], b[3]) - max(a[1], b[1]),
    )

    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])

    intersection = width * height

    return {
        "smaller_area_overlap": round(
            intersection / min(area_a, area_b), 6
        ),
        "intersection_over_union": round(
            intersection /
            (area_a + area_b - intersection), 6
        ),
    }


def heading_geometry(left, right):
    scores = overlap(
        left["geometry"],
        right["geometry"],
    )

    if scores["smaller_area_overlap"] < 0.5:
        status = "DISTINCT_OR_UNRESOLVED_LOCATION"

    elif left["label"] != right["label"]:
        status = "SPATIAL_LABEL_CONFLICT"

    else:
        status = "SAME_LOCATION_CANDIDATE"

    return {
        **scores,
        "status": status,
        "selected_label": None,
        **safeguards(),
    }


def compare_segments(left, right):
    for key in (
        "law",
        "document_sha256",
        "page",
        "visibility",
    ):
        require(
            left[key] == right[key],
            "MIXED_SEGMENT_CONTEXT:" + key,
        )

    scores = overlap(
        normalized_geometry(
            left["geometry"], left["region"]
        ),
        normalized_geometry(
            right["geometry"], right["region"]
        ),
    )

    alignment = align_text(
        left["text"], right["text"]
    )

    if scores["smaller_area_overlap"] < 0.5:
        status = "GEOMETRIC_ASSOCIATION_UNRESOLVED"

    elif alignment["numeric_conflicts"]:
        status = "NUMERIC_DIVERGENCE_REVIEW"

    elif alignment["normalized_match"]:
        status = "TEXTUAL_CONCORDANCE_CANDIDATE"

    elif alignment["similarity"] >= 0.85:
        status = "HIGH_SIMILARITY_REVIEW"

    else:
        status = "TEXTUAL_DIVERGENCE_REVIEW"

    return rr.seal({
        "left_segment_sha256":
            left["segment_sha256"],
        "right_segment_sha256":
            right["segment_sha256"],
        **scores,
        "alignment": alignment,
        "status": status,
        "selected_fragment": None,
        **safeguards(),
    }, "comparison_sha256")


def inspect_continuity(item):
    verify(item, "continuity_sha256")

    require(
        len(item["segments"]) == 2,
        "INVALID_CONTINUITY_SEGMENTS",
    )

    left, right = item["segments"]

    for key in (
        "law",
        "document_sha256",
        "visibility",
        "language",
        "mode",
        "source",
    ):
        require(
            left[key] == right[key],
            "MIXED_CONTINUITY_CONTEXT:" + key,
        )

    require(
        right["page"] == left["page"] + 1,
        "NONCONSECUTIVE_PAGES",
    )

    a = left["text"].rstrip()
    b = right["text"].lstrip()

    punctuation = bool(re.search(r"[.!?;:]$", a))
    lowercase = bool(b and b[0].islower())
    hyphen = a.endswith("-")

    internal = item.get("internal_headings", [])

    if internal:
        status = "INTERNAL_SCOPE_REVIEW_REQUIRED"

    elif hyphen or (not punctuation and lowercase):
        status = "CONTINUITY_SIGNAL_PRESENT"

    else:
        status = "CONTINUITY_UNRESOLVED"

    return rr.seal({
        "continuity_sha256":
            item["continuity_sha256"],
        "article_label":
            item["article_label"],
        "pages": [left["page"], right["page"]],
        "segment_hashes": [
            left["segment_sha256"],
            right["segment_sha256"],
        ],
        "terminal_punctuation": punctuation,
        "lowercase_start": lowercase,
        "hyphen_signal": hyphen,
        "internal_heading_count": len(internal),
        "status": status,
        "joined_text": None,
        **safeguards(),
    }, "continuity_review_sha256")
