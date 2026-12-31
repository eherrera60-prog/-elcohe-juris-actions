"""Núcleo conservador de recuperación normativa dominicana."""

from __future__ import annotations

import hashlib
import re
from io import BytesIO
from urllib.parse import urlparse, urljoin

import httpx
from pypdf import PdfReader

OFFICIAL_HOSTS = frozenset({
    "bibliotecadelcongreso.gob.do",
    "www.bibliotecadelcongreso.gob.do",
    "consultoria.gov.do",
    "www.consultoria.gov.do",
    "poderjudicial.gob.do",
})

OFFICIAL_HOSTS = frozenset(OFFICIAL_HOSTS) | frozenset({
    "ri.gob.do",
    "www.ri.gob.do",
    "sb.gob.do",
    "www.sb.gob.do",
    "dida.gob.do",
    "www.dida.gob.do",
    "tribunalconstitucional.gob.do",
    "www.tribunalconstitucional.gob.do",
    "www.poderjudicial.gob.do",
    "tse.do",
    "www.tse.do",
    "jce.gob.do",
    "www.jce.gob.do",
})

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 600

ARTICLE_HEADER = re.compile(
    r"(?im)^[ \t]*"
    r"(?:art(?:[íi]culo)?\.?)[ \t]+"
    r"(\d+(?:[-–][A-Za-z0-9]+)?)"
    r"(?=[ \t.:–—-]|$)"
    r"(?![ \t]+(?:de(?:l|[ \t]+la|[ \t]+los|[ \t]+las)?"
    r"|en|que|citado|referido|precedente|anterior|siguiente)"
    r"\b)"
)

def allowed_source(url: str) -> bool:
    try:
        p = urlparse(url)
        return (
            p.scheme == "https"
            and (p.hostname in OFFICIAL_HOSTS or url == 'https://transparencia.poderjudicial.gob.do/documentos/PDF/codigos/CodigoCivil.pdf' or url == 'https://tribunalsitestorage.blob.core.windows.net/media/3561/ley_137-11.pdf')
            and p.username is None
            and p.password is None
            and p.port in (None, 443)
            and not p.fragment
        )
    except (ValueError, TypeError, AttributeError):
        return False


def result(status, **data):
    return {
        "status": status,
        "official_host_validated": False,
        "document_recovered": False,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "vigency_status": "VIGENCY_UNDETERMINED",
        "review_required": True,
        **data,
    }


def extract_pages(data: bytes):
    if not data.startswith(b"%PDF-"):
        raise ValueError("INVALID_PDF")

    if len(data) > MAX_BYTES:
        raise ValueError("DOCUMENT_TOO_LARGE")

    reader = PdfReader(BytesIO(data))

    if reader.is_encrypted:
        raise ValueError("ENCRYPTED_PDF")

    if len(reader.pages) > MAX_PAGES:
        raise ValueError("PAGE_LIMIT_EXCEEDED")

    return [
        {
            "page": number,
            "text": page.extract_text() or "",
        }
        for number, page in enumerate(reader.pages, 1)
    ]



def documentary_article_headings(text, *, historical=False):
    """Recognize explicit headings without reconstructing OCR digits."""
    headings = list(ARTICLE_HEADER.finditer(text))

    if not historical:
        return headings

    extra = re.compile(
        r"(?im)^[ \t]*[¿¡|.:;,'!]*[ \t]*"
        r"art[.,][ \t]+(\d+)"
        r"(?=[ \t]*[.,:–—-])"
    )

    combined = sorted(
        {h.start(): h for h in [
            *extra.finditer(text), *headings
        ]}.values(),
        key=lambda h: h.start()
    )

    return [
        h for h in combined
        if not re.match(
            r"(?:[ \t]*[.,:][ \t]*\d|"
            r"[ \t]+[lI|]?[0-9])",
            text[h.end(1):]
        )
    ]


def select_historical_845_headings(text, headings):
    """Separate explicit amending provisions from embedded articles."""
    selected = []

    for heading in headings:
        value = heading.group(1)

        if not value.isdigit():
            continue

        number = int(value)

        if not 1 <= number <= 11:
            continue

        following = text[heading.end(1):]
        following = re.sub(
            r"^[\s.,:–—-]+", "", following
        )
        following = " ".join(following.split())

        if number == 1:
            pattern = r"se\s+modifican\s+los\s+art[ií]culos"
        elif number == 11:
            pattern = r"la\s+presente\s+ley\s+entrar"
        else:
            pattern = (
                r"(?:se\s+(?:modifica|agrega|"
                r"adiciona|deroga|sustituye)|"
                r"el\s+art[ií]culo\s+\d+"
                r".{0,100}?queda\s+enmend|"
                r"los\s+plazos\s+establecidos)"
            )

        if re.match(pattern, following, re.I):
            selected.append(heading)

    numbers = [int(h.group(1)) for h in selected]

    if len(numbers) != len(set(numbers)):
        return None

    if not numbers or numbers[0] != 1:
        return None

    return selected


def _locate_article_documentary_base(pages, article, instrument_number=None, *, historical=False):
    target = str(article).strip().upper().replace("–", "-")

    if not re.fullmatch(r"\d+(?:-[A-Z0-9]+)?", target):
        return result("INVALID_ARTICLE_NUMBER")

    combined = ""
    offsets = []

    for page in pages:
        offsets.append((len(combined), page["page"]))
        combined += page["text"] + "\n"

    if not combined.strip():
        return result("TEXT_EXTRACTION_UNAVAILABLE")

    def page_at(position):
        return next(
            number for offset, number in reversed(offsets)
            if offset <= position
        )

    headings = documentary_article_headings(
        combined, historical=historical
    )

    if str(instrument_number) == "845" and historical:
        selected = select_historical_845_headings(
            combined, headings
        )

        if selected is None:
            return {**(result(
                "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                article=target
            )), "boundary_review_required": True, "article_recovery_complete": False, "article_verified": False, "review_required": True, "candidates": []}

        headings = selected

        # Missing or disordered outer boundaries must not
        # silently produce a complete article candidate.
        numbers = [int(h.group(1)) for h in headings]

        if target.isdigit() and int(target) in numbers:
            requested = int(target)
            position = numbers.index(requested)

            if requested < 11 and (
                position + 1 >= len(numbers)
                or numbers[position + 1] != requested + 1
            ):
                return {**(result(
                    "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                    article=target
                )), "boundary_review_required": True, "article_recovery_complete": False, "article_verified": False, "review_required": True, "candidates": []}

    if str(instrument_number) == "44-26":
        selected = select_amending_article_headings(
            combined, headings
        )
        if selected is None:
            return {**(result(
                "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                article=target
            )), "boundary_review_required": True, "article_recovery_complete": False, "article_verified": False, "review_required": True, "candidates": []}
        headings = selected
        numbers = [int(h.group(1)) for h in headings]

        if target.isdigit():
            requested = int(target)

            if requested in numbers and requested < 31:
                if requested + 1 not in numbers:
                    return {**(result(
                        "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                        article=target
                    )), "boundary_review_required": True, "article_recovery_complete": False, "article_verified": False, "review_required": True, "candidates": []}

    matches = []

    for index, heading in enumerate(headings):
        number = heading.group(1).upper().replace("–", "-")

        if number != target:
            continue

        end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(combined)
        )

        passage = combined[heading.start():end].strip()

        if str(instrument_number) == "44-26":
            passage = clean_interleaved_legislative_headers(
                passage
            ).strip()


        matches.append({
            "article": target,
            "start_page": page_at(heading.start()),
            "end_page": page_at(max(heading.start(), end - 1)),
            "text": passage[:12000],
            "truncated": len(passage) > 12000,
            "technical_truncation": len(passage) > 12000,
            "article_recovery_complete": False,
            "documentary_completeness_status": (
                "TECHNICALLY_TRUNCATED"
                if len(passage) > 12000
                else "DOCUMENTARY_COMPLETENESS_PENDING_REVIEW"
            ),
            "following_article_detected": index + 1 < len(headings),
        })

    status = (
        "ARTICLE_NOT_LOCATED" if not matches
        else "ARTICLE_AMBIGUOUS" if len(matches) > 1
        else "ARTICLE_CANDIDATE"
    )

    return result(
        status,
        article=target,
        count=len(matches),
        candidates=matches,
    )


async def recover_document(url: str, *, allow_institutional_redirects=False):
    if not allowed_source(url):
        return result("SOURCE_NOT_ALLOWED")
    current = url
    seen = {url}
    redirects = 0
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False, trust_env=False) as client:
            while True:
                async with client.stream("GET", current) as response:
                    meta = dict(http_status=response.status_code, redirect_count=redirects,
                                official_host_validated=True, final_url=current)
                    if response.is_redirect:
                        if not allow_institutional_redirects:
                            return result("REDIRECT_REQUIRES_REVIEW", **meta)
                        target = urljoin(current, response.headers.get("location", ""))
                        if not allowed_source(target):
                            return result("REDIRECT_SOURCE_NOT_ALLOWED", **meta)
                        if target in seen or redirects >= 3:
                            return result("REDIRECT_LIMIT_OR_LOOP", **meta)
                        seen.add(target)
                        current = target
                        redirects += 1
                        continue
                    if response.status_code != 200:
                        return result("SOURCE_ACCESS_FAILED", **meta)
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(data) + len(chunk) > MAX_BYTES:
                            return result("DOCUMENT_TOO_LARGE", **meta)
                        data.extend(chunk)
                    break
        if not data.startswith(b"%PDF-"):
            return result("INVALID_PDF", **meta)
        return result("DOCUMENT_RECOVERED", **meta, document_recovered=True,
                      source_url=url, sha256=hashlib.sha256(data).hexdigest(),
                      size=len(data), content=bytes(data))
    except (httpx.HTTPError, ValueError) as exc:
        return result("SOURCE_ACCESS_FAILED", error_type=type(exc).__name__,
                      official_host_validated=True, redirect_count=redirects, final_url=current)


# Identificación conservadora de instrumentos legislativos.


INSTRUMENT_HEADER = re.compile(
    r"(?im)^[ \t]*"
    r"(ley|decreto|resoluci[oó]n)"
    r"[ \t]+"
    r"(?:(?:org[aá]nica|general|especial)[ \t]+)?"
    r"(?:(?:n[uú]m(?:ero)?\.?|no\.?|"
    r"n[°º.]|n\.?[ \t]*[°º])[ \t]*)?"
    r"(\d+(?:[ \t]*[-–][ \t]*\d+)?)"
    r"(?=[ \t.,:;–—-]|$)"
)


def normalize_instrument_number(value):
    value = str(value).strip().replace("–", "-")
    return re.sub(r"\s+", "", value)



def normalize_tc_137_document(pages):
    """Normalización conservadora de la firma textual observada."""
    if not pages:
        return pages

    first = pages[0]["text"]
    if not (
        "Ley QglyphÉÉFío. 137:11" in first
        and "COQglyphÉÉFíGRESO" in first
        and "QglyphÉÉFíACIOQglyphÉÉFíAL" in first
        and "10622" in first
    ):
        return pages

    return [
        {
            **page,
            "raw_text": page.get("raw_text", page["text"]),
            "text": page["text"]
                .replace("QglyphÉÉFí", "N")
                .replace("Ley No. 137:11", "Ley No. 137-11"),
        }
        for page in pages
    ]

def identify_instrument(pages, kind, number):
    if str(kind).lower().strip() == "ley" and str(number) == "137-11":
        pages = normalize_tc_137_document(pages)

    import unicodedata

    def fold(value):
        return "".join(
            c for c in unicodedata.normalize(
                "NFKD", str(value).lower()
            )
            if not unicodedata.combining(c)
        )

    expected_kind = fold(kind).strip()
    expected_number = normalize_instrument_number(number)

    if expected_kind == "instrumento":
        return identify_named_document(
            pages, expected_number
        )

    if expected_kind not in {
        "ley", "decreto", "resolucion"
    }:
        return result("UNSUPPORTED_INSTRUMENT_TYPE")

    if not re.fullmatch(
        r"\d+(?:-\d+)?", expected_number
    ):
        return result("INVALID_INSTRUMENT_NUMBER")

    matches = []

    for page in pages:
        for heading in INSTRUMENT_HEADER.finditer(
            page["text"]
        ):
            if (
                fold(heading.group(1)) == expected_kind
                and normalize_instrument_number(
                    heading.group(2)
                ) == expected_number
            ):
                matches.append({
                    "page": page["page"],
                    "offset": heading.start(),
                    "heading": heading.group(0).strip(),
                })


    if (
        expected_kind == "ley"
        and expected_number == "74-25"
        and len(matches) == 2
        and matches[0]["page"] == matches[1]["page"] == 1
    ):
        matches = [matches[1]]


    if (
        expected_kind == "ley"
        and len(matches) > 1
    ):
        legislative = []
        for candidate in matches:
            page = next(
                p for p in pages
                if p["page"] == candidate["page"]
            )
            before = fold(
                page["text"][:candidate["offset"]]
            )
            if re.search(
                r"el\s+congreso\s+nacional\s+"
                r"en\s+nombre\s+de\s+la\s+republica[\s:,.–—-]*$",
                before
            ):
                legislative.append(candidate)

        if len(legislative) == 1:
            matches = legislative

    if expected_kind == "ley" and not matches:
        from normative_historical_165 import historical_headings
        matches = historical_headings(pages, expected_number)

    status = (
        "INSTRUMENT_NOT_LOCATED" if not matches
        else "INSTRUMENT_AMBIGUOUS" if len(matches) > 1
        else "INSTRUMENT_CANDIDATE"
    )

    return result(
        status,
        instrument_type=expected_kind,
        instrument_number=expected_number,
        count=len(matches),
        candidates=matches,
    )


def _locate_instrument_article_before_safety(
    pages, kind, number, article
):
    identity = identify_instrument(
        pages, kind, number
    )

    if identity["status"] != "INSTRUMENT_CANDIDATE":
        return identity

    candidate = identity["candidates"][0]

    if identity["instrument_type"] == "instrumento":
        return locate_named_document_article(
            pages, identity, article
        )

    scoped = []
    started = False
    boundary_detected = False

    for page in pages:
        text = page["text"]

        if not started:
            if page["page"] != candidate["page"]:
                continue

            text = text[candidate["offset"]:]
            started = True

            heading = INSTRUMENT_HEADER.match(text)

            if heading:
                text = text[heading.end():]
            elif candidate.get("historical_formula"):
                text = text[candidate["end_offset"] - candidate["offset"]:]
            else:
                return result("INSTRUMENT_BOUNDARY_UNDETERMINED")

        following = next(
            (
                match
                for match in INSTRUMENT_HEADER.finditer(text)
                if not text[match.end():]
                .split("\n", 1)[0].strip()
            ),
            None
        )

        if following:
            text = text[:following.start()]
            boundary_detected = True

        scoped.append({
            "page": page["page"],
            "text": text,
        })

        if boundary_detected:
            break

    evidence = locate_article(
        scoped, article,
        instrument_number=identity["instrument_number"],
        historical=(
            bool(candidate.get("historical_formula"))
            or identity["instrument_number"] in {"834", "845"}
        )
    )

    evidence.update({
        "instrument_type": identity["instrument_type"],
        "instrument_number": identity["instrument_number"],
        "instrument_candidate": candidate,
        "following_instrument_detected": boundary_detected,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True,
    })

    return evidence



def locate_instrument_article(pages, kind, number, article):
    result = _locate_instrument_article_before_safety(
        pages, kind, number, article
    )

    if (
        str(kind).lower() == "ley"
        and str(number) == "834"
        and result.get("status") == "ARTICLE_CANDIDATE"
    ):
        body = separate_legislative_closure(pages)["body_pages"]
        safe = historical_834_safe_numbers(body)

        if str(article).strip() not in safe:
            result = {
                **result,
                "status": "HISTORICAL_BOUNDARY_REVIEW_REQUIRED",
                "documentary_candidates": result.get("candidates", []),
                "candidates": [],
                "article_verified": False,
                "article_recovery_complete": False,
                "boundary_review_required": True,
                "review_required": True,
            }

    return result


# Evidencia normativa integrada y revisión temporal.

TEMPORAL_PATTERNS = {
    "POSSIBLE_EXPRESS_REPEAL": re.compile(
        r"\b(?:se\s+deroga[n]?|queda[n]?\s+derogad[oa]s?|esta\s+ley\s+deroga)\b",
        re.I,
    ),
    "POSSIBLE_AMENDMENT": re.compile(
        r"\b(?:se\s+modifica[n]?|queda[n]?\s+modificad[oa]s?)\b",
        re.I,
    ),
    "POSSIBLE_ENTRY_INTO_FORCE": re.compile(
        r"\b(?:entrada\s+en\s+vigencia|"
        r"entra\s+en\s+vigencia|entrar[aá]\s+en\s+vigencia|"
        r"entrar[aá]\s+en\s+vigor)\b",
        re.I,
    ),
}


def detect_temporal_indicators(pages, limit=20):
    if not 1 <= limit <= 50:
        raise ValueError("INVALID_LIMIT")

    indicators = []

    for page in pages:
        text = page["text"]

        for kind, pattern in TEMPORAL_PATTERNS.items():
            for match in pattern.finditer(text):
                indicators.append({
                    "type": kind,
                    "page": page["page"],
                    "passage": text[
                        max(0, match.start() - 100):
                        min(len(text), match.end() + 300)
                    ],
                    "legal_effect_verified": False,
                    "review_required": True,
                })

                if len(indicators) >= limit:
                    return indicators

    return indicators


async def verify_normative_evidence(
    url, kind, number, article
):
    document = await recover_document(url)

    if not document["document_recovered"]:
        return document

    content = document.pop("content")

    try:
        pages = extract_pages(content)
    except Exception as exc:
        document.update({
            "status": "DOCUMENT_EXTRACTION_FAILED",
            "error_type": type(exc).__name__,
        })
        return document

    evidence = locate_instrument_article(
        pages, kind, number, article
    )

    indicators = detect_temporal_indicators(pages)

    evidence.update({
        "source_url": document["source_url"],
        "sha256": document["sha256"],
        "document_size": document["size"],
        "page_count": len(pages),
        "official_host_validated": True,
        "document_recovered": True,
        "temporal_indicators": indicators,
        "temporal_indicator_scope": "ENTIRE_DOCUMENT",
        "temporal_search_complete": False,
        "vigency_status": (
            "TEMPORAL_REVIEW_REQUIRED"
            if indicators
            else "VIGENCY_UNDETERMINED"
        ),
        "vigency_verified": False,
        "instrument_identity_verified": False,
        "article_verified": False,
        "review_required": True,
    })

    return evidence


def prepare_normative_pages(pages):
    """Limpieza conservadora sin alterar el texto original."""
    prepared = []
    pages = normalize_tc_137_document(pages)

    for page in pages:
        lines = []

        for line in page["text"].splitlines():
            value = line.strip()

            if re.fullmatch(
                r"CONGRESO NACIONAL",
                value, re.I
            ):
                continue

            if re.match(
                r"^ASUNTO\s*:",
                value, re.I
            ):
                continue

            if re.fullmatch(
                r"P[ÁA]G\.?\s*[\d.?\"”*]*",
                value, re.I
            ):
                continue

            lines.append(line)

        prepared.append({
            **page,
            "raw_text": page.get("raw_text", page["text"]),
            "text": "\n".join(lines),
            "review_required": True,
        })

    return prepared


LEGISLATIVE_CLOSURE = re.compile(
    r"(?im)^[ \t]*Dada\s+en\s+la\s+Sala\s+de\s+Sesiones"
    r"\s+(?:del\s+Senado|de\s+la\s+C[aá]mara\s+de\s+Diputados)"
    r"\s*,"
)


def separate_legislative_closure(pages):
    """Separa articulado y formalidades sin destruir evidencia."""
    body = []
    closure = []
    closed = False

    for page in pages:
        text = page["text"]

        if closed:
            closure.append(dict(page))
            continue

        match = LEGISLATIVE_CLOSURE.search(text)

        historical_match = re.search(
            r"(?im)^[ \t]*[¡¿|\"']?[ \t]*"
            r"d?ada\s+en\s+la\s+"
            r"(?:sala|saa|salo)\s+de\s+sesiones\s+"
            r"(?:del\s+senado|de\s+la\s+"
            r"c[aá]mara\s+de\s+diputados)\s*,",
            text
        )

        if historical_match and (
            match is None
            or historical_match.start() < match.start()
        ):
            match = historical_match

        if match:
            body.append({
                **page,
                "text": text[:match.start()].rstrip(),
            })
            closure.append({
                **page,
                "text": text[match.start():],
            })
            closed = True
        else:
            body.append(dict(page))

    return {
        "body_pages": body,
        "closure_pages": closure,
        "closure_candidate_detected": closed,
        "review_required": True,
    }


NAMED_INSTRUMENTS = {
    "CODIGO_PROCEDIMIENTO_CIVIL": (
        "codigo de procedimiento civil",
        "codigo procesal civil"
    ),
    "CODIGO_PROCESAL_PENAL": (
        "codigo procesal penal",
    ),
    "CODIGO_CIVIL": (
        "codigo civil",
    ),
    "CODIGO_TRABAJO": (
        "codigo de trabajo",
        "codigo laboral"
    ),
    "CODIGO_PENAL": (
        "codigo penal",
    ),
    "CODIGO_COMERCIO": (
        "codigo de comercio",
    ),
    "CONSTITUCION": (
        "constitucion de la republica dominicana",
        "constitucion dominicana",
        "constitucion de la republica",
        "constitucion"
    )
}


def recognize_named_instruments(query):
    import unicodedata

    if not isinstance(query, str):
        return []

    text = "".join(
        c for c in unicodedata.normalize(
            "NFKD", query.casefold()
        )
        if not unicodedata.combining(c)
    )

    text = " ".join(text.split())
    matches = []

    for identity, aliases in NAMED_INSTRUMENTS.items():
        for alias in sorted(aliases, key=len, reverse=True):
            pattern = (
                r"\b" + re.escape(alias) + r"\b"
            )

            match = re.search(pattern, text)

            if match:
                matches.append({
                    "instrument_identity": identity,
                    "matched_name": alias,
                    "position": match.start(),
                    "instrument_identity_verified": False
                })
                break

    return sorted(
        matches,
        key=lambda item: item["position"]
    )


def named_normative_reference(query):
    import unicodedata

    instruments = recognize_named_instruments(query)

    if not instruments:
        return None

    text = "".join(
        c for c in unicodedata.normalize(
            "NFKD", query.casefold()
        )
        if not unicodedata.combining(c)
    )

    text = " ".join(text.split())

    articles = []

    for match in re.finditer(
        r"\b(?:articulos?|arts?\.?)\s+"
        r"(\d+(?:[-–][a-z0-9]+)?"
        r"(?:\s*(?:,|y|e)\s*"
        r"\d+(?:[-–][a-z0-9]+)?)*)",
        text
    ):
        articles.extend(
            re.findall(
                r"\d+(?:[-–][a-z0-9]+)?",
                match.group(1)
            )
        )

    articles = list(dict.fromkeys(
        a.upper().replace("–", "-")
        for a in articles
    ))

    numbered_instrument = bool(re.search(
        r"\b(?:ley|decreto|resolucion)\s+"
        r"(?:(?:num(?:ero)?\.?|no\.?)\s*)?"
        r"\d+",
        text
    ))

    ambiguous = (
        len(instruments) > 1
        or numbered_instrument
        or len(articles) > 20
        or bool(re.search(
            r"\d+\s+(?:al|hasta)\s+\d+",
            text
        ))
    )

    references = []

    if not ambiguous and len(instruments) == 1:
        references = [
            {
                "instrument_identity":
                    instruments[0]["instrument_identity"],
                "article": article
            }
            for article in articles
        ]

    return {
        "status": (
            "NAMED_INSTRUMENT_ASSOCIATION_REVIEW_REQUIRED"
            if ambiguous
            else "NAMED_INSTRUMENT_RECOGNIZED"
        ),
        "recognized_instruments": instruments,
        "requested_articles": articles[:20],
        "references": references,
        "association_review_required": ambiguous,
        "instrument_identity_verified": False,
        "article_verified": False,
        "official_source_verified": False,
        "vigency_verified": False,
        "review_required": True
    }


def identify_named_document(pages, identity):
    import unicodedata

    identity = str(identity).strip().upper()

    if identity not in NAMED_INSTRUMENTS:
        return result("UNSUPPORTED_INSTRUMENT_TYPE")

    def fold(value):
        return "".join(
            c for c in unicodedata.normalize(
                "NFKD", value.casefold()
            )
            if not unicodedata.combining(c)
        )

    matches = []

    for page in pages[:40]:
        offset = 0

        for line in page["text"].splitlines(keepends=True):
            heading = " ".join(fold(line).split())
            heading = heading.strip(" .:-")

            aliases = NAMED_INSTRUMENTS[identity]

            accepted = {
                variant
                for alias in aliases
                for variant in (
                    alias,
                    alias + " dominicano",
                    alias + " de la republica dominicana"
                )
            }

            if (
                heading in accepted
                and (
                    identity != "CONSTITUCION"
                    or (
                        line.strip().isupper()
                        and not line.strip().endswith(".")
                    )
                )
            ):
                matches.append({
                    "page": page["page"],
                    "offset": offset,
                    "heading": line.strip()
                })

            offset += len(line)



    if identity in {"CODIGO_PENAL", "CODIGO_PROCESAL_PENAL"}:
        competing = set()

        for page in pages[:40]:
            for line in page["text"].splitlines():
                heading = " ".join(fold(line).split()).strip(" .:-")

                for other, aliases in NAMED_INSTRUMENTS.items():
                    if other == identity:
                        continue

                    accepted_other = {
                        variant
                        for alias in aliases
                        for variant in (
                            alias,
                            alias + " dominicano",
                            alias + " de la republica dominicana"
                        )
                    }

                    if heading in accepted_other:
                        competing.add(other)

        if competing:
            return result(
                "INSTRUMENT_AMBIGUOUS",
                instrument_type="instrumento",
                instrument_number=identity,
                candidates=matches,
                competing_instruments=sorted(competing),
                count=len(matches)
            )

        if len(matches) > 1:
            matches = [min(
                matches,
                key=lambda item: (item["page"], item["offset"])
            )]

    if identity == "CODIGO_TRABAJO" and len(matches) > 1:
        substantive = []
        for candidate in matches:
            page = next(
                p for p in pages
                if p["page"] == candidate["page"]
            )
            fragment = fold(
                page["text"][candidate["offset"]:]
            )
            fragment = " ".join(fragment.split())
            if re.match(
                r"codigo de trabajo de la republica dominicana "
                r"ley (?:no|num)\.?\s*16-92 "
                r"principios fundamentales",
                fragment
            ):
                substantive.append(candidate)
        if len(substantive) == 1:
            matches = substantive

    status = (
        "INSTRUMENT_NOT_LOCATED"
        if not matches
        else "INSTRUMENT_AMBIGUOUS"
        if len(matches) > 1
        else "INSTRUMENT_CANDIDATE"
    )

    return result(
        status,
        instrument_type="instrumento",
        instrument_number=identity,
        candidates=matches,
        count=len(matches)
    )



def separate_penal_embedded_law_712(pages):
    """Separa la Ley 712 reproducida dentro del Codigo Penal."""
    start_pattern = re.compile(
        r"(?im)^[ \t]*ley\s+712\s+del\s+27\s+de\s+"
        r"junio\s+del?\s+1927\b"
    )
    end_pattern = re.compile(
        r"(?im)^[ \t]*art\.\s+173\s*[.\-–—:]"
    )

    starts = [
        (i, match.start())
        for i, page in enumerate(pages)
        for match in start_pattern.finditer(page["text"])
    ]

    if len(starts) != 1:
        return pages

    start_page, start_offset = starts[0]

    ends = [
        (i, match.start())
        for i in range(start_page, len(pages))
        for match in end_pattern.finditer(pages[i]["text"])
        if i > start_page or match.start() > start_offset
    ]

    if len(ends) != 1:
        return pages

    end_page, end_offset = ends[0]

    if end_page - start_page > 5:
        return pages

    fragment = "\n".join(
        page["text"]
        for page in pages[start_page:end_page+1]
    )

    if not re.search(
        r"(?i)art\.\s+172\b", fragment
    ):
        return pages

    result_pages = []

    for i, page in enumerate(pages):
        text = page["text"]

        if start_page == end_page == i:
            text = (
                text[:start_offset]
                + "\n"
                + text[end_offset:]
            )
        elif i == start_page:
            text = text[:start_offset]
        elif i == end_page:
            text = text[end_offset:]
        elif start_page < i < end_page:
            text = ""

        result_pages.append({
            **page,
            "text": text
        })

    return result_pages


def historical_834_safe_numbers(pages):
    """Seleccion conservadora sin reconstruir numeros OCR."""
    from collections import Counter

    numbers = [
        int(match.group(1))
        for page in pages
        for match in documentary_article_headings(
            page["text"], historical=True
        )
        if match.group(1).isdigit()
    ]

    counts = Counter(numbers)

    # Numeraciones inseguras comprobadas documentalmente.
    excluded = {7, 94, 107, 181, 183}

    safe = set()

    for i, number in enumerate(numbers):
        if not 1 <= number <= 144:
            continue

        if number in excluded or counts[number] != 1:
            continue

        # No indexar como articulo completo cuando
        # falta el encabezado inmediatamente siguiente.
        if i + 1 >= len(numbers):
            continue

        if numbers[i+1] != number + 1:
            continue

        if i > 0 and numbers[i-1] >= number:
            continue

        safe.add(str(number))

    return safe



def recover_penal_712_documentary_link(pages):
    """Recupera la ley sustitutiva sin atribuirla al articulado original."""
    start_pattern = re.compile(
        r"(?im)^[ \t]*ley\s+712\s+del\s+27\s+de\s+"
        r"junio\s+del?\s+1927\b"
    )
    end_pattern = re.compile(
        r"(?im)^[ \t]*art\.\s+173\s*[.\-–—:]"
    )

    starts = [
        (i, m.start())
        for i, page in enumerate(pages)
        for m in start_pattern.finditer(page["text"])
    ]

    if len(starts) != 1:
        return None

    first, offset = starts[0]

    ends = [
        (i, m.start())
        for i in range(first, len(pages))
        for m in end_pattern.finditer(pages[i]["text"])
        if i > first or m.start() > offset
    ]

    if len(ends) != 1:
        return None

    last, end_offset = ends[0]

    if last - first > 5:
        return None

    preceding = pages[first]["text"][:offset]

    if not re.search(
        r"(?is)art\.\s+172\b.{0,500}ley\s+712\b",
        preceding
    ):
        return None

    fragments = []

    for i in range(first, last + 1):
        text = pages[i]["text"]
        begin = offset if i == first else 0
        end = end_offset if i == last else len(text)
        fragments.append(text[begin:end])

    text = "\n".join(fragments).strip()

    if not text:
        return None

    headings = documentary_article_headings(
        text, historical=True
    )

    numbers = [m.group(1) for m in headings]

    return {
        "instrument_type": "ley",
        "instrument_number": "712",
        "instrument_date": "1927-06-27",
        "documentary_relationship":
            "REPRODUCED_SUBSTITUTING_INSTRUMENT",
        "referenced_article": "172",
        "start_page": pages[first]["page"],
        "end_page": pages[last]["page"],
        "text": text[:12000],
        "truncated": len(text) > 12000,
        "detected_article_headings": numbers,
        "expected_headings_detected":
            numbers == ["1", "2", "3", "4", "5"],
        "documentary_boundary_detected": True,
        "article_recovery_complete": False,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True,
    }


def locate_named_document_article(
    pages, identity, article
):
    documentary_link = None

    if identity["instrument_number"] == "CODIGO_PENAL":
        if str(article).strip() == "172":
            documentary_link = recover_penal_712_documentary_link(pages)

        pages = separate_penal_embedded_law_712(pages)

    candidate = identity["candidates"][0]
    scoped = []
    penal_started = False

    penal_anchor_available = (
        identity["instrument_number"] == "CODIGO_PENAL"
        and any(
            re.search(
                r"(?im)^[ \t]*art\.\s+1\s*[.\-–—: ]+"
                r"la\s+infracci[oó]n\s+que\s+las\s+leyes",
                p["text"]
            )
            for p in pages
        )
    )

    for page in pages:
        if page["page"] < candidate["page"]:
            continue

        text = page["text"]

        if page["page"] == candidate["page"]:
            text = text[candidate["offset"]:]

        if penal_anchor_available:
            if not penal_started:
                first = re.search(
                    r"(?im)^[ \t]*art\.\s+1\s*[.\-–—: ]+"
                    r"la\s+infracci[oó]n\s+que\s+las\s+leyes",
                    text
                )

                if first:
                    text = text[first.start():]
                    penal_started = True
                else:
                    continue

        following = next(
            (
                match
                for match in INSTRUMENT_HEADER.finditer(text)
                if not text[match.end():]
                .split(chr(10), 1)[0].strip()
                and not (
                    identity["instrument_number"] == "CODIGO_TRABAJO"
                    and normalize_instrument_number(
                        match.group(2)
                    ) == "16-92"
                    and page["page"] == candidate["page"]
                )
            ),
            None
        )

        if following:
            text = text[:following.start()]

        scoped.append({
            "page": page["page"],
            "text": text
        })

        if following:
            break

    evidence = locate_article(scoped, article)

    if identity["instrument_number"] == "CODIGO_PENAL":
        for item in evidence.get("candidates", []):
            if str(article).strip() == "173":
                text = item.get("text", "")
                boundary = re.search(
                    r"(?im)^[ \t]*P[AÁ]RRAFO\s+II\s*"
                    r"[.:–—-]*\s*CONCUSIONES\s+COMETIDAS\s+"
                    r"POR\s+LOS\s+FUNCIONARIOS\s+P[UÚ]BLICOS"
                    r"[ \t.]*\s*\Z",
                    text
                )

                if boundary and not text[boundary.end():].strip():
                    item["following_section_heading"] = (
                        boundary.group(0).strip()
                    )
                    item["text"] = text[:boundary.start()].rstrip()
                    item["section_boundary_detected"] = True

    evidence.update({
        "instrument_type": "instrumento",
        "instrument_number": identity["instrument_number"],
        "instrument_candidate": candidate,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True
    })

    if (
        identity["instrument_number"] == "CODIGO_PENAL"
        and str(article).strip() == "172"
    ):
        for item in evidence.get("candidates", []):
            if re.search(
                r"(?i)ley\s+712\b", item.get("text", "")
            ):
                item["article_recovery_complete"] = False
                item["documentary_relationship_review_required"] = True
                item["documentary_completeness_status"] = (
                    "SUBSTITUTING_INSTRUMENT_RECOVERED_PENDING_REVIEW"
                    if documentary_link is not None
                    else "SUBSTITUTING_INSTRUMENT_NOT_RECOVERED"
                )

                if documentary_link is not None:
                    item["related_normative_documents"] = [
                        documentary_link
                    ]

    return evidence



def select_amending_article_headings(text, headings):
    selected = []

    for heading in headings:
        value = heading.group(1).strip()

        if not value.isdigit():
            continue

        number = int(value)

        introduction = re.sub(
            r"\s+", " ",
            text[heading.start():heading.start()+350]
        ).strip()

        if number == 1:
            pattern = r"objeto\b"
        elif number == 2:
            pattern = r"[aá]mbito\b"
        elif 3 <= number <= 29:
            pattern = (
                r"(?:modificaci[oó]n|adici[oó]n|"
                r"derogaci[oó]n|supresi[oó]n|"
                r"incorporaci[oó]n|sustituci[oó]n)"
                r"\s*(?:del|de|al)\b"
            )
        elif number in (30, 31, 32):
            pattern = (
                r"(?:entrada\s+en\s+vigencia|"
                r"vigencia|disposici[oó]n)\b"
            )
        else:
            continue

        if re.match(
            r"(?i)^art[ií]culo\s+\d+\s*[.\-–: ]*"
            + pattern,
            introduction
        ):
            selected.append(heading)

    numbers = [int(h.group(1)) for h in selected]

    if len(numbers) != len(set(numbers)):
        return None

    if numbers != sorted(numbers):
        return None

    return selected or None


def _clean_legislative_headers_previous(text):
    pattern = (
        r"(?im)^[ \t]*"
        r"(?:CONGRESO|CONGRE)\s+"
        r"NA(?:C|O)[IÍl1]ONAL[ \t]*\n"
        r"(?:[ \t]*\n)*"
        r"(?:[ \t]*ASUNTO[ \t]*:?[ \t]*\n)?"
        r"[ \t]*Ley\s+que\s+modifica\s+varias"
        r"[\s\S]{0,600}?"
        r"P[ÁA]G[.,]?[ \t]*\d+[ \t]*$"
    )
    return re.sub(pattern, "", text)


# Correccion especifica de delimitadores OCR de la Ley 44-26.

def locate_article(pages, article, instrument_number=None, *, historical=False):
    if str(instrument_number) == "44-26":
        pages = [
            {
                **page,
                "text": re.sub(
                    r"(?im)^([ \t]*art[ií]culo[ \t]+21[ \t]*\.)[“”\"]",
                    r"\1-",
                    page["text"]
                )
            }
            for page in pages
        ]

    evidence = _locate_article_documentary_base(
        pages, article, instrument_number, historical=historical
    )

    if str(instrument_number) == "44-26":
        for candidate in evidence.get("candidates", []):
            candidate["text"] = re.sub(
                r"(?im)^([ \t]*art[ií]culo[ \t]+21[ \t]*\.)-",
                r"\1“",
                candidate["text"]
            )


    if (
        historical
        and str(instrument_number) == "845"
        and str(article).strip() == "1"
        and evidence.get("status") == "ARTICLE_AMBIGUOUS"
    ):
        candidates = evidence.get("candidates", [])
        introductions = [
            c for c in candidates
            if re.match(
                '(?i)^[| ]*art[.,]\\s*1\\s*[.:\\s–—-]*se\\s+modifican\\s+los\\s+art[ií]culos\\s+del\\s+c[oó]digo\\b',
                re.sub(r"\s+", " ", c.get("text", "")).strip()
            )
        ]

        if len(introductions) == 1:
            primary = introductions[0]

            for candidate in candidates:
                candidate["boundary_role"] = (
                    "AMENDING_INTRODUCTION_CANDIDATE"
                    if candidate is primary
                    else "ALTERNATIVE_BOUNDARY_CANDIDATE"
                )
                candidate["article_verified"] = False
                candidate["review_required"] = True

            evidence["preferred_candidate"] = dict(primary)
            evidence["boundary_review_required"] = True
            evidence["article_recovery_complete"] = False
            evidence["article_verified"] = False
            evidence["review_required"] = True

    return evidence


def clean_interleaved_legislative_headers(text):
    pattern = (
        r"(?im)^[ \t]*"
        r"(?:(?:CONGRESO|CONGRE)\s+"
        r"NA(?:C|O)(?:[IÍl1]|[ \t]+)ONAL[ \t]*\n"
        r"(?:[ \t]*\n)*)?"
        r"(?:[ \t]*ASUNTO[ \t]*:?[ \t]*\n)?"
        r"[ \t]*Ley\s+que\s+modifica\s+varias"
        r"[\s\S]{0,600}?"
        r"74-25[\s\S]{0,100}?"
        r"2025\.[ \t]*P[ÁA]G[.,]?[ \t]*\d+[ \t]*$"
    )

    text = re.sub(pattern, "", text)

    return re.sub(
        r"(?im)^[ \t]*(?:CONGRESO|CONGRE)[ \t]+"
        r"NA(?:C|O)(?:[IÍl1]|[ \t]+)ONAL[ \t]*$",
        "",
        text
    )


_clean_legislative_headers_extended = clean_interleaved_legislative_headers

def clean_interleaved_legislative_headers(text):
    return _clean_legislative_headers_extended(
        _clean_legislative_headers_previous(text)
    )



# XIII-B.7.3.2-C.8
# Explicit documentary extension; disabled by default.

_locate_instrument_article_before_documentary_c8 = (
    locate_instrument_article
)

def locate_instrument_article(
    pages, kind, number, article, *,
    documentary_service=None,
    documentary_source_path=None,
):
    original = _locate_instrument_article_before_documentary_c8

    if documentary_service is None:
        if documentary_source_path is not None:
            raise ValueError("DOCUMENTARY_SERVICE_REQUIRED")
        return original(pages, kind, number, article)

    if documentary_source_path is None:
        raise ValueError("DOCUMENTARY_SOURCE_REQUIRED")

    from documentary_source_binding_165 import (
        BoundDocumentaryService,
    )

    if type(documentary_service) is not BoundDocumentaryService:
        raise ValueError("INVALID_DOCUMENTARY_SERVICE")

    return documentary_service.locate(
        pages=pages,
        kind=kind,
        number=number,
        article=article,
        source_path=documentary_source_path,
        original_locator=original,
    )


# C.10.8.8: conservative structural recovery for Law 845.
# Only active when a unique explicit legislative heading and the complete
# ordered outer sequence are present. Never changes document authority.
_c1088_previous_locator = locate_instrument_article
_c1088_previous_identity = identify_instrument

def _c1088_845_structure(pages):
    import unicodedata
    text = "\n".join(p["text"] for p in pages)
    def fold(s):
        return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    # A descriptive title and a legislative heading are not two instruments.
    headers = list(INSTRUMENT_HEADER.finditer(text))
    legislative = []
    for h in headers:
        if fold(h.group(1)) != "ley" or normalize_instrument_number(h.group(2)) != "845":
            continue
        prefix = fold(text[:h.start()])
        if re.search(r"el\s+congreso\s+nacional\s+en\s+nombre\s+de\s+la\s+republica\s+ha\s+dado\s+la\s+siguiente\s+ley\s*$", prefix):
            legislative.append(h)
    if len(legislative) != 1:
        return None
    head = legislative[0]
    closure = LEGISLATIVE_CLOSURE.search(text, head.end())
    end = closure.start() if closure is not None else len(text)
    # Reject competing instrument headings, even if the outer sequence appears.
    if any(fold(h.group(1)) != "ley" or normalize_instrument_number(h.group(2)) != "845" for h in headers if h.start() < end):
        return None
    if len([h for h in headers if h.start() < head.start()]) > 1:
        return None
    if any(head.end() <= h.start() < end for h in headers):
        return None
    patterns = {
        1:r"se\s+modifican\s+los\s+articulos\s+del\s+co\s*digo\s+de\s+procedimiento\s+civil",
        2:r"se\s+agrega\s+el\s+parrafo\s+11\s+al\s+articulo\s+(?:1|i)\s+del\s+codigo\s+de\s+procedimiento\s+civil",
        3:r"se\s+agrega\s+un\s+parrafo\s+al\s+articulo\s+83\s+del\s+codigo\s+de\s+procedimiento\s+civil",
        4:r"el\s+articulo\s+16\s+del\s+codigo\s+civil\s+queda\s+enmendado",
        5:r"se\s+modifica\s+el\s+articulo\s+45\s+de\s+la\s+ley\s+de\s+organizacion\s+judicial",
        6:r"se\s+modifica\s+el\s+articulo\s+631\s+del\s+codigo\s+de\s+comercio",
        7:r"se\s+modifica\s+el\s+articulo\s+1003\s*,?\s*del\s+codigo\s+de\s+procedimiento\s+civil",
        8:r"la\s+fianza\s+a\s+que\s+se\s+refiere\s+el\s+articulo\s+12\s+de\s+la\s+ley\s+de\s+casacion",
        9:r"quedan\s+derogados\s+los\s+articulos",
        10:r"los\s+plazos\s+establecidos\s+en\s+la\s+presente\s+ley",
        11:r"la\s+presente\s+ley\s+entr\s*ara\s+en\s+vigor",
    }
    selected=[]
    for h in documentary_article_headings(text, historical=True):
        if not head.end() <= h.start() < end or not h.group(1).isdigit():
            continue
        n=int(h.group(1)); pattern=patterns.get(n)
        following=fold(text[h.end(1):h.end(1)+400]).lstrip(" \t\n.,:–—-")
        if pattern and re.match(pattern,following):
            selected.append((n,h.start()))
    if [n for n,_ in selected] != list(range(1,12)):
        return None
    # The registry strips the legislative closure before calling the locator.
    # Accept that bounded input only if the full terminal formula is explicit.
    terminal = " ".join(fold(text[selected[-1][1]:end]).split())
    if not re.fullmatch(r"art(?:iculo)?\.?\s+11\s*[.:-]+\s*la presente ley entr\s*ara en vigor tres meses despues de su publicacion oficial\s*\.",terminal):
        return None
    return text,head,selected,end

def locate_instrument_article(pages, kind, number, article, *, documentary_service=None, documentary_source_path=None):
    # Respect the existing bound-service path; never bypass its verification.
    if documentary_service is not None or documentary_source_path is not None or str(kind).lower().strip() != "ley" or normalize_instrument_number(number) != "845":
        return _c1088_previous_locator(pages,kind,number,article,documentary_service=documentary_service,documentary_source_path=documentary_source_path)
    structure=_c1088_845_structure(pages)
    if structure is None:
        return _c1088_previous_locator(pages,kind,number,article)
    text,head,selected,closure=structure
    target=str(article).strip()
    if target not in {str(n) for n,_ in selected}:
        return _c1088_previous_locator(pages,kind,number,article)
    offsets=[]; position=0
    for p in pages:
        offsets.append((position,p["page"])); position += len(p["text"])+1
    def page_at(pos):
        return next(n for offset,n in reversed(offsets) if offset<=pos)
    index=int(target)-1; start=selected[index][1]; end=selected[index+1][1] if index<10 else closure
    passage=text[start:end].rstrip(); last=start+len(passage)-1
    truncated=len(passage)>12000
    return result("ARTICLE_CANDIDATE", article=target,count=1,instrument_type="ley",instrument_number="845",
        instrument_candidate={"page":page_at(head.start()),"offset":head.start()-next(o for o,n in reversed(offsets) if o<=head.start()),"heading":head.group(0).strip()},
        following_instrument_detected=False,structural_cotejo_only=True,article_recovery_complete=False,
        candidates=[{"article":target,"start_page":page_at(start),"end_page":page_at(last),"text":passage[:12000],"truncated":truncated,"technical_truncation":truncated,"article_recovery_complete":False,"documentary_completeness_status":"TECHNICALLY_TRUNCATED" if truncated else "DOCUMENTARY_COMPLETENESS_PENDING_REVIEW","following_article_detected":index<10}])


def identify_instrument(pages, kind, number):
    if str(kind).lower().strip() == "ley" and normalize_instrument_number(number) == "845":
        structure=_c1088_845_structure(pages)
        if structure is not None:
            _,head,_,_=structure
            position=0
            for page in pages:
                if position <= head.start() < position+len(page["text"])+1:
                    return result("INSTRUMENT_CANDIDATE", instrument_type="ley", instrument_number="845", count=1, candidates=[{"page":page["page"],"offset":head.start()-position,"heading":head.group(0).strip()}], structural_cotejo_only=True)
                position+=len(page["text"])+1
    return _c1088_previous_identity(pages,kind,number)
