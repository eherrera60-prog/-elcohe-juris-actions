
from documentary_anchors_165 import (
    build_documentary_anchors,
    resolve_documentary_anchors,
)


def evidence():
    return [
        {
            "id": "A",
            "text": "Texto documental original de prueba.",
        },
        {
            "id": "B",
            "text": "Segundo fragmento documental autorizado.",
        },
        {
            "id": "C",
            "title": "Referencia sin texto documental",
        },
    ]


def test_deterministic_catalog():
    assert build_documentary_anchors(evidence()) == (
        build_documentary_anchors(evidence())
    )


def test_metadata_excluded():
    anchors = build_documentary_anchors(evidence())
    assert all(
        a["evidence_id"] != "C"
        for a in anchors.values()
    )


def test_literal_reconstruction():
    items = evidence()
    anchors = build_documentary_anchors(items)
    identifier = next(iter(anchors))

    result = resolve_documentary_anchors(
        {"evidence_ids": ["A"], "anchor_ids": [identifier]},
        items,
        anchors,
    )

    assert result["status"] == "ANCHORS_RESOLVED"
    assert result["documentary_links"][0]["quote"] == items[0]["text"]
    assert result["semantic_verified"] is False
    assert result["review_required"] is True


def test_invented_anchor_rejected():
    items = evidence()
    result = resolve_documentary_anchors(
        {"evidence_ids": ["A"], "anchor_ids": ["INVENTED"]},
        items,
        build_documentary_anchors(items),
    )
    assert result["status"] == "ANCHORS_REJECTED"


def test_wrong_association_rejected():
    items = evidence()
    anchors = build_documentary_anchors(items)

    result = resolve_documentary_anchors(
        {
            "evidence_ids": ["B"],
            "anchor_ids": [next(iter(anchors))],
        },
        items,
        anchors,
    )
    assert result["reason"] == "ANCHOR_EVIDENCE_NOT_CITED"


def test_missing_anchor_rejected():
    items = evidence()

    result = resolve_documentary_anchors(
        {"evidence_ids": ["A"], "anchor_ids": []},
        items,
        build_documentary_anchors(items),
    )
    assert result["reason"] == "MISSING_TEXTUAL_ANCHOR"


def test_altered_catalog_rejected():
    items = evidence()
    anchors = build_documentary_anchors(items)
    identifier = next(iter(anchors))
    anchors[identifier]["quote"] = "Texto alterado."

    result = resolve_documentary_anchors(
        {"evidence_ids": ["A"], "anchor_ids": [identifier]},
        items,
        anchors,
    )
    assert result["reason"] == "UNAUTHORIZED_OR_ALTERED_ANCHOR"


def test_metadata_only():
    items = evidence()

    result = resolve_documentary_anchors(
        {"evidence_ids": ["C"], "anchor_ids": []},
        items,
        build_documentary_anchors(items),
    )
    assert result["status"] == "NO_TEXTUAL_ANCHORS"
    assert result["semantic_verified"] is False


def test_whitespace_only_excluded():
    assert build_documentary_anchors(
        [{"id": "A", "text": " " * 100}]
    ) == {}


def test_long_text_exact_offsets():
    items = [{"id": "A", "text": "Fragmento documental. " * 100}]
    anchors = build_documentary_anchors(items)

    assert len(anchors) > 1

    for anchor in anchors.values():
        assert anchor["quote"] == items[0]["text"][
            anchor["start"]:anchor["end"]
        ]
        assert len(anchor["quote"]) <= 400


def test_unauthorized_evidence_rejected():
    items = evidence()

    result = resolve_documentary_anchors(
        {"evidence_ids": ["UNKNOWN"], "anchor_ids": []},
        items,
        build_documentary_anchors(items),
    )
    assert result["reason"] == "UNAUTHORIZED_EVIDENCE"


def test_duplicate_anchor_rejected():
    items = evidence()
    anchors = build_documentary_anchors(items)
    identifier = next(iter(anchors))

    result = resolve_documentary_anchors(
        {
            "evidence_ids": ["A"],
            "anchor_ids": [identifier, identifier],
        },
        items,
        anchors,
    )
    assert result["reason"] == "INVALID_ANCHOR_IDS"
