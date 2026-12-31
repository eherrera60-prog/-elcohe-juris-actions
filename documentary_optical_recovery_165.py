"""Conservative recovery from existing OCR TSV evidence."""

import hashlib
import math
import re
import unicodedata

from collections import defaultdict

import documentary_reconstruction_165 as dr
import documentary_resolution_165 as rr


RECOVERY_VERSION = "1.0.0"

MAX_TSV_BYTES = 16 * 1024**2
MAX_WORDS = 30000
MAX_FRAGMENT_CHARACTERS = 12000

HEADER = (
    "level", "page_num", "block_num",
    "par_num", "line_num", "word_num",
    "left", "top", "width", "height",
    "conf", "text",
)

HEADING = re.compile(
    r"(?i)^[ \t]*[^\w\n]{0,8}"
    r"art(?:[ií]culo)?[.,]?[ \t]+"
    r"([0-9]{1,4}|[$|IlL])"
    r"(?=[ \t]*[.,:—–-])"
)

CLOSURE = re.compile(
    r"(?i)^[ \t]*[^\w\n]{0,5}"
    r"(?:dada|dado)\s+en\s+"
    r"(?:la\s+sala|santo\s+domingo)"
)

OPERATION = re.compile(
    r"(?i)^\s*[.,:—–-]*\s*"
    r"(?:se\s+)?"
    r"(?:modific\w*|agreg\w*|"
    r"adicion\w*|derog\w*|"
    r"sustitu\w*|enmend\w*)"
)

REPRODUCTION = re.compile(
    r"(?i)(?:"
    r"con\s+el\s+siguiente\s+texto|"
    r"para\s+que\s+(?:diga|rija|se\s+lea)|"
    r"del\s+tenor\s+siguiente|"
    r"de\s+la\s+siguiente\s+manera"
    r")"
)


def safeguards():
    return {
        **rr.safeguards(),
        "ocr_text_verified": False,
        "textual_alignment_verified": False,
        "reproduced_article_verified": False,
        "documentary_recovery_verified": False,
        "automatic_legal_certification": False,
    }


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalize(text):
    return " ".join(
        unicodedata.normalize(
            "NFC", text
        ).split()
    )


def parse_tsv(raw):
    if not isinstance(raw, bytes):
        raise ValueError("INVALID_TSV_TYPE")

    if len(raw) > MAX_TSV_BYTES:
        raise ValueError("TSV_SIZE_LIMIT")

    rows = raw.decode("utf-8").splitlines()

    if not rows:
        raise ValueError("EMPTY_TSV")

    if tuple(rows[0].split("\t")) != HEADER:
        raise ValueError("INVALID_TSV_HEADER")

    words = []

    for row_number, row in enumerate(
        rows[1:], 2
    ):
        # No CSV quote interpretation.
        # Preserve literal quotation marks.
        fields = row.split("\t", 11)

        if len(fields) != 12:
            raise ValueError(
                f"INVALID_TSV_ROW:{row_number}"
            )

        level = int(fields[0])

        if level not in (1, 2, 3, 4, 5):
            raise ValueError("INVALID_TSV_LEVEL")

        if level != 5:
            continue

        text = fields[11]

        if not text.strip():
            continue

        if "\t" in text:
            raise ValueError("EMBEDDED_TSV_TAB")

        confidence = float(fields[10])

        if (
            not math.isfinite(confidence)
            or not 0 <= confidence <= 100
        ):
            raise ValueError("INVALID_CONFIDENCE")

        geometry = list(
            map(int, fields[6:10])
        )

        if (
            min(geometry) < 0
            or min(geometry[2:]) <= 0
        ):
            raise ValueError("INVALID_WORD_GEOMETRY")

        words.append({
            "row": row_number,
            "page": int(fields[1]),
            "block": int(fields[2]),
            "paragraph": int(fields[3]),
            "line": int(fields[4]),
            "word": int(fields[5]),
            "left": geometry[0],
            "top": geometry[1],
            "width": geometry[2],
            "height": geometry[3],
            "confidence": confidence,
            "text": text,
        })

        if len(words) > MAX_WORDS:
            raise ValueError("WORD_LIMIT")

    return words


def make_lines(words):
    groups = defaultdict(list)

    for word in words:
        key = (
            word["page"],
            word["block"],
            word["paragraph"],
            word["line"],
        )

        groups[key].append(word)

    lines = []

    for key, group in groups.items():
        ordered = sorted(
            group,
            key=lambda item: (
                item["word"],
                item["row"],
            ),
        )

        text = " ".join(
            item["text"]
            for item in ordered
        )

        lines.append({
            "key": list(key),
            "text": text,
            "text_sha256": dr.digest_text(text),
            "left": min(
                item["left"]
                for item in group
            ),
            "top": min(
                item["top"]
                for item in group
            ),
            "right": max(
                item["left"] + item["width"]
                for item in group
            ),
            "bottom": max(
                item["top"] + item["height"]
                for item in group
            ),
            "tsv_rows": [
                item["row"]
                for item in ordered
            ],
        })

    return lines


def inspect_headings(lines):
    headings = []

    for index, line in enumerate(lines):
        match = HEADING.match(line["text"])

        if not match:
            continue

        context = " ".join(
            item["text"]
            for item in lines[index:index + 3]
        )

        body = context[match.end():]

        headings.append({
            "label": match.group(1),
            "line_index": index,
            "matched_text": match.group(0),
            "line_sha256": line["text_sha256"],
            "operation_signal": bool(
                OPERATION.match(body)
            ),
            "reproduction_signal": bool(
                REPRODUCTION.search(body)
            ),
            "heading_scope_verified": False,
        })

    return headings


def segment(
    representation,
    start,
    end,
    boundary_type,
):
    lines = representation["lines"]

    if not (
        type(start) is int
        and type(end) is int
        and 0 <= start < end <= len(lines)
    ):
        raise ValueError("INVALID_SEGMENT_INTERVAL")

    selected = lines[start:end]

    text = "\n".join(
        line["text"]
        for line in selected
    )

    if len(text) > MAX_FRAGMENT_CHARACTERS:
        raise ValueError("FRAGMENT_SIZE_LIMIT")

    if not text.strip():
        raise ValueError("EMPTY_FRAGMENT")

    return rr.seal({
        "document_sha256":
            representation["document_sha256"],
        "law": representation["law"],
        "page": representation["page"],
        "visibility": "ADMIN",
        "representation_sha256":
            representation["representation_sha256"],
        "tsv_sha256":
            representation["tsv_sha256"],
        "source": representation["source"],
        "region": representation["region"],
        "language": representation["language"],
        "mode": representation["mode"],
        "start_line": start,
        "end_line_exclusive": end,
        "line_hashes": [
            line["text_sha256"]
            for line in selected
        ],
        "tsv_rows": [
            row
            for line in selected
            for row in line["tsv_rows"]
        ],
        "geometry": {
            "left": min(
                line["left"]
                for line in selected
            ),
            "top": min(
                line["top"]
                for line in selected
            ),
            "right": max(
                line["right"]
                for line in selected
            ),
            "bottom": max(
                line["bottom"]
                for line in selected
            ),
        },
        "text": text,
        "text_sha256": dr.digest_text(text),
        "normalized_sha256": dr.digest_text(
            normalize(text)
        ),
        "boundary_type": boundary_type,
        **safeguards(),
    }, "segment_sha256")


def recover_intervals(representation):
    headings = representation["headings"]
    lines = representation["lines"]

    results = []

    for index, heading in enumerate(headings):
        label = heading["label"]

        if not rr.numeric_label(label):
            continue

        start = heading["line_index"]

        following = (
            headings[index + 1]
            if index + 1 < len(headings)
            else None
        )

        if following:
            end = following["line_index"]
            boundary = "NEXT_OPTICAL_HEADING"

        else:
            end = len(lines)
            boundary = "OPEN_REPRESENTATION_END"

        closure = next((
            position
            for position in range(start + 1, end)
            if CLOSURE.match(
                lines[position]["text"]
            )
        ), None)

        if closure is not None:
            end = closure
            boundary = "LEGISLATIVE_CLOSURE_CANDIDATE"

        if end <= start:
            continue

        fragment = segment(
            representation,
            start,
            end,
            boundary,
        )

        results.append(rr.seal({
            "article_label": label,
            "following_label":
                following["label"]
                if following else None,
            "operation_signal":
                heading["operation_signal"],
            "reproduction_signal":
                heading["reproduction_signal"],
            "segment": fragment,
            "status": "OPTICAL_FRAGMENT_REVIEW",
            "selected_fragment": None,
            **safeguards(),
        }, "fragment_sha256"))

    return results


def nested_interval(
    representation,
    target,
    following,
):
    if not (
        rr.numeric_label(target)
        and rr.numeric_label(following)
        and int(following) == int(target) + 1
    ):
        raise ValueError("INVALID_NESTED_TARGET")

    headings = representation["headings"]

    starts = [
        item for item in headings
        if item["label"] == target
    ]

    ends = [
        item for item in headings
        if item["label"] == following
    ]

    if len(starts) != 1 or len(ends) != 1:
        return None

    first, last = starts[0], ends[0]

    start = first["line_index"]
    end = last["line_index"]

    if start >= end:
        return None

    internal = [
        item for item in headings
        if start < item["line_index"] < end
    ]

    if not internal:
        return None

    # Retain the entire interval without
    # deciding the legal scope of inner headings.
    fragment = segment(
        representation,
        start,
        end,
        "INTERNAL_HEADINGS_PRESERVED",
    )

    return rr.seal({
        "article_label": target,
        "following_label": following,
        "internal_headings": internal,
        "reproduction_signal":
            first["reproduction_signal"],
        "segment": fragment,
        "status":
            "NESTED_STRUCTURE_REVIEW_REQUIRED",
        "selected_fragment": None,
        **safeguards(),
    }, "nested_sha256")


def cross_page_segments(
    left,
    right,
    target,
    following,
):
    if not (
        rr.numeric_label(target)
        and rr.numeric_label(following)
        and int(following) == int(target) + 1
    ):
        raise ValueError("INVALID_CONTINUITY_TARGET")

    for key in (
        "document_sha256",
        "law",
        "visibility",
        "language",
        "mode",
        "source",
    ):
        if left[key] != right[key]:
            raise ValueError("MIXED_CONTINUITY_CONTEXT")

    if right["page"] != left["page"] + 1:
        raise ValueError("NONCONSECUTIVE_PAGES")

    if not (
        left["full_page"]
        and right["full_page"]
    ):
        return None

    starts = [
        item for item in left["headings"]
        if item["label"] == target
    ]

    ends = [
        item for item in right["headings"]
        if item["label"] == following
    ]

    if len(starts) != 1 or len(ends) != 1:
        return None

    start = starts[0]["line_index"]
    end = ends[0]["line_index"]

    if end == 0:
        return None

    if any(
        CLOSURE.match(line["text"])
        for line in left["lines"][start:]
    ):
        return None

    if any(
        CLOSURE.match(line["text"])
        for line in right["lines"][:end]
    ):
        return None

    left_segment = segment(
        left,
        start,
        len(left["lines"]),
        "OPEN_PAGE_END",
    )

    right_segment = segment(
        right,
        0,
        end,
        "NEXT_PAGE_PREFIX",
    )

    return rr.seal({
        "article_label": target,
        "following_label": following,
        "segments": [
            left_segment,
            right_segment,
        ],
        "internal_headings": [
            item for item in left["headings"]
            if item["line_index"] > start
        ] + [
            item for item in right["headings"]
            if item["line_index"] < end
        ],
        "status":
            "CROSS_PAGE_SEGMENTS_FOR_REVIEW",
        "joined_text": None,
        "selected_fragment": None,
        **safeguards(),
    }, "continuity_sha256")
