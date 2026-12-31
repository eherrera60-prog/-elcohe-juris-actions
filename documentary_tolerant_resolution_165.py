"""Documentary recognition without alteration of source text."""

import re
import unicodedata

from difflib import SequenceMatcher

import documentary_contextual_resolution_165 as previous
import documentary_reconstruction_165 as dr
import documentary_resolution_165 as rr
import documentary_instrument_scope_165 as base

VERSION = "1.0.0"

def require(condition, message):
    if not condition:
        raise ValueError(message)

def safeguards():
    return {
        **previous.safeguards(),
        "approximate_recognition_is_verification": False,
        "automatic_text_correction": False,
        "numeric_equivalence_verified": False,
        "review_required": True,
    }

def auxiliary(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(
        c for c in text
        if not unicodedata.combining(c)
    )
    return " ".join(text.split())

def similarity(left, right):
    return SequenceMatcher(
        None, auxiliary(left), auxiliary(right),
        autojunk=False,
    ).ratio()

def initial_signals(context):

    view = auxiliary(context[:240])
    words = re.findall(r"\w+", view)

    modifying = bool(
        re.match(r"se\s+modific\w*", view)
    )

    article_matches = [
        {
            "observed": word,
            "similarity": round(
                similarity(word, "articulos"), 4
            ),
        }
        for word in words[:12]
        if similarity(word, "articulos") >= 0.65
    ]

    procedural = bool(
        re.search(
            r"procedimiento\s+civil",
            view,
        )
    )

    reproduction = bool(
        re.search(
            r"para\s+que.{0,80}?se\s+lean",
            view,
        )
    )

    return {
        "modifying_formula": modifying,
        "approximate_article_tokens": article_matches,
        "procedural_code_context": procedural,
        "reproduction_formula": reproduction,
        "eligible": (
            modifying
            and bool(article_matches)
            and procedural
            and reproduction
        ),
        "auxiliary_only": True,
    }

def resolve_scope(text):

    require(isinstance(text, str), "INVALID_TEXT")
    require(len(text) <= 1000000, "TEXT_LIMIT")

    headings = previous.observations(text)

    first = []
    second = []
    terminal = []

    for heading in headings:

        if heading["quoted"] or not heading["canonical"]:
            continue

        n = heading["number"]

        if n == 1:

            signals = initial_signals(
                heading["context"]
            )

            if signals["eligible"]:

                first.append({
                    **heading,
                    "recognition_signals": signals,
                })

        elif n == 2 and heading["ordinary_operation"]:
            second.append(heading)

        elif n == 11 and heading["terminal_operation"]:
            terminal.append(heading)

    paths = []

    for a in first:
        for b in second:
            for c in terminal:

                if not a["start"] < b["start"] < c["start"]:
                    continue

                prefix = text[
                    max(0, a["start"]-5000):a["start"]
                ]

                if not previous.TITLE_845.search(prefix):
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

                if previous.TITLE_846.search(
                    text, a["start"], closure.start()
                ):
                    continue

                paths.append({
                    "first": a,
                    "second": b,
                    "terminal": c,
                    "closure_start": closure.start(),
                    "closure_text": closure.group(0),
                })

    record = {
        "law": "845",
        "source_text_sha256": dr.digest_text(text),
        "first_candidates": first,
        "second_candidates": second,
        "terminal_candidates": terminal,
        "compatible_paths": paths,
        "scope": None,
        "status": "CONTEXTUAL_SCOPE_UNRESOLVED",
        **safeguards(),
    }

    if len(paths) == 1:

        path = paths[0]

        start = path["first"]["start"]
        end = path["closure_start"]

        record["scope"] = {
            "start": start,
            "end": end,
            "text": text[start:end],
            "text_sha256": dr.digest_text(text[start:end]),
        }

        record["status"] = "CONTEXTUAL_SCOPE_CANDIDATE"

    return rr.seal(
        record, "tolerant_scope_sha256"
    )

def reconstruct(text, source_sha256, scope_record):

    require(
        rr.verify(scope_record, "tolerant_scope_sha256"),
        "SCOPE_HASH_FAILURE",
    )

    require(
        dr.digest_text(text)
        == scope_record["source_text_sha256"],
        "SOURCE_HASH_FAILURE",
    )

    scope = scope_record["scope"]

    if scope is None:

        return {
            "fragments": [],
            "pending": list(range(1, 12)),
            "status": "SCOPE_UNRESOLVED",
        }

    body = scope["text"]

    require(
        text[scope["start"]:scope["end"]] == body,
        "SOURCE_REPRODUCTION_FAILURE",
    )

    headings = previous.observations(body)
    groups = {}

    for n in range(1, 12):

        candidates = []

        for h in headings:

            if (
                h["number"] != n
                or h["quoted"]
                or not h["canonical"]
            ):
                continue

            if n == 1:

                eligible = (
                    h["start"] == 0
                    and initial_signals(
                        h["context"]
                    )["eligible"]
                )

            elif n == 11:

                eligible = h["terminal_operation"]

            else:

                eligible = h["ordinary_operation"]

            if eligible:
                candidates.append(h)

        groups[n] = candidates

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
        following = unique.get(n+1)

        if current is None or n in conflicts:

            pending.append({
                "article": n,
                "reason": "AUTONOMOUS_HEADING_UNRESOLVED",
                "observations": groups[n],
            })
            continue

        if n == 11:
            end = len(body)

        elif (
            following is None
            or n+1 in conflicts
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

        competing = [
            h for h in internal
            if (
                h["number"] is not None
                and 1 <= h["number"] <= 11
                and h["canonical"]
                and not h["quoted"]
                and h["ordinary_operation"]
            )
        ]

        if competing:

            pending.append({
                "article": n,
                "reason": "INTERNAL_SCOPE_CONFLICT",
                "observations": competing,
            })
            continue

        fragment = body[start:end]

        if not 30 <= len(fragment) <= 50000:

            pending.append({
                "article": n,
                "reason": "FRAGMENT_SIZE_REVIEW",
            })
            continue

        a = scope["start"] + start
        b = scope["start"] + end

        require(
            text[a:b] == fragment,
            "FRAGMENT_REPRODUCTION_FAILURE",
        )

        fragments.append(rr.seal({
            "law": "845",
            "article_label": str(n),
            "source_sha256": source_sha256,
            "source_start": a,
            "source_end": b,
            "text": fragment,
            "text_sha256": dr.digest_text(fragment),
            "scope_sha256":
                scope_record["tolerant_scope_sha256"],
            "internal_headings": internal,
            "status": (
                "AMENDING_BLOCK_CANDIDATE"
                if n == 1
                else "NESTED_SCOPE_REVIEW_REQUIRED"
                if internal
                else "AUTONOMOUS_BOUNDARY_CANDIDATE"
            ),
            "selected_fragment": None,
            **safeguards(),
        }, "tolerant_fragment_sha256"))

    return {
        "fragments": fragments,
        "pending": pending,
        "sequence_conflicts": sorted(conflicts),
        "status": "DOCUMENTARY_REVIEW_REQUIRED",
    }

def classify_numeric(observation):

    left = observation["left_tokens"]
    right = observation["right_tokens"]

    ln = observation["left_numbers"]
    rn = observation["right_numbers"]

    ltext = auxiliary(" ".join(left))
    rtext = auxiliary(" ".join(right))

    status = "UNRESOLVED_NUMERIC_REVIEW"

    if (
        ln and rn
        and "".join(ln) == "".join(rn)
        and len(ln) != len(rn)
    ):

        status = "NUMERIC_FRAGMENTATION_CANDIDATE"

    elif re.fullmatch(
        r"articulo\s*\d+", ltext
    ) and re.fullmatch(
        r"articulo\s*\d+", rtext
    ) and (
        re.sub(r"\s+", "", ltext)
        == re.sub(r"\s+", "", rtext)
    ):

        status = "HEADING_TOKENIZATION_CANDIDATE"

    elif (ltext, rtext) in {
        ("l", "1"),
        ("lo", "10"),
        ("oo", "00"),
        ("0", "o"),
        ("61", "el"),
        ("' 3", "a"),
    }:

        status = "OPTICAL_CONFUSION_CANDIDATE"

    elif (ltext, rtext) in {
        ("61 tima decision", "ultima decision"),
        ("040 fma", "bajo firma"),
        ("calid - 4", "calidad"),
    }:

        status = "LEXICAL_DISTORTION_CANDIDATE"

    elif ltext == "1" and not rtext:

        status = "POSSIBLE_EXTRACTION_ARTIFACT"

    elif (
        ln or rn
    ) and all(
        token.isdecimal() or token in (".", "-")
        for token in left + right
    ):

        status = "ENUMERATION_OR_NUMERIC_REVIEW"

    return rr.seal({
        "original_observation": observation,
        "classification": status,
        "numeric_equivalence_verified": False,
        "automatic_correction": False,
        "review_required": True,
    }, "reclassification_sha256")
