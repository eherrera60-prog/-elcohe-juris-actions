"""Conservative documentary evidence resolution."""

import math
import re

from collections import Counter, defaultdict

import documentary_reconstruction_165 as dr
import documentary_selection_165 as ds


RESOLUTION_VERSION = "1.0.1"

MAX_OBSERVATIONS = 10000
MAX_COORDINATE = 100000
POSITION_TOLERANCE = 12.0


def safeguards():
    return {
        **ds.selection_safeguards(),
        "spatial_identity_verified": False,
        "autonomous_article_verified": False,
        "heading_scope_verified": False,
        "boundary_verified": False,
        "continuity_verified": False,
        "article_recovery_complete": False,
        "literal_fidelity_verified": False,
        "independent_documentary_source": False,
        "automatic_text_selection": False,
        "automatic_text_join": False,
        "automatic_character_replacement": False,
        "engine_integration_authorized": False,
        "persistent_index_authorized": False,
        "external_transfer_authorized": False,
    }


def seal(record, field):
    return {
        **record,
        field: dr.canonical_digest(record),
    }


def verify(record, field):
    if not isinstance(record, dict):
        return False

    if field not in record:
        return False

    try:
        payload = {
            k: v for k, v in record.items()
            if k != field
        }

        return (
            dr.canonical_digest(payload)
            == record[field]
        )

    except (TypeError, ValueError):
        return False


def number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or abs(value) > MAX_COORDINATE
    ):
        raise ValueError("INVALID_COORDINATE")

    return float(value)


def numeric_label(label):
    return (
        isinstance(label, str)
        and re.fullmatch(
            r"[0-9]{1,4}", label
        ) is not None
        and int(label) > 0
    )


def normalize_position(left, top, region):
    dpi = number(region["dpi"])

    if dpi not in (300, 400, 600):
        raise ValueError("UNSUPPORTED_DPI")

    box = region["box"]

    if len(box) != 4:
        raise ValueError("INVALID_REGION")

    x, y, width, height = map(number, box)

    left = number(left)
    top = number(top)

    if (
        min(x, y, left, top) < 0
        or min(width, height) <= 0
        or left >= width
        or top >= height
    ):
        raise ValueError("POSITION_OUTSIDE_REGION")

    factor = 300 / dpi

    return (
        round((x + left) * factor, 3),
        round((y + top) * factor, 3),
    )


def make_observation(
    *,
    document_sha256,
    page,
    visibility,
    label,
    left,
    top,
    region,
    language,
    mode,
    representation_sha256,
    heading_index,
    quality_anomaly,
    source,
):
    dr.make_representation(
        document_sha256=document_sha256,
        page=page,
        visibility=visibility,
        method="STORED_RAW_TEXT",
        text="",
    )

    if not isinstance(label, str):
        raise ValueError("INVALID_LABEL")

    if not re.fullmatch(
        r"[0-9]{1,4}|[$|IlL]", label
    ):
        raise ValueError("INVALID_LABEL")

    if source not in (
        "INITIAL_OCR",
        "ADAPTIVE_OCR",
    ):
        raise ValueError("INVALID_SOURCE")

    if language not in (
        "spa", "spa_old"
    ):
        raise ValueError("INVALID_LANGUAGE")

    if type(mode) is not int or mode not in (
        3, 6, 11
    ):
        raise ValueError("INVALID_MODE")

    if not re.fullmatch(
        r"[0-9a-f]{64}",
        representation_sha256,
    ):
        raise ValueError("INVALID_REPRESENTATION_HASH")

    if (
        type(heading_index) is not int
        or heading_index < 0
    ):
        raise ValueError("INVALID_HEADING_INDEX")

    if type(quality_anomaly) is not bool:
        raise ValueError("INVALID_QUALITY_FLAG")

    x, y = normalize_position(
        left, top, region
    )

    return seal({
        "document_sha256": document_sha256,
        "page": page,
        "visibility": visibility,
        "label": label,
        "numeric_label": numeric_label(label),
        "x300": x,
        "y300": y,
        "region": region,
        "original_left": left,
        "original_top": top,
        "language": language,
        "mode": mode,
        "source": source,
        "representation_sha256":
            representation_sha256,
        "heading_index": heading_index,
        "quality_anomaly": quality_anomaly,
        **safeguards(),
    }, "observation_sha256")


def verify_observation(record):
    if not verify(
        record, "observation_sha256"
    ):
        return False

    try:
        rebuilt = make_observation(
            document_sha256=
                record["document_sha256"],
            page=record["page"],
            visibility=record["visibility"],
            label=record["label"],
            left=record["original_left"],
            top=record["original_top"],
            region=record["region"],
            language=record["language"],
            mode=record["mode"],
            representation_sha256=
                record["representation_sha256"],
            heading_index=record["heading_index"],
            quality_anomaly=
                record["quality_anomaly"],
            source=record["source"],
        )

        return rebuilt == record

    except (KeyError, TypeError, ValueError):
        return False


def compatible(left, right):
    return (
        abs(left["x300"] - right["x300"])
            <= POSITION_TOLERANCE
        and abs(left["y300"] - right["y300"])
            <= POSITION_TOLERANCE
    )


def cluster_observations(observations):
    if len(observations) > MAX_OBSERVATIONS:
        raise ValueError("OBSERVATION_LIMIT")

    if not observations:
        return []

    first = observations[0]
    seen = set()

    for item in observations:
        if not verify_observation(item):
            raise ValueError("INVALID_OBSERVATION")

        if any(
            item[key] != first[key]
            for key in (
                "document_sha256",
                "page",
                "visibility",
            )
        ):
            raise ValueError("MIXED_DOCUMENT_CONTEXT")

        identity = (
            item["representation_sha256"],
            item["heading_index"],
        )

        if identity in seen:
            raise ValueError("DUPLICATE_OBSERVATION")

        seen.add(identity)

    ordered = sorted(
        observations,
        key=lambda item: (
            item["y300"],
            item["x300"],
            item["observation_sha256"],
        ),
    )

    groups = []

    for item in ordered:
        eligible = [
            group for group in groups
            if all(
                compatible(item, member)
                for member in group
            )
        ]

        if len(eligible) == 1:
            eligible[0].append(item)
        else:
            groups.append([item])

    clusters = []

    for group in groups:
        labels = sorted({
            item["label"]
            for item in group
        })

        usable = [
            item for item in group
            if not item["quality_anomaly"]
        ]

        configurations = sorted({
            (
                item["language"],
                item["mode"],
                item["region"]["dpi"],
            )
            for item in usable
        })

        if len(labels) != 1:
            status = "SPATIAL_LABEL_CONFLICT"

        elif not numeric_label(labels[0]):
            status = "AMBIGUOUS_LABEL_REVIEW"

        elif not usable:
            status = "QUALITY_REVIEW_REQUIRED"

        elif len(configurations) >= 2:
            status = "MULTICONFIGURATION_CANDIDATE"

        else:
            status = "SINGLE_CONFIGURATION_CANDIDATE"

        clusters.append(seal({
            "document_sha256":
                first["document_sha256"],
            "page": first["page"],
            "visibility": first["visibility"],
            "labels": labels,
            "x300_min": min(
                item["x300"] for item in group
            ),
            "x300_max": max(
                item["x300"] for item in group
            ),
            "y300_min": min(
                item["y300"] for item in group
            ),
            "y300_max": max(
                item["y300"] for item in group
            ),
            "observation_count": len(group),
            "usable_observation_count": len(usable),
            "sources": sorted({
                item["source"] for item in group
            }),
            "configurations": [
                list(value)
                for value in configurations
            ],
            "observation_hashes": [
                item["observation_sha256"]
                for item in group
            ],
            "status": status,
            "selected_label": None,
            **safeguards(),
        }, "cluster_sha256"))

    return clusters


def inspect_page(records, observations):
    ds.validate_page_bundle(records)

    first = records[0]

    for item in observations:
        if any(
            item[key] != first[key]
            for key in (
                "document_sha256",
                "page",
                "visibility",
            )
        ):
            raise ValueError("MIXED_PAGE_CONTEXT")

    clusters = cluster_observations(
        observations
    )

    optical = defaultdict(list)

    for cluster in clusters:
        for label in cluster["labels"]:
            optical[label].append(cluster)

    textual = defaultdict(list)

    for record in records:
        for index, heading in enumerate(
            record["headings"]
        ):
            textual[heading["label"]].append({
                "method": record["method"],
                "representation_sha256":
                    record["representation_sha256"],
                "heading_index": index,
                "offset": heading["offset"],
            })

    candidates = []

    for label in sorted(
        set(optical) | set(textual)
    ):
        matches = optical[label]
        occurrences = textual[label]

        method_counts = Counter(
            item["method"]
            for item in occurrences
        )

        if len(matches) > 1:
            status = "MULTIPLE_PHYSICAL_LOCATIONS"

        elif any(
            item["status"] ==
                "SPATIAL_LABEL_CONFLICT"
            for item in matches
        ):
            status = "LABEL_CONFLICT"

        elif any(
            count > 1
            for count in method_counts.values()
        ):
            status = "TEXTUAL_DUPLICATION_REVIEW"

        elif not numeric_label(label):
            status = "AMBIGUOUS_LABEL_REVIEW"

        elif not matches:
            status = "TEXTUAL_ONLY_CANDIDATE"

        elif not occurrences:
            status = "OPTICAL_ONLY_CANDIDATE"

        elif matches[0]["status"] == (
            "QUALITY_REVIEW_REQUIRED"
        ):
            status = "QUALITY_REVIEW_REQUIRED"

        else:
            status = "CROSS_METHOD_CANDIDATE"

        candidates.append(seal({
            "label": label,
            "status": status,
            "physical_locations": len(matches),
            "textual_occurrences": occurrences,
            "cluster_hashes": [
                item["cluster_sha256"]
                for item in matches
            ],
            "selected_fragment": None,
            **safeguards(),
        }, "candidate_sha256"))

    return seal({
        "document_sha256":
            first["document_sha256"],
        "page": first["page"],
        "visibility": first["visibility"],
        "resolution_version":
            RESOLUTION_VERSION,
        "clusters": clusters,
        "candidates": candidates,
        "status_counts": dict(Counter(
            item["status"]
            for item in candidates
        )),
        "selected_method": None,
        **safeguards(),
    }, "resolution_sha256")


def fragment_metadata(candidate):
    return {
        "method": candidate["method"],
        "page": candidate["page"],
        "status": candidate["status"],
        "candidate_sha256":
            candidate["candidate_sha256"],
        "fragment_sha256":
            candidate.get("fragment_sha256"),
        "comparison_sha256":
            candidate.get("comparison_sha256"),
        "start_offset":
            candidate.get("start_offset"),
        "end_offset":
            candidate.get("end_offset"),
    }


def inspect_article(target, page_bundles):
    if not numeric_label(target):
        raise ValueError("INVALID_ARTICLE_TARGET")

    if not page_bundles:
        raise ValueError("EMPTY_DOCUMENT")

    # Correccion de interoperabilidad.
    target_number = int(target)
    following_number = target_number + 1
    following = str(following_number)

    first = page_bundles[0][0][0]

    locations = []
    following_locations = []
    bounded = []
    attempts = []

    for expected_page, bundle in enumerate(
        page_bundles, 1
    ):
        records, resolution = bundle

        ds.validate_page_bundle(records)

        if not verify(
            resolution, "resolution_sha256"
        ):
            raise ValueError("INVALID_RESOLUTION")

        if (
            records[0]["page"] != expected_page
            or resolution["page"] != expected_page
        ):
            raise ValueError("INVALID_PAGE_SEQUENCE")

        for key in (
            "document_sha256",
            "visibility",
        ):
            if (
                records[0][key] != first[key]
                or resolution[key] != first[key]
            ):
                raise ValueError(
                    "MIXED_DOCUMENT_CONTEXT"
                )

        candidates = {
            item["label"]: item
            for item in resolution["candidates"]
        }

        if following in candidates:
            following_locations.append(
                expected_page
            )

        if target not in candidates:
            continue

        match = candidates[target]

        locations.append({
            "page": expected_page,
            "status": match["status"],
            "candidate_sha256":
                match["candidate_sha256"],
        })

        for record in records:
            candidate = ds.fragment_candidate(
                record,
                target_number,
                following_number,
            )

            attempts.append(
                fragment_metadata(candidate)
            )

            if candidate["status"] == (
                "BOUNDED_FRAGMENT_CANDIDATE"
            ):
                bounded.append(candidate)

    comparison_hashes = {
        item["comparison_sha256"]
        for item in bounded
        if item.get("comparison_sha256")
    }

    literal_hashes = {
        item["fragment_sha256"]
        for item in bounded
        if item.get("fragment_sha256")
    }

    continuity_candidates = []

    for location in locations:
        left = location["page"]

        if left + 1 in following_locations:
            continuity_candidates.append({
                "start_page": left,
                "following_heading_page": left + 1,
                "status":
                    "CROSS_PAGE_BOUNDARY_REVIEW",
                "continuity_verified": False,
                "joined_text": None,
            })

    conflict_statuses = {
        "MULTIPLE_PHYSICAL_LOCATIONS",
        "LABEL_CONFLICT",
        "TEXTUAL_DUPLICATION_REVIEW",
        "QUALITY_REVIEW_REQUIRED",
    }

    if not locations:
        status = "ARTICLE_NOT_LOCATED"

    elif len(locations) > 1:
        status = "MULTIPLE_PAGE_LOCATIONS_REVIEW"

    elif locations[0]["status"] in conflict_statuses:
        status = "HEADING_IDENTITY_REVIEW"

    elif not bounded and continuity_candidates:
        status = "CROSS_PAGE_BOUNDARY_REVIEW"

    elif not bounded:
        status = "BOUNDARY_OR_CONTINUITY_REVIEW"

    elif len(comparison_hashes) > 1:
        status = "BOUNDED_TEXT_CONFLICT"

    elif len(bounded) == 1:
        status = "SINGLE_BOUNDED_FRAGMENT_REVIEW"

    else:
        status = "BOUNDED_AGREEMENT_REVIEW"

    return seal({
        "document_sha256":
            first["document_sha256"],
        "visibility": first["visibility"],
        "article": target,
        "following_label": following,
        "locations": locations,
        "following_locations":
            following_locations,
        "fragment_attempts": attempts,
        "bounded_fragments": [
            fragment_metadata(item)
            for item in bounded
        ],
        "bounded_fragment_count": len(bounded),
        "distinct_literal_hashes":
            len(literal_hashes),
        "distinct_comparison_hashes":
            len(comparison_hashes),
        "continuity_candidates":
            continuity_candidates,
        "status": status,
        "selected_fragment": None,
        "joined_text": None,
        **safeguards(),
    }, "article_resolution_sha256")
