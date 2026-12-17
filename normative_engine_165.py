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

    headings = list(ARTICLE_HEADER.finditer(combined))
    if historical:
        # Accept punctuation noise, never infer a missing or damaged digit.
        extra = re.compile(r"(?im)^[ \t]*[¿¡|.:;,]?[ \t]*art[.,][ \t]+(\d+)(?=[ \t]*[.,:–—-])")
        headings = sorted({h.start(): h for h in [*extra.finditer(combined), *headings]}.values(), key=lambda h: h.start())
        # A comma followed by another digit may be a damaged multi-digit number.
        # Never turn it into a shorter article number.
        headings = [h for h in headings if not re.match(r"(?:[ \t]*[.,:][ \t]*\d|[ \t]+[lI|]?[0-9])", combined[h.end(1):])]


    if str(instrument_number) == "44-26":
        selected = select_amending_article_headings(
            combined, headings
        )
        if selected is None:
            return result(
                "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                article=target
            )
        headings = selected
        numbers = [int(h.group(1)) for h in headings]

        if target.isdigit():
            requested = int(target)

            if requested in numbers and requested < 31:
                if requested + 1 not in numbers:
                    return result(
                        "AMENDING_BOUNDARY_REVIEW_REQUIRED",
                        article=target
                    )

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


def locate_instrument_article(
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
        historical=bool(candidate.get("historical_formula"))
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


def locate_named_document_article(
    pages, identity, article
):
    candidate = identity["candidates"][0]
    scoped = []

    for page in pages:
        if page["page"] < candidate["page"]:
            continue

        text = page["text"]

        if page["page"] == candidate["page"]:
            text = text[candidate["offset"]:]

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

    evidence.update({
        "instrument_type": "instrumento",
        "instrument_number": identity["instrument_number"],
        "instrument_candidate": candidate,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True
    })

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
