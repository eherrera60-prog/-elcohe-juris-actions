"""Read-only documentary candidate adapter.

This component does not certify legal texts, select a
preferred edition or authorize persistent indexing.
"""

import re
import json
import hashlib
import unicodedata

from pathlib import Path

import documentary_resolution_165 as rr
import documentary_reconstruction_165 as dr
import documentary_tolerant_resolution_165 as tolerant

VERSION = "1.0.0"

MAX_EXPEDIENTE_BYTES = 8*1024**2

EXPECTED = {
    "834": 144,
    "845": 11,
}

def require(condition, message):

    if not condition:
        raise ValueError(message)

def safeguards():

    return {
        **tolerant.safeguards(),
        "article_verified": False,
        "official_source_verified": False,
        "vigency_verified": False,
        "literal_fidelity_verified": False,
        "legal_applicability_verified": False,
        "automatic_text_selection": False,
        "automatic_consensus_text": False,
        "automatic_number_correction": False,
        "automatic_legal_certification": False,
        "engine_integration_authorized": False,
        "persistent_index_authorized": False,
        "public_verified_payload_authorized": False,
        "review_required": True,
    }

def auxiliary(value):

    value = unicodedata.normalize(
        "NFKD", value.casefold()
    )

    value = "".join(
        c for c in value
        if not unicodedata.combining(c)
    )

    return " ".join(value.split())

def normalize_law(value):

    require(
        isinstance(value,str),
        "INVALID_INSTRUMENT",
    )

    match = re.fullmatch(
        r"(?:ley\s+(?:no\.?\s*)?)?"
        r"(834|845)(?:[-/](?:1978|78))?",
        auxiliary(value),
    )

    require(
        match is not None,
        "UNSUPPORTED_INSTRUMENT",
    )

    return match.group(1)

def normalize_article(value):

    require(
        isinstance(value,(str,int))
        and not isinstance(value,bool),
        "INVALID_ARTICLE",
    )

    match = re.fullmatch(
        r"(?:art(?:iculo)?\.?\s*)?"
        r"([1-9][0-9]{0,3})",
        auxiliary(str(value)),
    )

    require(
        match is not None,
        "INVALID_ARTICLE",
    )

    return match.group(1)

def verify_fragment(fragment, field):

    require(
        rr.verify(fragment,field),
        "FRAGMENT_HASH_FAILURE",
    )

    require(
        dr.digest_text(fragment["text"])
        == fragment["text_sha256"],
        "FRAGMENT_TEXT_HASH_FAILURE",
    )

    require(
        fragment["source_end"]
        - fragment["source_start"]
        == len(fragment["text"]),
        "FRAGMENT_INTERVAL_FAILURE",
    )

    require(
        fragment.get("selected_fragment") is None,
        "UNAUTHORIZED_FRAGMENT_SELECTION",
    )

    return fragment

def classify_residual(record):

    require(
        rr.verify(
            record,"residual_review_sha256"
        ),
        "RESIDUAL_REVIEW_HASH_FAILURE",
    )

    observation = record["observation"]

    left = auxiliary(
        " ".join(observation["left_context"])
    )

    right = auxiliary(
        " ".join(observation["right_context"])
    )

    themes = {
        "90": (
            "determinacion",
            "hechos",
            "probar",
        ),
        "91": (
            "designacion",
            "testigos",
        ),
        "93": (
            "determinacion",
            "calendario",
            "informativo",
        ),
        "96": (
            "convocatoria",
            "testigos",
        ),
    }

    label = record["article_label"]

    expected = themes.get(label,())

    thematic_context = bool(expected) and all(
        token in right for token in expected
    )

    numbered_heading = bool(
        re.search(
            r"\b[1-9]\s*\.\s*"
            r"(?:designacion|determinacion|convocatoria)",
            right,
        )
    )

    isolated_number = bool(
        re.fullmatch(
            r"[1-9]\s*\.",
            " ".join(observation["right_tokens"]),
        )
    )

    classification = (
        "EDITORIAL_STRUCTURE_VARIANT_CANDIDATE"
        if thematic_context
        and (numbered_heading or isolated_number)
        else "NUMERIC_VARIANT_REVIEW_REQUIRED"
    )

    return rr.seal({
        "law": "834",
        "article_label": label,
        "classification": classification,
        "left_context": left,
        "right_context": right,
        "thematic_context": thematic_context,
        "numbered_heading_signal": numbered_heading,
        "isolated_number_signal": isolated_number,
        "source_review_sha256":
            record["residual_review_sha256"],
        "editorial_identity_verified": False,
        "numeric_equivalence_verified": False,
        "normative_divergence_excluded": False,
        **safeguards(),
    },"editorial_review_sha256")

class DocumentaryAdapter:

    def __init__(self,path,expected_sha256):

        path = Path(path)

        require(
            path.is_file(),
            "EXPEDIENTE_NOT_FOUND",
        )

        require(
            0 < path.stat().st_size
            <= MAX_EXPEDIENTE_BYTES,
            "EXPEDIENTE_SIZE_LIMIT",
        )

        raw = path.read_bytes()

        require(
            hashlib.sha256(raw).hexdigest()
            == expected_sha256,
            "EXPEDIENTE_FILE_HASH_FAILURE",
        )

        record = json.loads(raw)

        require(
            rr.verify(record,"expediente_sha256"),
            "EXPEDIENTE_CANONICAL_HASH_FAILURE",
        )

        require(
            record["phase"] == "XIII-B.7.3.2-C.5",
            "UNSUPPORTED_EXPEDIENTE_PHASE",
        )

        require(
            record["totals"]["combined_candidates"]
            == 155,
            "COVERAGE_INVENTORY_FAILURE",
        )

        self.expediente_sha256 = (
            record["expediente_sha256"]
        )

        self.index = {}
        self.nested = {}
        self.editorial_reviews = []

        for article in record["articles_834"]:

            require(
                rr.verify(
                    article,"article_resolution_sha256"
                ),
                "ARTICLE_HASH_FAILURE",
            )

            entries = []

            for entry in article["entries"]:

                require(
                    rr.verify(entry,"entry_sha256"),
                    "ENTRY_HASH_FAILURE",
                )

                fragment = verify_fragment(
                    entry["fragment"],
                    entry["fragment_hash_field"],
                )

                entries.append({
                    "fragment": fragment,
                    "source_pages": entry["source_pages"],
                })

            self._register(
                "834",
                article["article_label"],
                entries,
            )

        for article in record["articles_845"]:

            require(
                rr.verify(
                    article,"article_resolution_sha256"
                ),
                "ARTICLE_HASH_FAILURE",
            )

            entry = article["current_entry"]

            require(
                entry is not None,
                "MISSING_ARTICLE_ENTRY",
            )

            require(
                rr.verify(entry,"entry_sha256"),
                "ENTRY_HASH_FAILURE",
            )

            fragment = verify_fragment(
                entry["fragment"],
                "tolerant_fragment_sha256",
            )

            self._register(
                "845",
                article["article_label"],
                [{
                    "fragment": fragment,
                    "source_pages": entry["source_pages"],
                }],
            )

        expected_keys = {
            (law,str(n))
            for law,total in EXPECTED.items()
            for n in range(1,total+1)
        }

        require(
            set(self.index) == expected_keys,
            "ARTICLE_LABEL_INVENTORY_FAILURE",
        )

        for review in record["nested_reviews"]:

            require(
                rr.verify(
                    review,"nested_review_sha256"
                ),
                "NESTED_REVIEW_HASH_FAILURE",
            )

            parent = review["autonomous_article"]

            fragment = self.index[
                ("845",parent)
            ][0]["fragment"]

            start = (
                review["absolute_start"]
                - fragment["source_start"]
            )

            end = (
                review["absolute_end"]
                - fragment["source_start"]
            )

            require(
                0 <= start < end <= len(fragment["text"]),
                "NESTED_INTERVAL_FAILURE",
            )

            require(
                fragment["text"][start:end]
                == review["observed_heading"],
                "NESTED_REPRODUCTION_FAILURE",
            )

            label = (
                review["proposed_label"]
                or review["observed_label"]
            )

            self.nested.setdefault(
                (parent,label),[]
            ).append(review)

        for review in record["numeric_residual_reviews"]:

            self.editorial_reviews.append(
                classify_residual(review)
            )

        require(
            len(self.editorial_reviews) == 5,
            "EDITORIAL_INVENTORY_FAILURE",
        )

    def _register(self,law,label,entries):

        key = (law,label)

        require(
            key not in self.index,
            "DUPLICATE_ARTICLE_KEY",
        )

        require(
            bool(entries),
            "EMPTY_ARTICLE_CANDIDATES",
        )

        for entry in entries:

            fragment = entry["fragment"]

            require(
                fragment["law"] == law
                and fragment["article_label"] == label,
                "INSTRUMENT_ARTICLE_MISMATCH",
            )

        self.index[key] = entries

    def lookup(self,law,article):

        law = normalize_law(law)
        label = normalize_article(article)

        entries = self.index.get((law,label),[])

        candidates = []

        for entry in entries:

            fragment = entry["fragment"]

            candidates.append({
                "law": law,
                "article_label": label,
                "source_sha256":
                    fragment["source_sha256"],
                "text_sha256":
                    fragment["text_sha256"],
                "source_start":
                    fragment["source_start"],
                "source_end":
                    fragment["source_end"],
                "source_pages":
                    entry["source_pages"],
                "characters":
                    len(fragment["text"]),
                "documentary_text":
                    fragment["text"],
                "source_status":
                    fragment["status"],
                **safeguards(),
            })

        return rr.seal({
            "law": law,
            "article_label": label,
            "status": (
                "DOCUMENTARY_CANDIDATES_REVIEW_REQUIRED"
                if candidates
                else "ARTICLE_NOT_IN_DOCUMENTARY_INVENTORY"
            ),
            "documentary_candidates": candidates,
            "candidate_count": len(candidates),
            "verified_candidates": [],
            "selected_fragment": None,
            "consensus_text": None,
            "expediente_sha256":
                self.expediente_sha256,
            **safeguards(),
        },"lookup_sha256")

    def lookup_nested(self,law,parent,article):

        law = normalize_law(law)
        parent = normalize_article(parent)
        label = normalize_article(article)

        observations = (
            self.nested.get((parent,label),[])
            if law == "845"
            else []
        )

        return rr.seal({
            "law": law,
            "autonomous_article": parent,
            "reproduced_article_candidate": label,
            "status": (
                "SUBORDINATE_HEADING_REVIEW_REQUIRED"
                if observations
                else "SUBORDINATE_HEADING_NOT_LOCATED"
            ),
            "heading_observations": observations,
            "autonomous_article_verified": False,
            "heading_scope_verified": False,
            "selected_fragment": None,
            "verified_candidates": [],
            **safeguards(),
        },"nested_lookup_sha256")
