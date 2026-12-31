"""Explicit read-only integration with the normative engine.

Documentary candidates remain separate from the original
engine result and never become verified legal payloads.
"""

import re
import copy
import hashlib

from pathlib import Path
from collections import Counter

import documentary_resolution_165 as rr
import documentary_reconstruction_165 as dr
import documentary_normative_adapter_165 as da

VERSION = "1.0.0"

SOURCE_LAWS = {
    "d1bb306a60c32df70920c5e0a07e4e555fe7e394758069fecb0093e945245797":
        "834",
    "68f4920073fe7c7589e1b19aa339fd0ff4d9d995599e849a5db86126f2734cfd":
        "834",
    "9987085a336646f3ca9e242adb0212b131367cd423499e8bd3a77054a3599587":
        "845",
}

MAX_SOURCE_BYTES = 16*1024**2
MAX_FRAGMENT_CHARACTERS = 50000

def require(condition,message):

    if not condition:
        raise ValueError(message)

def safeguards():

    return {
        **da.safeguards(),
        "source_byte_identity_checked": False,
        "documentary_candidate_is_verified_article": False,
        "original_engine_result_replaced": False,
        "automatic_editorial_removal": False,
        "automatic_nested_text_selection": False,
        "reproduced_article_verified": False,
        "editorial_identity_verified": False,
        "normative_divergence_excluded": False,
    }

def lexical_signal(context,word):

    tokens = re.findall(
        r"[a-z]+",
        da.auxiliary(context),
    )

    word = da.auxiliary(word)

    if word in tokens:

        return {
            "matched": True,
            "method": "EXACT_AUXILIARY_TOKEN",
            "observed_tokens": [word],
        }

    for left,right in zip(tokens,tokens[1:]):

        if (
            len(left) >= 3
            and len(right) >= 1
            and left+right == word
        ):

            return {
                "matched": True,
                "method": "FRAGMENTED_LEXICAL_CANDIDATE",
                "observed_tokens": [left,right],
            }

    return {
        "matched": False,
        "method": "NO_MATCH",
        "observed_tokens": [],
    }

def review_editorial(record):

    base = da.classify_residual(record)

    observation = record["observation"]

    context = " ".join(
        observation["right_context"]
    )

    themes = {
        "90": (
            "determinacion","hechos","probar"
        ),
        "91": (
            "designacion","testigos"
        ),
        "93": (
            "determinacion","calendario","informativo"
        ),
        "96": (
            "convocatoria","testigos"
        ),
    }

    words = themes.get(
        record["article_label"],()
    )

    signals = {
        word: lexical_signal(context,word)
        for word in words
    }

    thematic = bool(signals) and all(
        signal["matched"]
        for signal in signals.values()
    )

    structural = (
        base["numbered_heading_signal"]
        or base["isolated_number_signal"]
    )

    classification = (
        "EDITORIAL_STRUCTURE_VARIANT_CANDIDATE"
        if thematic and structural
        else "NUMERIC_VARIANT_REVIEW_REQUIRED"
    )

    return rr.seal({
        "law": "834",
        "article_label": record["article_label"],
        "classification": classification,
        "original_observation": observation,
        "lexical_signals": signals,
        "thematic_context": thematic,
        "structural_signal": structural,
        "source_review_sha256":
            record["residual_review_sha256"],
        "previous_classification":
            base["classification"],
        "original_text_modified": False,
        "numeric_equivalence_verified": False,
        **safeguards(),
    },"editorial_bridge_sha256")

def source_identity(path,law):

    path = Path(path)
    law = da.normalize_law(law)

    require(
        path.is_file(),
        "SOURCE_FILE_NOT_FOUND",
    )

    require(
        0 < path.stat().st_size <= MAX_SOURCE_BYTES,
        "SOURCE_SIZE_LIMIT",
    )

    raw = path.read_bytes()

    digest = hashlib.sha256(raw).hexdigest()

    require(
        SOURCE_LAWS.get(digest) == law,
        "SOURCE_INSTRUMENT_IDENTITY_MISMATCH",
    )

    return {
        "source_sha256": digest,
        "law": law,
        "source_bytes": len(raw),
        "source_byte_identity_checked": True,
    }

class NormativeBridge:

    def __init__(self,adapter):

        require(
            isinstance(adapter,da.DocumentaryAdapter),
            "INVALID_DOCUMENTARY_ADAPTER",
        )

        self.adapter = adapter

    def locate(
        self,
        *,
        pages,
        kind,
        number,
        article,
        source_path,
        engine_locator=None,
    ):

        if engine_locator is None:

            from normative_engine_165 import (
                locate_instrument_article
            )

            engine_locator = locate_instrument_article

        require(
            callable(engine_locator),
            "INVALID_ENGINE_LOCATOR",
        )

        original = engine_locator(
            pages,kind,number,article
        )

        result = {
            "original_engine_result": copy.deepcopy(
                original
            ),
            "documentary_candidates": [],
            "documentary_candidate_count": 0,
            "documentary_status":
                "DOCUMENTARY_AUGMENTATION_NOT_APPLIED",
            "selected_documentary_fragment": None,
            **safeguards(),
        }

        if da.auxiliary(str(kind)) not in {
            "ley","law"
        }:

            return result

        try:

            law = da.normalize_law(str(number))

            label = da.normalize_article(article)

            identity = source_identity(
                source_path,law
            )

        except (ValueError,OSError) as exc:

            result["documentary_status"] = (
                "DOCUMENTARY_IDENTITY_REVIEW_REQUIRED"
            )

            result["documentary_reason"] = str(exc)

            return result

        lookup = self.adapter.lookup(law,label)

        candidates = [
            candidate
            for candidate
            in lookup["documentary_candidates"]
            if candidate["source_sha256"]
            == identity["source_sha256"]
        ]

        result.update({
            "law": law,
            "article_label": label,
            "documentary_candidates": candidates,
            "documentary_candidate_count":
                len(candidates),
            "documentary_status": (
                "SOURCE_BOUND_DOCUMENTARY_CANDIDATES"
                if candidates
                else "NO_MATCHING_SOURCE_CANDIDATE"
            ),
            "source_byte_identity_checked": True,
            "source_identity": identity,
        })

        return result

    def nested_candidates(
        self,law,parent,article
    ):

        law = da.normalize_law(law)
        parent = da.normalize_article(parent)
        label = da.normalize_article(article)

        lookup = self.adapter.lookup_nested(
            law,parent,label
        )

        output = []

        if law != "845":

            return output

        entries = self.adapter.index.get(
            (law,parent),[]
        )

        if len(entries) != 1:

            return output

        fragment = entries[0]["fragment"]

        observations = []

        for (p,n),records in self.adapter.nested.items():

            if p == parent:

                observations.extend(records)

        observations.sort(
            key=lambda item:item["absolute_start"]
        )

        starts = [
            item["absolute_start"]
            for item in observations
        ]

        require(
            len(starts) == len(set(starts)),
            "AMBIGUOUS_NESTED_BOUNDARY",
        )

        for observed in lookup["heading_observations"]:

            start = observed["absolute_start"]

            following = [
                position
                for position in starts
                if position > start
            ]

            end = (
                min(following)
                if following
                else fragment["source_end"]
            )

            relative_start = (
                start-fragment["source_start"]
            )

            relative_end = (
                end-fragment["source_start"]
            )

            require(
                0 <= relative_start
                < relative_end
                <= len(fragment["text"]),
                "INVALID_NESTED_INTERVAL",
            )

            text = fragment["text"][
                relative_start:relative_end
            ]

            require(
                0 < len(text)
                <= MAX_FRAGMENT_CHARACTERS,
                "NESTED_TEXT_LIMIT",
            )

            require(
                text.startswith(
                    observed["observed_heading"]
                ),
                "NESTED_HEADING_MISMATCH",
            )

            output.append(rr.seal({
                "law": law,
                "autonomous_article": parent,
                "reproduced_article_candidate": label,
                "observed_label":
                    observed["observed_label"],
                "proposed_label":
                    observed["proposed_label"],
                "source_sha256":
                    fragment["source_sha256"],
                "parent_text_sha256":
                    fragment["text_sha256"],
                "source_start": start,
                "source_end": end,
                "documentary_text": text,
                "text_sha256": dr.digest_text(text),
                "boundary_basis": (
                    "NEXT_OBSERVED_INTERNAL_HEADING"
                    if following
                    else "PARENT_CANDIDATE_END"
                ),
                "status":
                    "SUBORDINATE_INTERVAL_REVIEW_REQUIRED",
                "original_text_modified": False,
                "selected_fragment": None,
                **safeguards(),
            },"nested_interval_sha256"))

        return output
