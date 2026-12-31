"""Strict local source binding.

Documentary candidates are not verified legal texts.
No network access or persistent indexing is authorized.
"""

import io
import json
import hashlib
import copy

from pathlib import Path

from pypdf import PdfReader

import documentary_resolution_165 as rr
import documentary_reconstruction_165 as dr
import documentary_normative_adapter_165 as da
import documentary_engine_bridge_165 as bridge

VERSION = "1.0.0"

MAX_SOURCE_BYTES = 16*1024**2
MAX_PAGES = 500
MAX_TEXT_CHARACTERS = 2_000_000

def require(condition,message):

    if not condition:
        raise ValueError(message)

def digest(raw):

    return hashlib.sha256(raw).hexdigest()

def bind_source(path,law):

    law = da.normalize_law(law)
    path = Path(path)

    require(
        path.is_file(),
        "SOURCE_FILE_NOT_FOUND",
    )

    require(
        0 < path.stat().st_size <= MAX_SOURCE_BYTES,
        "SOURCE_SIZE_LIMIT",
    )

    raw = path.read_bytes()

    require(
        0 < len(raw) <= MAX_SOURCE_BYTES,
        "SOURCE_SIZE_LIMIT",
    )

    sha = digest(raw)

    require(
        bridge.SOURCE_LAWS.get(sha) == law,
        "SOURCE_INSTRUMENT_IDENTITY_MISMATCH",
    )

    reader = PdfReader(io.BytesIO(raw))

    require(
        0 < len(reader.pages) <= MAX_PAGES,
        "SOURCE_PAGE_LIMIT",
    )

    pages = []
    pieces = []
    offset = 0

    for number,page in enumerate(reader.pages,1):

        text = page.extract_text() or ""

        pieces.append(text+"\n")

        pages.append({
            "page":number,
            "text":text,
            "text_sha256":dr.digest_text(text),
            "source_start":offset,
            "source_end":offset+len(text)+1,
        })

        offset += len(text)+1

        require(
            offset <= MAX_TEXT_CHARACTERS,
            "SOURCE_TEXT_LIMIT",
        )

    text = "".join(pieces)

    return rr.seal({
        "law":law,
        "source_sha256":sha,
        "source_bytes":len(raw),
        "pages":pages,
        "page_count":len(pages),
        "source_text":text,
        "source_text_sha256":dr.digest_text(text),
        "source_byte_identity_checked":True,
        "pages_derived_from_same_source_bytes":True,
        "official_source_verified":False,
        "vigency_verified":False,
        "literal_fidelity_verified":False,
        "review_required":True,
    },"source_binding_sha256")

def engine_pages(binding):

    require(
        rr.verify(binding,"source_binding_sha256"),
        "SOURCE_BINDING_HASH_FAILURE",
    )

    require(
        dr.digest_text(binding["source_text"])
        == binding["source_text_sha256"],
        "SOURCE_TEXT_HASH_FAILURE",
    )

    reconstructed = []

    for expected,page in enumerate(binding["pages"],1):

        require(
            page["page"] == expected,
            "PAGE_SEQUENCE_FAILURE",
        )

        require(
            dr.digest_text(page["text"])
            == page["text_sha256"],
            "PAGE_TEXT_HASH_FAILURE",
        )

        reconstructed.append(page["text"]+"\n")

    require(
        "".join(reconstructed) == binding["source_text"],
        "PAGE_SOURCE_TEXT_MISMATCH",
    )

    return [
        {"page":page["page"],"text":page["text"]}
        for page in binding["pages"]
    ]

def validate_candidate(candidate,binding):

    engine_pages(binding)

    require(
        candidate["law"] == binding["law"],
        "CANDIDATE_INSTRUMENT_MISMATCH",
    )

    require(
        candidate["source_sha256"]
        == binding["source_sha256"],
        "CANDIDATE_SOURCE_MISMATCH",
    )

    start = candidate["source_start"]
    end = candidate["source_end"]
    text = candidate["documentary_text"]

    require(
        0 <= start < end <= len(binding["source_text"]),
        "CANDIDATE_INTERVAL_FAILURE",
    )

    require(
        binding["source_text"][start:end] == text,
        "CANDIDATE_SOURCE_REPRODUCTION_FAILURE",
    )

    require(
        dr.digest_text(text)
        == candidate["text_sha256"],
        "CANDIDATE_TEXT_HASH_FAILURE",
    )

    require(
        candidate.get("article_verified") is False,
        "UNAUTHORIZED_ARTICLE_VERIFICATION",
    )

    require(
        candidate.get("official_source_verified") is False,
        "UNAUTHORIZED_OFFICIAL_VERIFICATION",
    )

    require(
        candidate.get("vigency_verified") is False,
        "UNAUTHORIZED_VIGENCY_VERIFICATION",
    )

    return True

class BoundDocumentaryService:

    def __init__(self,adapter):

        require(
            isinstance(adapter,da.DocumentaryAdapter),
            "INVALID_ADAPTER",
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
        original_locator,
    ):

        require(
            callable(original_locator),
            "INVALID_ORIGINAL_LOCATOR",
        )

        if str(kind).lower().strip() != "ley":

            return original_locator(
                pages,kind,number,article
            )

        try:

            law = da.normalize_law(str(number))

        except ValueError:

            return original_locator(
                pages,kind,number,article
            )

        binding = bind_source(source_path,law)

        verified_pages = engine_pages(binding)

        require(
            pages == verified_pages,
            "SUPPLIED_PAGES_SOURCE_MISMATCH",
        )

        original = original_locator(
            copy.deepcopy(verified_pages),
            kind,number,article,
        )

        require(
            isinstance(original,dict),
            "UNEXPECTED_ENGINE_RESULT",
        )

        lookup = self.adapter.lookup(law,article)

        candidates = []

        for candidate in lookup["documentary_candidates"]:

            if candidate["source_sha256"] != binding["source_sha256"]:
                continue

            validate_candidate(candidate,binding)

            candidates.append(copy.deepcopy(candidate))

        result = copy.deepcopy(original)

        require(
            "documentary_extension" not in result,
            "DOCUMENTARY_EXTENSION_ALREADY_PRESENT",
        )

        result["documentary_extension"] = {
            "status":(
                "SOURCE_BOUND_DOCUMENTARY_CANDIDATES"
                if candidates
                else "NO_MATCHING_SOURCE_CANDIDATE"
            ),
            "law":law,
            "article_label":da.normalize_article(article),
            "candidate_count":len(candidates),
            "candidates":candidates,
            "source_sha256":binding["source_sha256"],
            "source_binding_sha256":
                binding["source_binding_sha256"],
            **da.safeguards(),
            "source_byte_identity_checked":True,
            "pages_derived_from_same_source_bytes":True,
            "candidate_source_reproduction_checked":True,
        }

        return result
