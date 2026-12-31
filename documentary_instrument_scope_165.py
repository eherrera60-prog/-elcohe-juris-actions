"""Experimental legislative scope and documentary comparison."""

import re
import unicodedata

from collections import Counter, defaultdict
from difflib import SequenceMatcher

import documentary_reconstruction_165 as dr
import documentary_resolution_165 as rr
import documentary_concordance_165 as cc


SCOPE_VERSION = "1.0.0"

EXPECTED = {"834": 144, "845": 11}

HEADER = re.compile(
    r"(?im)^[ \t]*"
    r"(?P<quote>[\"“”«»]?)"
    r"[ \t]*art(?:[ií]culo)?"
    r"[ \t]*[.,:]?[ \t]*"
    r"(?P<label>[0-9]{1,4})"
    r"[ \t]*(?:[º°oO])?"
    r"[ \t]*[.:\-–—]+"
)

INSTRUMENT = re.compile(
    r"(?im)^[ \t]*"
    r"(?:ley[ \t]+(?:n(?:[úu]m(?:ero)?|o)\.?[ \t]*)?"
    r"|n[úu]mero[ \t]+)"
    r"(?P<number>[0-9]{1,5})\b"
)

CLOSURE = re.compile(
    r"(?im)^[ \t]*(?:DADA|DADO)\s+EN\s+"
    r"(?:LA\s+SALA|SANTO\s+DOMINGO)"
)

PAGE_MARKER = re.compile(
    r"(?m)^[ \t]*[-–—][ \t]*"
    r"\d(?:[ \t]*\d){0,4}"
    r"[ \t]*[-–—][ \t]*$"
)

OPERATION = re.compile(
    r"(?i)^[\s.:\-–—]*"
    r"(?:"
    r"se\s+(?:modifica[n]?|agrega[n]?|"
    r"adiciona[n]?|deroga[n]?|"
    r"sustituye[n]?|enm[ií]enda[n]?)"
    r"|queda[n]?\s+derogado[s]?"
    r"|el\s+art[ií]culo\s+\d+"
    r".{0,120}?queda\s+enmend"
    r"|la\s+fianza\s+a\s+que\s+se\s+refiere"
    r"|los\s+plazos\s+establecidos"
    r"|la\s+presente\s+ley"
    r")"
)

FIRST_845 = re.compile(
    r"(?i)^[\s.:\-–—]*"
    r"se\s+modifican\s+los\s+art"
)

FIRST_834 = re.compile(
    r"(?i)^[\s.:\-–—]*"
    r"constituy[eé]\s+una\s+excep"
)

REPRODUCTION = re.compile(
    r"(?i)(?:"
    r"con\s+el\s+siguiente\s+texto"
    r"|para\s+que\s+(?:diga|rija|se\s+lea)"
    r"|del\s+tenor\s+siguiente"
    r"|de\s+la\s+siguiente\s+manera"
    r"|en\s+la\s+forma\s+siguiente"
    r"|de\s+la\s+forma\s+siguiente"
    r"|en\s+los\s+siguientes\s+t[eé]rminos"
    r")"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safeguards():
    return {
        **cc.safeguards(),
        "instrument_identity_verified": False,
        "instrument_scope_verified": False,
        "independent_documentary_source": False,
        "autonomous_article_verified": False,
        "boundary_verified": False,
        "article_recovery_complete": False,
        "literal_fidelity_verified": False,
        "numeric_equivalence_verified": False,
        "automatic_number_correction": False,
        "automatic_character_replacement": False,
        "automatic_consensus_text": False,
        "automatic_text_selection": False,
        "engine_integration_authorized": False,
        "persistent_index_authorized": False,
        "review_required": True,
    }


def normalize(text):
    return " ".join(
        unicodedata.normalize("NFC", text).split()
    )


def observe(text):
    result = []

    for match in HEADER.finditer(text):

        label = match.group("label")
        context = normalize(
            text[match.end():match.end() + 300]
        )

        result.append({
            "label": label,
            "number": int(label),
            "canonical": label == str(int(label)),
            "start": match.start(),
            "end": match.end(),
            "heading": match.group(0),
            "quoted": bool(match.group("quote")),
            "operation": bool(OPERATION.search(context)),
            "first_834": bool(FIRST_834.search(context)),
            "first_845": bool(FIRST_845.search(context)),
            "context": context,
        })

    return result


def isolate_instrument(text, law):

    require(law in EXPECTED, "UNSUPPORTED_INSTRUMENT")
    require(isinstance(text, str), "INVALID_TEXT")
    require(len(text) <= 1000000, "DOCUMENT_TEXT_LIMIT")

    headings = observe(text)

    marker = "first_" + law

    first = [
        item for item in headings
        if item["number"] == 1
        and item["canonical"]
        and item[marker]
        and not item["quoted"]
    ]

    if len(first) != 1:
        return rr.seal({
            "law": law,
            "status": "INITIAL_BOUNDARY_REVIEW_REQUIRED",
            "first_candidates": first,
            "scope": None,
            **safeguards(),
        }, "scope_sha256")

    start = first[0]["start"]

    terminal = [
        item for item in headings
        if item["number"] == EXPECTED[law]
        and item["start"] > start
        and not item["quoted"]
        and item["canonical"]
        and (law != "845" or item["operation"])
    ]

    if len(terminal) != 1:
        return rr.seal({
            "law": law,
            "status": "TERMINAL_ARTICLE_REVIEW_REQUIRED",
            "terminal_candidates": terminal,
            "scope": None,
            **safeguards(),
        }, "scope_sha256")

    closure = CLOSURE.search(
        text,
        terminal[0]["end"],
    )

    if closure is None:
        return rr.seal({
            "law": law,
            "status": "LEGISLATIVE_CLOSURE_NOT_LOCATED",
            "scope": None,
            **safeguards(),
        }, "scope_sha256")

    end = closure.start()

    premature = CLOSURE.search(
        text,
        first[0]["end"],
        terminal[0]["start"],
    )

    if premature:
        return rr.seal({
            "law": law,
            "status": "PREMATURE_CLOSURE_REVIEW",
            "scope": None,
            **safeguards(),
        }, "scope_sha256")

    instruments = [
        {
            "number": item.group("number"),
            "start": item.start(),
            "end": item.end(),
        }
        for item in INSTRUMENT.finditer(text)
    ]

    adjacent = [
        item for item in instruments
        if start < item["start"] < end
        and item["number"] != law
    ]

    if adjacent:
        return rr.seal({
            "law": law,
            "status": "INTERNAL_INSTRUMENT_MARKER_REVIEW",
            "internal_markers": adjacent,
            "scope": None,
            **safeguards(),
        }, "scope_sha256")

    body = text[start:end]

    return rr.seal({
        "law": law,
        "status": "INSTRUMENT_SCOPE_CANDIDATE",
        "source_text_sha256": dr.digest_text(text),
        "scope": {
            "start": start,
            "end": end,
            "text": body,
            "text_sha256": dr.digest_text(body),
        },
        "first_heading": first[0],
        "terminal_heading": terminal[0],
        "closure": closure.group(0),
        "instrument_markers": instruments,
        "excluded_prefix_characters": start,
        "excluded_suffix_characters": len(text) - end,
        "excluded_prefix_sha256":
            dr.digest_text(text[:start]),
        "excluded_suffix_sha256":
            dr.digest_text(text[end:]),
        **safeguards(),
    }, "scope_sha256")


def reconstruct(scope_record, source_sha256):

    require(
        rr.verify(scope_record, "scope_sha256"),
        "SCOPE_INTEGRITY_FAILURE",
    )

    if scope_record["scope"] is None:
        return {
            "fragments": [],
            "pending": [],
            "observations": [],
            "status": "SCOPE_REQUIRED",
        }

    law = scope_record["law"]
    scope = scope_record["scope"]
    text = scope["text"]

    require(
        dr.digest_text(text) == scope["text_sha256"],
        "SCOPE_TEXT_INTEGRITY_FAILURE",
    )

    headings = observe(text)
    groups = defaultdict(list)
    excluded = []

    for item in headings:

        number = item["number"]

        eligible = (
            item["canonical"]
            and not item["quoted"]
            and 1 <= number <= EXPECTED[law]
        )

        if law == "845":
            eligible = eligible and item["operation"]

            if number == 1:
                eligible = eligible and item["first_845"]

        if eligible:
            groups[number].append(item)
        else:
            excluded.append(item)

    unique = {
        number: items[0]
        for number, items in groups.items()
        if len(items) == 1
    }

    ambiguous = {
        str(number): items
        for number, items in groups.items()
        if len(items) > 1
    }

    conflicts = set()

    ordered = sorted(unique.items())

    for (a, left), (b, right) in zip(
        ordered,
        ordered[1:],
    ):
        if left["start"] >= right["start"]:
            conflicts.update((a, b))

    fragments = []
    pending = []

    for number in range(1, EXPECTED[law] + 1):

        current = unique.get(number)
        following = unique.get(number + 1)

        reason = None

        if current is None:
            reason = "MISSING_OR_AMBIGUOUS_HEADING"

        elif number in conflicts:
            reason = "SEQUENCE_CONFLICT"

        elif number == EXPECTED[law]:
            end = len(text)

        elif following is None:
            reason = "FOLLOWING_HEADING_UNRESOLVED"

        elif number + 1 in conflicts:
            reason = "FOLLOWING_SEQUENCE_CONFLICT"

        elif following["start"] <= current["start"]:
            reason = "REVERSED_BOUNDARY"

        else:
            end = following["start"]

        if reason:
            pending.append({
                "article_label": str(number),
                "reason": reason,
            })
            continue

        internal = [
            item for item in headings
            if current["end"] <= item["start"] < end
        ]

        body = text[current["start"]:end]

        if not 30 <= len(body) <= 50000:
            pending.append({
                "article_label": str(number),
                "reason": "FRAGMENT_SIZE_REVIEW",
            })
            continue

        status = "AUTONOMOUS_BOUNDARY_CANDIDATE"
        reproduction_evidence = []

        if internal and law == "834":
            pending.append({
                "article_label": str(number),
                "reason": "INTERNAL_HEADING_REVIEW",
            })
            continue

        if internal and law == "845":

            introduction = text[
                current["end"]:internal[0]["start"]
            ]

            signals = list(
                REPRODUCTION.finditer(
                    normalize(introduction)
                )
            )

            reproduction_evidence = [
                item.group(0) for item in signals
            ]

            if any(
                item["operation"]
                and item["canonical"]
                and not item["quoted"]
                and 1 <= item["number"] <= 11
                for item in internal
            ):
                pending.append({
                    "article_label": str(number),
                    "reason": "INTERNAL_AUTONOMOUS_CONFLICT",
                })
                continue

            if not signals:

                if number != 1 or not current["first_845"]:
                    pending.append({
                        "article_label": str(number),
                        "reason": "REPRODUCTION_SCOPE_UNRESOLVED",
                    })
                    continue

                status = "AMENDING_BLOCK_REVIEW_REQUIRED"

            else:
                status = "NESTED_REPRODUCTION_CANDIDATE"

        record = rr.seal({
            "law": law,
            "article_label": str(number),
            "source_sha256": source_sha256,
            "scope_sha256": scope_record["scope_sha256"],
            "source_start": scope["start"] + current["start"],
            "source_end": scope["start"] + end,
            "text": body,
            "text_sha256": dr.digest_text(body),
            "internal_headings": internal,
            "reproduction_evidence": reproduction_evidence,
            "status": status,
            "selected_fragment": None,
            **safeguards(),
        }, "fragment_sha256")

        fragments.append(record)

    return {
        "fragments": fragments,
        "pending": pending,
        "observations": headings,
        "excluded_headings": excluded,
        "ambiguous_headings": ambiguous,
        "sequence_conflicts": sorted(conflicts),
        "status": "RECONSTRUCTION_REVIEW_REQUIRED",
    }


def comparison_view(text):

    markers = []

    for match in PAGE_MARKER.finditer(text):
        markers.append({
            "start": match.start(),
            "end": match.end(),
            "text": match.group(0),
            "status": "EDITORIAL_MARKER_CANDIDATE",
        })

    auxiliary = PAGE_MARKER.sub(" ", text)

    return {
        "original_sha256": dr.digest_text(text),
        "auxiliary_text": normalize(auxiliary),
        "removed_marker_candidates": markers,
        "original_modified": False,
        "editorial_classification_verified": False,
    }


def tokenize(text):

    return re.findall(
        r"\w+|[^\w\s]",
        text,
        re.UNICODE,
    )


def numeric_kind(token):

    if token.isdecimal():
        return "PURE_NUMERIC"

    if any(ch.isdigit() for ch in token):
        return "MIXED_ALPHANUMERIC"

    return "NON_NUMERIC"


def compare(left, right):

    a_view = comparison_view(left)
    b_view = comparison_view(right)

    a = tokenize(a_view["auxiliary_text"])
    b = tokenize(b_view["auxiliary_text"])

    require(
        len(a) <= 12000 and len(b) <= 12000,
        "COMPARISON_TOKEN_LIMIT",
    )

    matcher = SequenceMatcher(
        None, a, b, autojunk=False
    )

    differences = []

    for tag, i, j, k, l in matcher.get_opcodes():

        if tag == "equal":
            continue

        x, y = a[i:j], b[k:l]

        nx = [
            t for t in x
            if numeric_kind(t) == "PURE_NUMERIC"
        ]

        ny = [
            t for t in y
            if numeric_kind(t) == "PURE_NUMERIC"
        ]

        mx = [
            t for t in x
            if numeric_kind(t) == "MIXED_ALPHANUMERIC"
        ]

        my = [
            t for t in y
            if numeric_kind(t) == "MIXED_ALPHANUMERIC"
        ]

        if nx != ny:
            category = "PURE_NUMERIC_VARIANT_REVIEW"

        elif mx != my:
            category = "ALPHANUMERIC_OCR_REVIEW"

        elif all(
            not any(ch.isalnum() for ch in t)
            for t in x + y
        ):
            category = "PUNCTUATION_VARIANT"

        elif " ".join(x).casefold() == " ".join(y).casefold():
            category = "CASE_VARIANT"

        else:
            category = "TEXTUAL_VARIANT_REVIEW"

        differences.append({
            "operation": tag,
            "category": category,
            "left": x,
            "right": y,
            "left_context": a[max(0, i-8):min(len(a), j+8)],
            "right_context": b[max(0, k-8):min(len(b), l+8)],
            "left_range": [i, j],
            "right_range": [k, l],
        })

    counts = Counter(
        item["category"] for item in differences
    )

    return rr.seal({
        "left_original_sha256": a_view["original_sha256"],
        "right_original_sha256": b_view["original_sha256"],
        "left_editorial_markers":
            a_view["removed_marker_candidates"],
        "right_editorial_markers":
            b_view["removed_marker_candidates"],
        "literal_match": left == right,
        "auxiliary_match":
            a_view["auxiliary_text"] == b_view["auxiliary_text"],
        "similarity": round(matcher.ratio(), 6),
        "difference_counts": dict(counts),
        "differences": differences[:400],
        "differences_truncated": len(differences) > 400,
        "consensus_text": None,
        **safeguards(),
    }, "comparison_sha256")
