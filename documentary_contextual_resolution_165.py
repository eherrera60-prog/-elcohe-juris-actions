"""Contextual legislative resolution with explicit abstention."""

import re
import unicodedata

from collections import defaultdict
from difflib import SequenceMatcher

import documentary_reconstruction_165 as dr
import documentary_resolution_165 as rr
import documentary_instrument_scope_165 as base


VERSION = "1.0.0"

HEADER = re.compile(
    r"(?im)^[ \t]*"
    r"(?P<quote>[\"“”«»]?)"
    r"[ \t]*"
    r"art(?:[ií1l]culo)?"
    r"[ \t]*[.,:]?[ \t]*"
    r"(?P<label>[0-9]{1,4}|[IlL])"
    r"[ \t]*(?:[º°oO])?"
    r"[ \t]*[.:\-–—]+"
)

INITIAL_OPERATION = re.compile(
    r"(?i)\b(?:se\s+)?"
    r"modific\w*\s+"
    r"(?:los|1os|10s|Ios|las|1as)?"
    r"\s*art"
)

SECOND_OPERATION = re.compile(
    r"(?i)\b(?:agreg\w*|adicion\w*|a[nñ]ad\w*)"
    r".{0,180}?"
    r"(?:p[aá]rrafo|parrafo|pirrafo)"
)

TERMINAL_OPERATION = re.compile(
    r"(?i)\bla\s+presente\s+ley\b"
    r".{0,100}?"
    r"(?:entr|vig|regir)"
)

TITLE_845 = re.compile(
    r"(?i)\b(?:ley|n[uú]mero|num\.?)"
    r"\s*(?:n[uú]m\.?\s*)?845\b"
)

TITLE_846 = re.compile(
    r"(?im)^[ \t]*(?:ley|n[uú]mero|num\.?)"
    r"\s*(?:n[uú]m\.?\s*)?846\b"
)

REPRODUCTION = re.compile(
    r"(?i)(?:"
    r"con\s+el\s+siguiente\s+texto"
    r"|en\s+la\s+forma\s+siguiente"
    r"|de\s+la\s+forma\s+siguiente"
    r"|para\s+que\s+(?:diga|rija|se\s+lea)"
    r"|del\s+tenor\s+siguiente"
    r"|de\s+la\s+siguiente\s+manera"
    r"|en\s+los\s+siguientes\s+t[eé]rminos"
    r")"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safeguards():
    return {
        **base.safeguards(),
        "contextual_identity_verified": False,
        "numeric_equivalence_verified": False,
        "nested_scope_verified": False,
        "automatic_heading_correction": False,
        "automatic_number_join": False,
        "automatic_article_replacement": False,
        "automatic_consensus_text": False,
        "engine_integration_authorized": False,
        "persistent_index_authorized": False,
        "review_required": True,
    }


def normalize(text):
    return " ".join(
        unicodedata.normalize("NFC", text).split()
    )


def observations(text):

    result = []

    for match in HEADER.finditer(text):

        label = match.group("label")

        context = normalize(
            text[match.end():match.end() + 500]
        )

        number = int(label) if label.isdecimal() else None

        result.append({
            "label": label,
            "number": number,
            "start": match.start(),
            "end": match.end(),
            "heading": match.group(0),
            "quoted": bool(match.group("quote")),
            "canonical": (
                number is not None
                and label == str(number)
            ),
            "context": context,
            "initial_operation":
                bool(INITIAL_OPERATION.search(context[:180])),
            "second_operation":
                bool(SECOND_OPERATION.search(context[:240])),
            "terminal_operation":
                bool(TERMINAL_OPERATION.search(context[:200])),
            "ordinary_operation":
                bool(base.OPERATION.search(context)),
        })

    return result


def contextual_scope_845(text):

    require(isinstance(text, str), "INVALID_TEXT")
    require(len(text) <= 1000000, "TEXT_LIMIT")

    headings = observations(text)

    first = [
        h for h in headings
        if h["number"] == 1
        and h["canonical"]
        and not h["quoted"]
        and h["initial_operation"]
    ]

    second = [
        h for h in headings
        if h["number"] == 2
        and h["canonical"]
        and not h["quoted"]
        and (
            h["second_operation"]
            or h["ordinary_operation"]
        )
    ]

    terminal = [
        h for h in headings
        if h["number"] == 11
        and h["canonical"]
        and not h["quoted"]
        and (
            h["terminal_operation"]
            or h["ordinary_operation"]
        )
    ]

    paths = []

    for a in first:
        for b in second:
            for c in terminal:

                if not a["start"] < b["start"] < c["start"]:
                    continue

                closure = base.CLOSURE.search(
                    text, c["end"]
                )

                if closure is None:
                    continue

                if base.CLOSURE.search(
                    text, a["end"], c["start"]
                ):
                    continue

                prefix = text[
                    max(0, a["start"] - 5000):a["start"]
                ]

                if not TITLE_845.search(prefix):
                    continue

                if TITLE_846.search(
                    text, a["start"], closure.start()
                ):
                    continue

                paths.append({
                    "first": a,
                    "second": b,
                    "terminal": c,
                    "closure_start": closure.start(),
                    "closure_text": closure.group(0),
                    "title_signal": True,
                })

    if len(paths) != 1:

        return rr.seal({
            "law": "845",
            "status": "CONTEXTUAL_SCOPE_UNRESOLVED",
            "scope": None,
            "first_candidates": first,
            "second_candidates": second,
            "terminal_candidates": terminal,
            "compatible_paths": paths,
            "heading_observations": headings,
            **safeguards(),
        }, "contextual_scope_sha256")

    path = paths[0]

    start = path["first"]["start"]
    end = path["closure_start"]

    body = text[start:end]

    return rr.seal({
        "law": "845",
        "status": "CONTEXTUAL_SCOPE_CANDIDATE",
        "source_text_sha256": dr.digest_text(text),
        "scope": {
            "start": start,
            "end": end,
            "text": body,
            "text_sha256": dr.digest_text(body),
        },
        "path": path,
        "excluded_prefix_characters": start,
        "excluded_suffix_characters": len(text) - end,
        "excluded_prefix_sha256":
            dr.digest_text(text[:start]),
        "excluded_suffix_sha256":
            dr.digest_text(text[end:]),
        **safeguards(),
    }, "contextual_scope_sha256")


def reconstruct_845(text, source_sha256, scope_record):

    require(
        rr.verify(scope_record, "contextual_scope_sha256"),
        "SCOPE_HASH_FAILURE",
    )

    scope = scope_record["scope"]

    if scope is None:
        return {
            "fragments": [],
            "pending": list(range(1, 12)),
            "status": "SCOPE_UNRESOLVED",
        }

    require(
        dr.digest_text(text)
        == scope_record["source_text_sha256"],
        "SOURCE_TEXT_HASH_FAILURE",
    )

    require(
        text[scope["start"]:scope["end"]] == scope["text"],
        "SCOPE_REPRODUCTION_FAILURE",
    )

    headings = observations(scope["text"])
    groups = defaultdict(list)

    for h in headings:

        n = h["number"]

        if (
            n is None
            or not 1 <= n <= 11
            or not h["canonical"]
            or h["quoted"]
        ):
            continue

        eligible = h["ordinary_operation"]

        if n == 1:
            eligible = h["initial_operation"]

        elif n == 2:
            eligible = (
                h["second_operation"]
                or h["ordinary_operation"]
            )

        elif n == 11:
            eligible = (
                h["terminal_operation"]
                or h["ordinary_operation"]
            )

        if eligible:
            groups[n].append(h)

    unique = {
        n: items[0]
        for n, items in groups.items()
        if len(items) == 1
    }

    conflicts = set()

    ordered = sorted(unique.items())

    for (a, left), (b, right) in zip(
        ordered, ordered[1:]
    ):
        if left["start"] >= right["start"]:
            conflicts.update((a, b))

    fragments = []
    pending = []

    for n in range(1, 12):

        current = unique.get(n)
        following = unique.get(n + 1)

        if current is None or n in conflicts:

            pending.append({
                "article": n,
                "reason": "HEADING_UNRESOLVED",
            })
            continue

        if n == 11:
            end = len(scope["text"])

        elif (
            following is None
            or n + 1 in conflicts
            or following["start"] <= current["start"]
        ):
            pending.append({
                "article": n,
                "reason": "FOLLOWING_BOUNDARY_UNRESOLVED",
            })
            continue

        else:
            end = following["start"]

        start = current["start"]

        internal = [
            h for h in headings
            if current["end"] <= h["start"] < end
        ]

        autonomous_conflicts = [
            h for h in internal
            if (
                h["number"] is not None
                and 1 <= h["number"] <= 11
                and h["canonical"]
                and not h["quoted"]
                and h["ordinary_operation"]
            )
        ]

        if autonomous_conflicts:

            pending.append({
                "article": n,
                "reason": "INTERNAL_AUTONOMOUS_CONFLICT",
                "conflicts": autonomous_conflicts,
            })
            continue

        body = scope["text"][start:end]

        if not 30 <= len(body) <= 50000:

            pending.append({
                "article": n,
                "reason": "FRAGMENT_SIZE_REVIEW",
            })
            continue

        signals = []

        if internal:

            intro = scope["text"][
                current["end"]:internal[0]["start"]
            ]

            signals = [
                m.group(0)
                for m in REPRODUCTION.finditer(
                    normalize(intro)
                )
            ]

        if internal:

            status = (
                "AMENDING_BLOCK_CANDIDATE"
                if n == 1
                else "NESTED_STRUCTURE_REVIEW_REQUIRED"
            )

        else:
            status = "AUTONOMOUS_BOUNDARY_CANDIDATE"

        absolute_start = scope["start"] + start
        absolute_end = scope["start"] + end

        require(
            text[absolute_start:absolute_end] == body,
            "FRAGMENT_REPRODUCTION_FAILURE",
        )

        fragments.append(rr.seal({
            "law": "845",
            "article_label": str(n),
            "source_sha256": source_sha256,
            "source_start": absolute_start,
            "source_end": absolute_end,
            "scope_sha256":
                scope_record["contextual_scope_sha256"],
            "text": body,
            "text_sha256": dr.digest_text(body),
            "internal_headings": internal,
            "reproduction_signals": signals,
            "status": status,
            "selected_fragment": None,
            **safeguards(),
        }, "contextual_fragment_sha256"))

    return {
        "fragments": fragments,
        "pending": pending,
        "sequence_conflicts": sorted(conflicts),
        "status": "DOCUMENTARY_REVIEW_REQUIRED",
    }


def numeric_fragments(left, right):

    a = base.tokenize(
        base.comparison_view(left)["auxiliary_text"]
    )

    b = base.tokenize(
        base.comparison_view(right)["auxiliary_text"]
    )

    require(
        len(a) <= 12000 and len(b) <= 12000,
        "TOKEN_LIMIT",
    )

    matcher = SequenceMatcher(
        None, a, b, autojunk=False
    )

    observations = []

    for tag, i, j, k, l in matcher.get_opcodes():

        if tag == "equal":
            continue

        x, y = a[i:j], b[k:l]

        nx = [t for t in x if t.isdecimal()]
        ny = [t for t in y if t.isdecimal()]

        if nx == ny:
            continue

        split_candidate = (
            bool(x and y)
            and all(t.isdecimal() for t in x + y)
            and (
                (len(x) > 1 and len(y) == 1)
                or (len(y) > 1 and len(x) == 1)
            )
            and "".join(x) == "".join(y)
        )

        if split_candidate:
            status = "NUMERIC_FRAGMENTATION_CANDIDATE"

        elif nx and ny:
            status = "NUMERIC_SUBSTITUTION_REVIEW"

        elif nx:
            status = "NUMERIC_OMISSION_OR_BOUNDARY_REVIEW"

        else:
            status = "NUMERIC_INSERTION_OR_BOUNDARY_REVIEW"

        observations.append({
            "status": status,
            "left_tokens": x,
            "right_tokens": y,
            "left_numbers": nx,
            "right_numbers": ny,
            "left_context": a[max(0, i-10):min(len(a), j+10)],
            "right_context": b[max(0, k-10):min(len(b), l+10)],
            "left_range": [i, j],
            "right_range": [k, l],
            "numeric_equivalence_verified": False,
            "automatic_join": False,
        })

    return rr.seal({
        "left_sha256": dr.digest_text(left),
        "right_sha256": dr.digest_text(right),
        "observations": observations,
        "consensus_text": None,
        **safeguards(),
    }, "numeric_review_sha256")
