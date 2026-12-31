
"""Deterministic documentary anchors; no semantic certification."""

import hashlib
import json


def build_documentary_anchors(evidence):
    """Create request-scoped anchors from supplied textual evidence only."""
    anchors = {}

    for item in evidence:
        identifier = item.get("id")
        text = item.get("text")

        if not isinstance(identifier, str) or not identifier:
            continue

        if not isinstance(text, str) or not text.strip():
            continue

        start = 0

        while start < len(text):
            end = min(start + 400, len(text))

            if end < len(text):
                boundary = text.rfind(" ", start + 100, end)
                if boundary > start:
                    end = boundary

            quote = text[start:end]

            if len(" ".join(quote.split())) >= 12:
                identity = json.dumps(
                    [identifier, start, end, quote],
                    ensure_ascii=False,
                    separators=(",", ":"),
                )

                digest = hashlib.sha256(
                    identity.encode("utf-8")
                ).hexdigest()

                anchor_id = "ANCHOR-" + digest

                anchors[anchor_id] = {
                    "anchor_id": anchor_id,
                    "evidence_id": identifier,
                    "start": start,
                    "end": end,
                    "quote": quote,
                }

            start = end

    return anchors


def resolve_documentary_anchors(output, evidence, anchors):
    """Resolve authorized anchors without trusting generated quotations."""

    def rejected(reason):
        return {
            "status": "ANCHORS_REJECTED",
            "reason": reason,
            "documentary_links": [],
            "semantic_verified": False,
            "review_required": True,
        }

    if not isinstance(output, dict):
        return rejected("INVALID_OUTPUT")

    selected = output.get("anchor_ids", [])
    cited = output.get("evidence_ids", [])

    if (
        not isinstance(selected, list)
        or len(selected) > 12
        or any(not isinstance(i, str) for i in selected)
        or len(set(selected)) != len(selected)
    ):
        return rejected("INVALID_ANCHOR_IDS")

    if (
        not isinstance(cited, list)
        or any(not isinstance(i, str) for i in cited)
    ):
        return rejected("INVALID_EVIDENCE_IDS")

    by_id = {item["id"]: item for item in evidence}

    if any(i not in by_id for i in cited):
        return rejected("UNAUTHORIZED_EVIDENCE")

    # Reconstruct the authorized catalog independently.
    expected = build_documentary_anchors(evidence)
    links = []

    for anchor_id in selected:
        anchor = anchors.get(anchor_id)

        if not anchor or anchor != expected.get(anchor_id):
            return rejected("UNAUTHORIZED_OR_ALTERED_ANCHOR")

        identifier = anchor["evidence_id"]

        if identifier not in cited:
            return rejected("ANCHOR_EVIDENCE_NOT_CITED")

        text = by_id[identifier].get("text")

        if not isinstance(text, str):
            return rejected("ANCHOR_WITHOUT_TEXT")

        quote = text[anchor["start"]:anchor["end"]]

        if quote != anchor["quote"]:
            return rejected("ANCHOR_TEXT_MISMATCH")

        links.append({
            "id": identifier,
            "quote": quote,
            "anchor_id": anchor_id,
            "start": anchor["start"],
            "end": anchor["end"],
        })

    textual_ids = {
        i for i in cited
        if isinstance(by_id[i].get("text"), str)
        and by_id[i]["text"].strip()
    }

    linked_ids = {link["id"] for link in links}

    if textual_ids - linked_ids:
        return rejected("MISSING_TEXTUAL_ANCHOR")

    return {
        "status": (
            "ANCHORS_RESOLVED"
            if links else "NO_TEXTUAL_ANCHORS"
        ),
        "documentary_links": links,
        "semantic_verified": False,
        "review_required": True,
    }
