"""Official SCJ search and page-anchored extraction for ELCOHE-JURIS RD 1.6.4."""
from __future__ import annotations

import asyncio
import json
from contextvars import ContextVar
import re
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl

from decision_number import OfficialDecisionNumber

SCJ_SEARCH_URL = "https://consultasentenciascj.poderjudicial.gob.do/Home/GetExpedientes"
SCJ_ARCHIVE_SEARCH_URL = "https://poderjudicial.gob.do/"
MAX_SCJ_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_SCJ_YEAR_SPAN = 10
MAX_SCJ_ARCHIVE_ARTICLES = 12


class FoundationExtractionRequest(BaseModel):
    url: HttpUrl
    expected_court: str = Field(pattern=r"^(TC|SCJ)$")
    expected_number: OfficialDecisionNumber
    legal_issue: str | None = Field(default=None, min_length=3, max_length=300)
    limit: int = Field(default=12, ge=1, le=30)


def _read_options(soup: BeautifulSoup, select_id: str) -> dict[str, str]:
    select = soup.find("select", id=select_id)
    if select is None:
        raise HTTPException(
            502,
            f"El portal SCJ no publicó el filtro esperado: {select_id}.",
        )
    options = {}
    for option in select.find_all("option"):
        value = (option.get("value") or "").strip()
        label = " ".join(option.get_text(" ", strip=True).split())
        if value and label and label.lower() not in {"seleccione", "seleccione un año"}:
            options[label.casefold()] = value
            options[value.casefold()] = value
    return options


def _option_value(options: dict[str, str], label: str | None, field: str) -> str:
    if label is None:
        return ""
    normalized = label.strip().casefold()
    if not normalized:
        return ""
    value = options.get(normalized)
    if value is None:
        matches = {option_value for option, option_value in options.items()
                   if normalized in option}
        if len(matches) == 1:
            value = matches.pop()
    if value is None:
        raise HTTPException(422, f"El filtro {field} no coincide con una opción del portal SCJ.")
    return value


def _scj_error(
    query: str,
    portal_url: str,
    status: str,
    message: str,
    *,
    search_executed: bool = False,
    error_type: str | None = None,
    http_status: int | None = None,
) -> HTTPException:
    detail = {
        "query": query,
        "official_portal": portal_url,
        "search_executed": search_executed,
        "status": status,
        "message": message,
    }
    if error_type:
        detail["error_type"] = error_type
    if http_status is not None:
        detail["http_status"] = http_status
    return HTTPException(502, detail=detail)


def _official_document_url(value: object, allowed_host) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = urljoin("https://consultasentenciascj.poderjudicial.gob.do/", value.strip())
    parsed = urlparse(candidate)
    if parsed.scheme == "https" and allowed_host(parsed.hostname):
        return candidate
    if parsed.scheme == "https" and parsed.hostname == "visorjs.azurewebsites.net":
        embedded = parse_qs(parsed.query).get("file", [])
        if embedded:
            document = urlparse(embedded[0])
            if document.scheme == "https" and allowed_host(document.hostname):
                return embedded[0]
    return None


def _rank_scj_candidates(
    candidates: list[dict],
    query: str,
    chamber: str | None,
    matter: str | None,
    year_from: int | None,
    year_to: int | None,
) -> list[dict]:
    """Rank metadata matches without treating ranking as documentary verification."""
    import re
    from app import fold

    query_terms = set(re.findall(r"[a-z0-9]{3,}", fold(query)))

    def date_in_range(candidate: dict) -> bool | None:
        value = candidate.get("date")
        if not isinstance(value, str) or not re.match(r"^(\d{4})-", value):
            return None
        year = int(value[:4])
        if year_from is not None and year_to is not None:
            return year_from <= year <= year_to
        return None

    ranked = []
    for candidate in candidates:
        metadata = " ".join(
            str(candidate.get(field, ""))
            for field in ("decision_number", "tribunal", "case_number", "date")
        )
        metadata_terms = set(re.findall(r"[a-z0-9]{3,}", fold(metadata)))
        lexical_overlap = len(query_terms & metadata_terms)
        chamber_match = None
        if chamber:
            tribunal = fold(str(candidate.get("tribunal", "")))
            chamber_match = fold(chamber) in tribunal
        year_match = date_in_range(candidate)

        item = dict(candidate)
        item["relevance_status"] = "NOT_VERIFIED"
        item["legal_relevance_verified"] = False
        item["relevance_review_required"] = True
        item["metadata_relevance"] = {
            "lexical_overlap_terms": lexical_overlap,
            "chamber_match": chamber_match,
            "matter_match": None,
            "year_match": year_match,
            "verified_by_document": False,
        }
        ranked.append(item)

    ranked.sort(
        key=lambda item: (
            item["metadata_relevance"]["chamber_match"] is True,
            item["metadata_relevance"]["year_match"] is True,
            item["metadata_relevance"]["lexical_overlap_terms"],
        ),
        reverse=True,
    )
    return ranked


def _scj_candidates(payload: object, allowed_host) -> tuple[list[dict], int] | None:
    from app import canonical_scj_identifier

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return None
    try:
        count = int(payload["recordsFiltered"])
    except (TypeError, ValueError, OverflowError):
        return None
    if count < 0:
        return None

    results = []
    seen = set()
    for row in payload["data"]:
        if not isinstance(row, dict):
            continue
        number = row.get("noSentencia")
        number = number.strip() if isinstance(number, str) and number.strip() else None
        canonical_number = canonical_scj_identifier(number)
        case_number = row.get("noUnico")
        case_number = case_number.strip() if isinstance(case_number, str) and case_number.strip() else None
        document_url = _official_document_url(row.get("urlBlob"), allowed_host)
        if not number and not document_url:
            continue
        key = (number, case_number, document_url)
        if key in seen:
            continue
        seen.add(key)
        candidate = {
            "status": "CANDIDATE",
            "court": "SCJ",
            "source_status": "NOT_VERIFIED",
            "identity_status": "NOT_VERIFIED",
            "passage_status": "NOT_VERIFIED",
            "official_document_verified": False,
            "ratio_decidendi_verified": False,
        }
        if canonical_number and canonical_number != number:
            candidate["reported_decision_number"] = number
        source_fields = {
            "tribunal": row.get("descTribunal"),
            "decision_number": canonical_number or number,
            "case_number": case_number,
            "date": row.get("fechaFallo"),
            "source_url": document_url,
        }
        candidate.update({
            field: value.strip()
            for field, value in source_fields.items()
            if isinstance(value, str) and value.strip()
        })
        if canonical_number and canonical_number != number:
            candidate["reported_decision_number"] = number
        results.append(candidate)
    return results, count


def _scj_archive_candidates(
    article_html: str,
    article_url: str,
    article_title: str,
    allowed_host,
) -> list[dict]:
    from app import extract_source_date

    soup = BeautifulSoup(article_html, "html.parser")
    content = soup.select_one(
        ".elementor-widget-theme-post-content, .entry-content"
    )
    if content is None:
        content = soup.find("article")
    if content is None:
        return []

    text = " ".join(content.get_text(" ", strip=True).split())
    identifier_pattern = re.compile(
        r"\bSCJ\s*-\s*[A-Z]{2}\s*-\s*(?:\d{2}|\d{4})\s*-\s*\d{3,5}\b",
        re.I,
    )
    identifiers = {
        re.sub(r"\s+", "", match.group(0)).upper()
        for match in identifier_pattern.finditer(text)
    }
    # Include identifiers in the publication title and official PDF filenames.
    identifiers.update(re.sub(r"\s+", "", m.group(0)).upper()
                       for m in identifier_pattern.finditer(article_title))
    pdf_links = []
    for anchor in content.find_all("a", href=True):
        source_url = urljoin(article_url, anchor["href"].strip())
        parsed = urlparse(source_url)
        if (parsed.scheme != "https" or not allowed_host(parsed.hostname)
                or not parsed.path.lower().endswith(".pdf")):
            continue
        parent_text = " ".join(anchor.parent.get_text(" ", strip=True).split())
        pdf_links.append((source_url, parent_text))
        identifiers.update(re.sub(r"\s+", "", m.group(0)).upper()
                           for m in identifier_pattern.finditer(parsed.path))

    results = []
    for decision_number in sorted(identifiers):
        matching = {url for url, context in pdf_links
                    if decision_number in {re.sub(r"\s+", "", m.group(0)).upper()
                                           for m in identifier_pattern.finditer(urlparse(url).path)}}
        if not matching:
            matching = {url for url, context in pdf_links
                        if {re.sub(r"\s+", "", m.group(0)).upper()
                            for m in identifier_pattern.finditer(context)} == {decision_number}
                        and re.search(r"\b(?:sentencia|fallo|decisi[oó]n)\b", context, re.I)}
        if not matching and len(identifiers) == 1:
            matching = {url for url, context in pdf_links
                        if re.search(r"\b(?:sentencia|fallo|decisi[oó]n)\b", context, re.I)}
        if len(matching) != 1:
            continue
        source_url = next(iter(matching))
        tribunal_match = re.search(
            r"\b(Primera|Segunda|Tercera)\s+Sala\s+de\s+la\s+Suprema\s+Corte\s+de\s+Justicia\b",
            text,
            re.I,
        )
        candidate = {
            "status": "CANDIDATE",
            "court": "SCJ",
            "decision_number": decision_number,
            "source_url": source_url,
            "discovery_url": article_url,
            "discovery_title": article_title,
            "search_source": "OFFICIAL_JUDICIARY_SITE",
            "source_status": "NOT_VERIFIED",
            "identity_status": "NOT_VERIFIED",
            "passage_status": "NOT_VERIFIED",
            "official_document_verified": False,
            "ratio_decidendi_verified": False,
        }
        if tribunal_match and len(identifiers) == 1:
            candidate["tribunal"] = " ".join(tribunal_match.group(0).split())
        decision_date = extract_source_date(text, require_issuance_marker=True)
        if decision_date and len(identifiers) == 1:
            candidate["date"] = decision_date
        results.append(candidate)
    return results


def _scj_listing_pdf_candidates(listing, listing_url, allowed_host):
    """Only explicit SCJ identifiers in official PDF paths; never guess URLs."""
    from urllib.parse import unquote

    pattern = re.compile(r"\bSCJ-[A-Z]{2}-(?:\d{2}|\d{4})-\d{3,5}\b", re.I)
    seen = set()
    results = []
    for anchor in listing.find_all("a", href=True):
        url = urljoin(listing_url, anchor["href"].strip())
        parsed = urlparse(url)
        if (parsed.scheme != "https" or not allowed_host(parsed.hostname)
                or parsed.username or parsed.password
                or not parsed.path.lower().endswith(".pdf")):
            continue
        numbers = {m.group(0).upper() for m in pattern.finditer(unquote(parsed.path))}
        if len(numbers) != 1:
            continue
        number = next(iter(numbers))
        if (number, url) in seen:
            continue
        seen.add((number, url))
        results.append({"status": "CANDIDATE", "court": "SCJ",
                        "decision_number": number, "source_url": url,
                        "discovery_url": listing_url,
                        "search_source": "OFFICIAL_JUDICIARY_LISTING",
                        "source_status": "NOT_VERIFIED", "identity_status": "NOT_VERIFIED",
                        "passage_status": "NOT_VERIFIED", "official_document_verified": False,
                        "ratio_decidendi_verified": False})
    return results


def _scj_archive_incomplete(archive):
    return (archive.get("status") not in {"CANDIDATES_FOUND", "NO_RESULTS_CONFIRMED", "NO_RELEVANT_CANDIDATES"}
            or not archive.get("search_executed")
            or bool(archive.get("article_failures")))


async def _search_scj_official_archive(
    query: str,
    allowed_host,
    validate_official_url,
) -> dict:
    from app import official_request

    search_url = SCJ_ARCHIVE_SEARCH_URL
    validate_official_url(search_url)
    article_urls: list[tuple[str, str, str]] = []
    article_failures = 0

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=8),
            follow_redirects=True,
            max_redirects=3,
            headers={
                "User-Agent": "ELCOHE-JURIS-RD/1.6.5",
                "Accept": "text/html,application/xhtml+xml",
            },
            trust_env=False,
        ) as client:
            response = await official_request(
                client, "get", search_url, params={"s": query}
            )
            response.raise_for_status()
            if not allowed_host(response.url.host):
                return {
                    "status": "ACCESS_FAILED",
                    "search_url": str(response.url),
                    "results": [],
                    "search_executed": False,
                    "message": "La búsqueda oficial redirigió fuera del dominio judicial permitido.",
                }
            search_url = str(response.url)
            if "html" not in response.headers.get("content-type", "").lower():
                return {
                    "status": "EXTRACTION_FAILED",
                    "search_url": str(response.url),
                    "results": [],
                    "search_executed": True,
                    "message": "El buscador institucional no devolvió HTML interpretable.",
                }

            listing = BeautifulSoup(response.text, "html.parser")
            for article in listing.find_all("article"):
                heading = article.find(["h1", "h2", "h3", "h4"])
                anchor = (
                    heading.find("a", href=True)
                    if heading else article.find("a", href=True)
                )
                if anchor is None:
                    continue
                article_url = urljoin(str(response.url), anchor["href"].strip())
                parsed = urlparse(article_url)
                if (
                    parsed.scheme != "https"
                    or not allowed_host(parsed.hostname)
                    or parsed.path.lower().endswith(".pdf")
                ):
                    continue
                title = " ".join(anchor.get_text(" ", strip=True).split())
                post_id = next(
                    (
                        match.group(1)
                        for class_name in article.get("class", [])
                        if (match := re.fullmatch(r"post-(\d+)", class_name))
                    ),
                    None,
                )
                fetch_url = (
                    f"{SCJ_ARCHIVE_SEARCH_URL}?p={post_id}"
                    if post_id else article_url
                )
                article_urls.append((article_url, fetch_url, title))
                if len(article_urls) >= MAX_SCJ_ARCHIVE_ARTICLES:
                    break

            results = _scj_listing_pdf_candidates(listing, str(response.url), allowed_host)
            for article_url, fetch_url, title in article_urls:
                try:
                    article_response = await official_request(
                        client, "get", fetch_url
                    )
                    article_response.raise_for_status()
                except httpx.HTTPError:
                    article_failures += 1
                    continue
                if (
                    not allowed_host(article_response.url.host)
                    or "html" not in article_response.headers.get(
                        "content-type", ""
                    ).lower()
                ):
                    article_failures += 1
                    continue
                results.extend(_scj_archive_candidates(
                    article_response.text,
                    article_url,
                    title,
                    allowed_host,
                ))
    except httpx.HTTPError as exc:
        return {
            "status": "ACCESS_FAILED",
            "search_url": search_url,
            "results": [],
            "search_executed": False,
            "error_type": type(exc).__name__,
            "http_status": exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError) else None,
            "message": "No fue posible consultar el buscador institucional del Poder Judicial.",
        }

    if results:
        return {
            "status": "CANDIDATES_FOUND",
            "search_url": search_url,
            "results": results,
            "search_executed": True,
            "article_failures": article_failures,
            "message": (
                "El buscador institucional enlazó candidatos PDF. Verifique el "
                "PDF oficial antes de confirmar identidad o contenido."
            ),
        }
    if article_failures:
        return {
            "status": "ACCESS_FAILED",
            "search_url": search_url,
            "results": [],
            "search_executed": True,
            "article_failures": article_failures,
            "message": "No fue posible leer todas las páginas institucionales candidatas.",
        }
    body = listing.body
    body_classes = set(body.get("class", [])) if body else set()
    empty_results = listing.select_one(
        ".elementor-posts-container .elementor-posts-nothing-found"
    )
    empty_text = (
        " ".join(empty_results.get_text(" ", strip=True).split())
        if empty_results else ""
    )
    if (
        "search-no-results" in body_classes
        and re.search(
            r"\bparece que no podemos encontrar lo que buscas\b",
            empty_text,
            re.I,
        )
    ):
        return {
            "status": "NO_RESULTS_CONFIRMED",
            "search_url": search_url,
            "results": [],
            "search_executed": True,
            "message": "El archivo institucional confirmó cero resultados para esta consulta.",
        }
    return {
        "status": "EXTRACTION_FAILED",
        "search_url": search_url,
        "results": [],
        "search_executed": True,
        "message": (
            "La página del archivo no permitió confirmar resultados ni un estado "
            "explícito de cero coincidencias."
        ),
    }


def _foundation_payload(req, doc: dict, extracted: dict | None) -> dict:
    from foundation_origin_165 import classify_contextual_origin
    from app import (
        allowed_host,
        annotate_foundation_attribution,
        court_matches,
        decision_number_matches,
        detect_court,
        evidence_classification_fields,
        extract_metadata_from_text,
        extract_numbered_foundations,
        extract_dispositive_passage,
        normalize_space,
        score_passage,
    )

    official_pdf = (
        allowed_host(doc["host"])
        and doc["data"].startswith(b"%PDF")
    )
    source_status = "VERIFIED_SOURCE" if official_pdf else "NOT_VERIFIED"
    base = {
        "status": "NOT_VERIFIED",
        **evidence_classification_fields(),
        "source_status": source_status,
        "document_recovered": (
            isinstance(doc.get("data"), bytes)
            and doc["data"].startswith(b"%PDF")
        ),
        "official_source_verified": official_pdf,
        "identity_status": "NOT_VERIFIED",
        "passage_status": "NOT_VERIFIED",
        "official_document_verified": False,
        "legal_holding_status": "CANDIDATE",
        "ratio_decidendi_verified": False,
        "review_required": True,
        "source_url": doc["final_url"],
        "sha256_pdf": doc["sha256"],
        "dispositive_status": "NOT_VERIFIED",
        "dispositive": None,
        "requested_court": req.expected_court,
        "requested_number": req.expected_number,
        "foundations": [],
    }
    if not official_pdf:
        base["message"] = "La URL oficial no devolvió bytes PDF verificables."
        return base
    if extracted is None:
        base["message"] = "No se pudo extraer texto del PDF oficial."
        return base

    base["document_type"] = extracted["document_type"]
    base["page_count"] = extracted["page_count"]
    base["text_extraction_ok"] = extracted["extraction_ok"]
    if not extracted["extraction_ok"]:
        base["message"] = "No se pudo extraer texto suficiente para verificar la identidad del documento."
        return base

    court = detect_court(doc["host"], req.expected_court, extracted["full_text"])
    metadata = extract_metadata_from_text(extracted["full_text"], court)
    deciding_court = (
        metadata.get("chamber")
        if court == "SCJ" else
        "Tribunal Constitucional" if court == "TC" else None
    )
    if court == "SCJ" and not deciding_court:
        deciding_court = "Suprema Corte de Justicia; sala no identificada"
    court_ok = court_matches(court, req.expected_court)
    number_ok = decision_number_matches(
        extracted["full_text"], court, req.expected_number
    )
    base.update({
        "court": court,
        "deciding_court": deciding_court,
        "metadata": metadata,
        "expected_court_match": court_ok,
        "expected_number_match": number_ok,
    })
    if not (court_ok and number_ok):
        base["message"] = "La fuente PDF es oficial, pero no se verificó la identidad judicial solicitada."
        return base

    base.update({
        "status": "VERIFIED_IDENTITY",
        "identity_status": "VERIFIED_IDENTITY",
        "official_document_verified": True,
    })
    units = extract_numbered_foundations(extracted["pages"], court)
    from document_continuity_165 import (
        identify_page_continuities,
        merge_verified_page_continuities,
    )
    continuity_candidates = identify_page_continuities(units)
    units = merge_verified_page_continuities(units)
    units = annotate_foundation_attribution(units, court)

    # Refinamiento conservador de atribuciones explícitas.
    # No certifica autoría ni ratio decidendi.
    if court == "SCJ":
        from foundation_origin_165 import classify_contextual_origin

        explicit_origins = {
            "cassation_arguments_introduction": "PARTY_ARGUMENT_OR_MIXED_REVIEW",
            "respondent_arguments": "PARTY_ARGUMENT_OR_MIXED_REVIEW",
            "explicit_statutory_definition": "STATUTORY_QUOTATION_REVIEW",
        }

        for unit in units:
            classification = classify_contextual_origin(unit)
            indicators = classification.get(
                "origin_classification_indicators", []
            )

            for indicator, attribution in explicit_origins.items():
                if indicator not in indicators:
                    continue

                previous = unit.get("attribution")

                if previous and previous.startswith("LOWER_COURT"):
                    unit["attribution_previous"] = previous
                    unit["attribution"] = attribution
                    unit["attribution_indicators"] = [
                        item for item in unit.get(
                            "attribution_indicators", []
                        )
                        if item != "within_lower_court_quotation_scope"
                    ] + [
                        "explicit_contextual_transition",
                        indicator,
                    ]
                    unit["attribution_verified"] = False
                    unit["review_required"] = True

                break
    dispositive = extract_dispositive_passage(extracted["pages"])
    dispositive_payload = None
    if dispositive:
        dispositive_text = normalize_space(dispositive["text"])
        start_page = dispositive["page"]
        end_page = dispositive["end_page"]
        page_text = next(
            item["text"] for item in extracted["pages"]
            if item["page"] == start_page
        )
        marker = re.search(
            r"(?im)^\s*(?:FALLA|DECIDE|RESUELVE)\s*:", page_text
        )
        previous_page = next(
            (
                normalize_space(item["text"])[-500:]
                for item in extracted["pages"]
                if item["page"] == start_page - 1
            ),
            None,
        )
        following_page = next(
            (
                normalize_space(item["text"])[:500]
                for item in extracted["pages"]
                if item["page"] == end_page + 1
            ),
            None,
        )
        dispositive_payload = {
            "status": "VERIFIED_PASSAGE",
            "section": "PART_DISPOSITIVE_CANDIDATE",
            "page": start_page,
            "end_page": end_page,
            "context_pages": list(range(
                max(1, start_page - 1),
                min(extracted["page_count"], end_page + 1) + 1,
            )),
            "preceding_context": (
                normalize_space(page_text[:marker.start()])[-500:]
                if marker else previous_page
            ),
            "following_context": following_page,
            "text": dispositive_text[:5000],
            "text_truncated": len(dispositive_text) > 5000,
            "review_required": True,
            "legal_effect_verified": False,
        }
    indexed_candidates = [
        (index, unit) for index, unit in enumerate(units)
        if unit.get("section") == "DECIDING_COURT" and unit.get("text")
    ]
    if req.legal_issue:
        indexed_candidates.sort(
            key=lambda item: score_passage(
                item[1]["text"], req.legal_issue, item[1].get("attribution")
            ),
            reverse=True,
        )
    passages = []
    for index, unit in indexed_candidates[:req.limit]:
        passage = normalize_space(unit["text"])
        preceding = (
            normalize_space(units[index - 1]["text"])[-500:]
            if index > 0
            and units[index - 1].get("section") == "DECIDING_COURT"
            else None
        )
        following = (
            normalize_space(units[index + 1]["text"])[:500]
            if index + 1 < len(units)
            and units[index + 1].get("section") == "DECIDING_COURT"
            else None
        )
        page = unit["page"]
        end_page = unit.get("end_page", page)
        context_pages = sorted({
            page,
            end_page,
            *(
                item["page"] for item in extracted["pages"]
                if abs(item["page"] - page) <= 1
            ),
        })
        passages.append({
            "status": "VERIFIED_PASSAGE",
            **evidence_classification_fields(),
            "legal_holding_status": "CANDIDATE",
            "court": court,
            "tribunal": deciding_court,
            "decision_court": deciding_court,
            "decision_number": metadata.get("decision_number"),
            "date": metadata.get("date"),
            "page": page,
            "end_page": end_page,
            "context_pages": context_pages,
            "preceding_context": preceding,
            "following_context": following,
            "foundation_number": unit["foundation_number"],
            "passage": passage[:5000],
            "passage_truncated": len(passage) > 5000,
            "attribution": unit.get("attribution"),
            "attribution_previous": unit.get("attribution_previous"),
            "attribution_indicators": unit.get("attribution_indicators", []),
            **classify_contextual_origin(unit),
            "attribution_verified": False,
            "ratio_decidendi_verified": False,
            "review_required": True,
        })
    base.update({
        "status": "VERIFIED_PASSAGE" if passages else "VERIFIED_IDENTITY",
        "official_document_verified": True,
        "deciding_court": deciding_court,
        "passage_status": "VERIFIED_PASSAGE" if passages else "NOT_VERIFIED",
        "foundations": passages,
        "dispositive_status": (
            "VERIFIED_PASSAGE" if dispositive_payload else "NOT_VERIFIED"
        ),
        "dispositive": dispositive_payload,
        "extraction_diagnostics": {
            "numbered_foundations_detected": len(units),
            "deciding_court_foundations": len(indexed_candidates),
            "deciding_court_section_units": len(indexed_candidates),
            "origin_counts": {
                category: sum(
                    classify_contextual_origin(unit)["reasoning_origin"]
                    == category
                    for _, unit in indexed_candidates
                )
                for category in sorted({
                    classify_contextual_origin(unit)["reasoning_origin"]
                    for _, unit in indexed_candidates
                })
            },
            "judicial_authorship_verified": False,

            "passages_returned": len(passages),
            "dispositive_page": (
                dispositive_payload["page"] if dispositive_payload else None
            ),
            "limit": req.limit,
        },
        "message": (
            "La presencia textual y la página del pasaje fueron extraídas del PDF verificado. "
            "La atribución judicial y la ratio decidendi requieren revisión jurídica humana."
        ),
    })
    base["document_continuity"] = continuity_candidates
    return base


async def extract_decision_passages(req: FoundationExtractionRequest) -> dict:
    """Run the same official-PDF extraction used by the REST endpoint."""
    from app import extract_document_text, fetch_document

    doc = await fetch_document(str(req.url))
    extracted = (
        extract_document_text(doc)
        if doc["data"].startswith(b"%PDF") else None
    )
    return _foundation_payload(req, doc, extracted)


# Request-local budget: optional archive enrichment must not discard primary rows.
_scj_archive_deadline = ContextVar("scj_archive_deadline", default=None)
# One speculative archive request per initial, unfiltered query. A short hedge
# avoids contacting the archive when the primary returns immediately.
_scj_shared_archive = ContextVar("scj_shared_archive", default=None)


async def _shared_archive_request(query, allowed_host, validate_official_url):
    shared = _scj_shared_archive.get()
    if shared is not None and shared[0] == query:
        shared[2].set()
        return await asyncio.shield(shared[1])
    return await _search_scj_official_archive(query, allowed_host, validate_official_url)


async def _hedged_archive(query, wake):
    try:
        await asyncio.wait_for(wake.wait(), timeout=0.1)
    except asyncio.TimeoutError:
        pass
    from app import allowed_host, validate_official_url
    try:
        return await asyncio.wait_for(
            _search_scj_official_archive(query, allowed_host, validate_official_url),
            timeout=20,
        )
    except asyncio.TimeoutError:
        return {"status": "TIMEOUT", "search_url": SCJ_ARCHIVE_SEARCH_URL,
                "search_executed": False, "results": []}
    except (HTTPException, httpx.HTTPError) as exc:
        return {"status": "ACCESS_FAILED", "search_url": SCJ_ARCHIVE_SEARCH_URL,
                "search_executed": False, "results": [], "error_type": type(exc).__name__}



async def _bounded_scj_archive(query, allowed_host, validate_official_url):
    deadline = _scj_archive_deadline.get()
    cap = 20.5 if _scj_shared_archive.get() is not None else 8.0
    budget = cap if deadline is None else min(cap, deadline - asyncio.get_running_loop().time() - 0.25)
    try:
        if budget <= 0:
            raise asyncio.TimeoutError
        return await asyncio.wait_for(
            _shared_archive_request(query, allowed_host, validate_official_url),
            timeout=budget,
        )
    except asyncio.TimeoutError:
        return {"status": "TIMEOUT", "search_url": SCJ_ARCHIVE_SEARCH_URL,
                "search_executed": False, "results": [],
                "message": "Presupuesto temporal del archivo institucional agotado."}
    except (HTTPException, httpx.HTTPError) as exc:
        return {"status": "ACCESS_FAILED", "search_url": SCJ_ARCHIVE_SEARCH_URL,
                "search_executed": False, "results": [], "error_type": type(exc).__name__,
                "message": "No fue posible consultar el archivo institucional."}


async def _scj_primary_with_budget(q, chamber, matter, year_from, year_to, limit, budget):
    token = _scj_archive_deadline.set(asyncio.get_running_loop().time() + budget)
    try:
        return await asyncio.wait_for(
            _search_scj_single_query(q, chamber, matter, year_from, year_to, limit),
            timeout=budget,
        )
    finally:
        _scj_archive_deadline.reset(token)


async def _search_scj_single_query(
    q: str,
    chamber: str | None = None,
    matter: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 10,
) -> dict:
    """Query the SCJ's public DataTables endpoint; every returned row is a candidate."""
    from app import (
        SCJ_PORTAL_URL,
        allowed_host,
        canonical_scj_identifier,
        fold,
        normalize_space,
        official_stream_request,
        validate_official_url,
    )

    normalized_query = normalize_space(q)
    if len(normalized_query) < 2:
        raise HTTPException(422, "q debe contener al menos dos caracteres no blancos.")
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(400, "year_from no puede ser mayor que year_to.")
    if (year_from is None) != (year_to is None):
        raise HTTPException(422, "Para filtrar por rango SCJ se requieren year_from y year_to.")
    if year_from is not None and year_to is not None:
        if year_from < 1908 or year_to > 2100:
            raise HTTPException(422, "Año SCJ fuera del rango permitido.")
        if year_to - year_from > MAX_SCJ_YEAR_SPAN:
            raise HTTPException(422, "El rango SCJ no puede superar 10 años por consulta.")
        years = range(year_from, year_to + 1)
    else:
        years = (None,)

    portal_url = SCJ_PORTAL_URL.rstrip("/") + "/"
    validate_official_url(portal_url)
    validate_official_url(SCJ_SEARCH_URL)
    response_data = {
        "query": normalized_query,
        "official_portal": portal_url,
        "search_executed": False,
        "filters": {
            "chamber": chamber,
            "matter": matter,
            "year_from": year_from,
            "year_to": year_to,
        },
    }
    results: list[dict] = []
    reported_count = 0
    unparsed_results = False
    page_length = max(10, min(limit, 50))

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30, connect=10),
            follow_redirects=False,
            headers={
                "User-Agent": "ELCOHE-JURIS-RD/1.6.5",
                "Accept": "text/html,application/json",
            },
            trust_env=False,
        ) as client:
            response, form_body = await official_stream_request(
                client, "GET", portal_url, max_bytes=MAX_SCJ_RESPONSE_BYTES
            )
            if 300 <= response.status_code < 400:
                raise _scj_error(
                    normalized_query, portal_url, "ACCESS_FAILED",
                    "El portal SCJ redirigió la consulta inicial.",
                    http_status=response.status_code,
                )
            content_type = response.headers.get("content-type", "").lower()
            if "html" not in content_type:
                raise _scj_error(
                    normalized_query, portal_url, "EXTRACTION_FAILED",
                    "El portal SCJ no devolvió su formulario de búsqueda HTML.",
                )
            soup = BeautifulSoup(form_body, "html.parser")

            try:
                tribunal_options = _read_options(soup, "cbSala")
                matter_options = _read_options(soup, "cbMateria")
                year_options = _read_options(soup, "cbAno")
            except HTTPException as exc:
                if exc.status_code != 502:
                    raise
                raise _scj_error(
                    normalized_query, portal_url, "EXTRACTION_FAILED",
                    str(exc.detail),
                ) from exc
            tribunal_id = _option_value(tribunal_options, chamber, "chamber")
            matter_id = _option_value(matter_options, matter, "matter")

            for year in years:
                year_id = _option_value(year_options, str(year), "year") if year is not None else ""
                form = {
                    "draw": "1",
                    "start": "0",
                    "length": str(page_length),
                    "search[value]": "",
                    "search[regex]": "false",
                    "IdTribunal": tribunal_id,
                    "Materia": matter_id,
                    "Ano": year_id,
                    "Mes": "",
                    "IdTipoDocumento": "1",
                    "Contenido": normalized_query,
                }
                response, body = await official_stream_request(
                    client,
                    "POST",
                    SCJ_SEARCH_URL,
                    max_bytes=MAX_SCJ_RESPONSE_BYTES,
                    data=form,
                    headers={
                        "Referer": portal_url,
                        "Origin": "https://consultasentenciascj.poderjudicial.gob.do",
                        "X-Requested-With": "XMLHttpRequest",
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                    },
                )
                if 300 <= response.status_code < 400:
                    raise _scj_error(
                        normalized_query, portal_url, "ACCESS_FAILED",
                        "La búsqueda oficial SCJ redirigió la consulta.",
                        http_status=response.status_code,
                    )
                response_data["search_executed"] = True

                response_type = response.headers.get(
                    "content-type", ""
                ).split(";", 1)[0].strip().lower()

                if response.status_code != 200:
                    return {
                        **response_data,
                        "status": "ACCESS_FAILED",
                        "results": results[:limit],
                        "http_status": response.status_code,
                        "response_content_type": response_type,
                        "message": (
                            "El buscador SCJ devolvió un estado HTTP "
                            "distinto de 200."
                        ),
                    }

                try:
                    payload = json.loads(body)
                except (
                    json.JSONDecodeError,
                    UnicodeDecodeError,
                    TypeError,
                ):
                    return {
                        **response_data,
                        "status": "EXTRACTION_FAILED",
                        "results": results[:limit],
                        "http_status": response.status_code,
                        "response_content_type": response_type,
                        "response_bytes": len(body),
                        "message": (
                            "El buscador SCJ respondió, pero el contenido "
                            "no es JSON interpretable. No se confirma "
                            "ausencia de sentencias."
                        ),
                    }
                parsed = _scj_candidates(payload, allowed_host)
                if parsed is None:
                    return {
                        **response_data,
                        "status": "EXTRACTION_FAILED",
                        "results": [],
                        "message": "La respuesta SCJ no coincide con el esquema publicado de resultados.",
                    }
                candidates, count = parsed
                reported_count += count
                if not candidates and (count > 0 or payload["data"]):
                    unparsed_results = True
                candidates = _rank_scj_candidates(
                    candidates,
                    normalized_query,
                    chamber,
                    matter,
                    year_from,
                    year_to,
                )
                for candidate in candidates:
                    if candidate not in results:
                        results.append(candidate)
                    if len(results) >= limit:
                        break
                if len(results) >= limit:
                    break
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise _scj_error(
            normalized_query,
            portal_url,
            "ACCESS_FAILED",
            "No fue posible consultar el buscador oficial SCJ.",
            search_executed=response_data["search_executed"],
            error_type=type(exc).__name__,
            http_status=exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError) else None,
        ) from exc

    candidates_missing_links = [
        candidate for candidate in results if not candidate.get("source_url")
    ]
    if candidates_missing_links:
        archive = await _bounded_scj_archive(
            normalized_query, allowed_host, validate_official_url
        )
        response_data["search_executed"] = True
        response_data["archive_search"] = {
            "status": archive["status"],
            "search_url": archive["search_url"],
            "search_executed": archive.get("search_executed", False),
        }
        linked_count = 0
        ambiguous_count = 0
        for primary_candidate in candidates_missing_links:
            decision_number = primary_candidate.get("decision_number")
            canonical_number = (
                canonical_scj_identifier(decision_number)
                if isinstance(decision_number, str) else None
            )
            archive_matches = []
            if canonical_number:
                for archive_candidate in archive.get("results", []):
                    if (
                        archive_candidate.get("court") != "SCJ"
                        or canonical_scj_identifier(
                            str(archive_candidate.get("decision_number", ""))
                        ) != canonical_number
                    ):
                        continue
                    source_url = archive_candidate.get("source_url")
                    parsed_url = urlparse(source_url or "")
                    if (
                        parsed_url.scheme != "https"
                        or not allowed_host(parsed_url.hostname)
                        or not parsed_url.path.lower().endswith(".pdf")
                    ):
                        continue
                    if chamber and archive_candidate.get("tribunal"):
                        if fold(chamber) not in fold(
                            str(archive_candidate["tribunal"])
                        ):
                            continue
                    archive_date = archive_candidate.get("date")
                    if year_from is not None and isinstance(archive_date, str):
                        archive_year = re.search(r"\b(19|20)\d{2}\b", archive_date)
                        if archive_year and not (
                            year_from <= int(archive_year.group(0)) <= year_to
                        ):
                            continue
                    archive_matches.append(source_url)

            unique_links = set(archive_matches)
            if len(unique_links) == 1:
                primary_candidate["source_url"] = unique_links.pop()
                primary_candidate["document_link_source"] = (
                    "OFFICIAL_JUDICIARY_ARCHIVE"
                )
                primary_candidate["document_link_status"] = "CANDIDATE"
                primary_candidate["official_document_verified"] = False
                primary_candidate["ratio_decidendi_verified"] = False
                linked_count += 1
            elif len(unique_links) > 1:
                primary_candidate["document_link_status"] = "AMBIGUOUS"
                ambiguous_count += 1
            else:
                primary_candidate["document_link_status"] = (
                    "RECOVERY_INCOMPLETE" if _scj_archive_incomplete(archive) else "NOT_FOUND"
                )

        response_data["archive_link_resolution"] = {
            "status": (
                "LINKED" if linked_count == len(candidates_missing_links)
                else "AMBIGUOUS" if ambiguous_count
                else "PARTIAL" if linked_count
                else "RECOVERY_INCOMPLETE" if _scj_archive_incomplete(archive)
                else "NO_EXACT_MATCH"
            ),
            "archive_status": archive.get("status"),
            "archive_search_complete": not _scj_archive_incomplete(archive),
            "linked_candidate_count": linked_count,
            "unresolved_candidate_count": (
                len(candidates_missing_links) - linked_count
            ),
        }

    if results:
        status = "CANDIDATES_FOUND"
        if any(not candidate.get("source_url") for candidate in results):
            message = (
                "El buscador SCJ localizó registros, pero alguno carece de "
                "enlace oficial recuperable. No se confirma el documento."
            )
        else:
            message = (
                "Coincidencias localizadas; verifique cada documento oficial antes "
                "de atribuir criterios."
            )
    elif unparsed_results or reported_count:
        status = "EXTRACTION_FAILED"
        message = (
            "El portal informó registros, pero no se pudieron extraer candidatos "
            "con el esquema esperado."
        )
    else:
        archive = None
        if not any((chamber, matter, year_from, year_to)):
            # El archivo institucional es una fuente alternativa.
            # Sus candidatos requieren verificar posteriormente
            # sala, materia, fecha y pertinencia jurídica.
            archive = await _bounded_scj_archive(
                normalized_query, allowed_host, validate_official_url
            )
            response_data["search_executed"] = True
            response_data["archive_search"] = {
                "status": archive["status"],
                "search_url": archive["search_url"],
                "search_executed": archive.get("search_executed", False),
            }
            if archive["status"] == "CANDIDATES_FOUND":
                # La búsqueda institucional es exploratoria.
                # No acredita por sí misma pertinencia jurídica.
                candidatos_evaluados = []
                candidatos_baja_pertinencia = []
                stopwords = {
                    "de", "del", "la", "el", "los", "las",
                    "por", "en", "un", "una", "y", "que",
                }
                query_terms = set(re.findall(
                    r"[a-z0-9]+", fold(normalized_query)
                )) - stopwords

                ranked_archive = []
                for item in archive["results"]:
                    title = fold(str(item.get("discovery_title") or item.get("title") or ""))
                    title_terms = set(re.findall(r"[a-z0-9]+", title))
                    relevance = len(query_terms & title_terms) / max(
                        len(query_terms), 1
                    )
                    query_identifier = canonical_scj_identifier(normalized_query)
                    candidate_identifier = canonical_scj_identifier(
                        str(item.get("decision_number") or "")
                    )
                    exact_identifier = bool(
                        query_identifier
                        and query_identifier == candidate_identifier
                    )
                    item = dict(item)
                    item["exact_identifier_match"] = exact_identifier
                    ranked_archive.append((relevance, item))

                ranked_archive.sort(
                    key=lambda pair: (
                        not pair[1]["exact_identifier_match"],
                        -pair[0],
                    )
                )

                for relevance, candidato in ranked_archive[:limit]:
                    candidato = dict(candidato)
                    candidato["title_term_overlap"] = round(relevance, 3)
                    candidato["preliminary_relevance"] = (
                        "LOW_TITLE_MATCH" if relevance < 0.5
                        else "POSSIBLE_TITLE_MATCH"
                    )
                    candidato["relevance_status"] = "NOT_VERIFIED"
                    candidato["legal_relevance_verified"] = False
                    candidato["relevance_review_required"] = True
                    if candidato["exact_identifier_match"]:
                        candidato["preliminary_relevance"] = "EXACT_IDENTIFIER_MATCH"
                    if candidato["exact_identifier_match"] or relevance >= 0.5:
                        candidatos_evaluados.append(candidato)
                    else:
                        candidatos_baja_pertinencia.append(candidato)
                return {
                    **response_data,
                    "official_results_reported": reported_count,
                    "status": (
                        "CANDIDATES_FOUND" if candidatos_evaluados
                        else "NO_RELEVANT_CANDIDATES"
                    ),
                    "results": candidatos_evaluados,
                    "low_relevance_candidates": candidatos_baja_pertinencia,
                    "archive_filters_verified": False,
                    "relevance_status": "NOT_VERIFIED",
                    "legal_relevance_verified": False,
                    "relevance_review_required": True,
                    "message": (
                        archive["message"] if candidatos_evaluados else
                        "Se localizaron candidatos de baja coincidencia "
                        "tematica. No se confirma jurisprudencia pertinente."
                    ),
                    "note": (
                        "El buscador principal no devolvió registros. Los enlaces "
                        "del sitio institucional son candidatos; verifique el PDF "
                        "oficial antes de confirmar identidad o contenido."
                    ),
                }
            archive_status = archive.get("status")
            response_data["primary_search"] = {
                "status": "NO_RESULTS_CONFIRMED",
                "search_executed": True,
                "official_results_reported": reported_count,
            }

            if archive_status == "NO_RESULTS_CONFIRMED":
                status = "NO_RESULTS_CONFIRMED"
                message = (
                    "La búsqueda principal y la alternativa informaron "
                    "cero registros para sus respectivas consultas. "
                    "Esto no demuestra ausencia de jurisprudencia."
                )
            else:
                status = (
                    archive_status
                    if archive_status in {"ACCESS_FAILED", "EXTRACTION_FAILED", "TIMEOUT"}
                    else "EXTRACTION_FAILED"
                )
                message = (
                    "La búsqueda principal informó cero registros. "
                    "La búsqueda alternativa no pudo completarse "
                    "o interpretar sus resultados. "
                    "No se confirma ausencia de jurisprudencia."
                )

        else:
            status = "NO_RESULTS_CONFIRMED"
            message = (
                "El portal SCJ informó cero registros para esta consulta y filtros; "
                "el buscador institucional alternativo no se ejecutó porque no "
                "admite esos filtros."
            )

    return {
        **response_data,
        "official_results_reported": reported_count,
        "status": status,
        "results": results[:limit],
        "message": message,
        "note": (
            "Los registros son candidatos devueltos por la búsqueda oficial. "
            "La ausencia de registros en esta respuesta no prueba que no existan "
            "sentencias; verifique cada PDF, tribunal, número y pasaje antes de "
            "atribuir criterios."
        ),
    }


async def _scj_archive_for_query(q):
    from app import allowed_host, validate_official_url, canonical_scj_identifier
    archive = await _shared_archive_request(q, allowed_host, validate_official_url)
    identifier = canonical_scj_identifier(q)
    if identifier:
        raw = archive.get("results", [])
        matched = [item for item in raw
                   if canonical_scj_identifier(item.get("decision_number") or "") == identifier]
        archive = {**archive, "results": matched,
                   "raw_candidate_count": len(raw),
                   "identity_discarded_count": len(raw) - len(matched)}
        if not matched and archive.get("status") == "CANDIDATES_FOUND":
            archive["status"] = "NO_RELEVANT_CANDIDATES"
    return archive


async def search_scj_candidates(
    q: str, chamber: str | None = None, matter: str | None = None,
    year_from: int | None = None, year_to: int | None = None, limit: int = 10,
) -> dict:
    if any((chamber, matter, year_from, year_to)) or len(q.strip()) < 2:
        return await _search_scj_progressive(q, chamber, matter, year_from, year_to, limit)
    query = " ".join(q.split())
    wake = asyncio.Event()
    task = asyncio.create_task(_hedged_archive(query, wake))
    token = _scj_shared_archive.set((query, task, wake))
    try:
        return await _search_scj_progressive(query, chamber, matter, year_from, year_to, limit)
    finally:
        _scj_shared_archive.reset(token)
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _search_scj_progressive(
    q: str,
    chamber: str | None = None,
    matter: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 10,
) -> dict:
    """Búsqueda progresiva con presupuesto limitado."""
    import asyncio
    from scj_query_strategy_165 import build_scj_query_plan

    deadline = asyncio.get_running_loop().time() + 35
    primary_error = None
    try:
        original = await _scj_primary_with_budget(
            q, chamber, matter, year_from, year_to, limit,
            25,
        )
    except asyncio.TimeoutError:
        original = {"query": q, "status": "TIMEOUT", "search_executed": False,
                    "results": [], "review_required": True}
    except HTTPException as exc:
        if exc.status_code < 500:
            raise
        primary_error = exc
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        original = {"query": q, "status": "ACCESS_FAILED", "search_executed": False,
                    "http_status": exc.status_code, **detail,
                    "results": [], "review_required": True}

    # Reserve the remaining budget for the existing institutional archive.
    # Its search does not implement the primary portal's filters.
    if (original.get("status") in {"TIMEOUT", "ACCESS_FAILED", "EXTRACTION_FAILED"}
            and not original.get("results") and not original.get("archive_search")
            and not any((chamber, matter, year_from, year_to))):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining > 0:
            try:
                archive = await asyncio.wait_for(
                    _scj_archive_for_query(q),
                    timeout=remaining)
                candidates = archive.get("results", [])
                if candidates:
                    return {**original, **archive, "query": q,
                            "status": "CANDIDATES_FOUND", "results": candidates[:limit],
                            "primary_search": original, "legal_relevance_verified": False,
                            "ratio_decidendi_verified": False, "review_required": True}
                original = {**original, "archive_search": {
                    "status": archive.get("status"),
                    "search_executed": archive.get("search_executed", False),
                    "search_url": archive.get("search_url"),
                    "raw_candidate_count": archive.get("raw_candidate_count"),
                    "identity_discarded_count": archive.get("identity_discarded_count"),
                }}
            except asyncio.TimeoutError:
                original = {**original, "archive_search": {"status": "TIMEOUT", "search_executed": False}}
            except (HTTPException, httpx.HTTPError) as exc:
                original = {**original, "archive_search": {"status": "ACCESS_FAILED", "search_executed": False, "error_type": type(exc).__name__}}

    if primary_error is not None:
        raise HTTPException(primary_error.status_code, detail=original,
                            headers=primary_error.headers) from primary_error

    if original.get("results") or original.get("status") not in {"NO_RESULTS_CONFIRMED", "NO_RELEVANT_CANDIDATES"}:
        return original

    plan = build_scj_query_plan(q)

    if (
        plan["strategy"] == "EXACT_IDENTIFIER"
        or original.get("results")
        or original.get("status") not in {
            "NO_RESULTS_CONFIRMED",
            "NO_RELEVANT_CANDIDATES",
        }
        or year_from is not None
        or len(plan["queries"]) == 1
    ):
        return original

    attempts = [{
        "query": q,
        "status": original.get("status"),
        "candidate_count": len(original.get("results", [])),
        "official_results_reported":
            original.get("official_results_reported"),
    }]

    low_candidates = list(
        original.get("low_relevance_candidates", [])
    )

    # Máximo dos consultas adicionales.
    # Presupuesto temporal compartido: 35 segundos.
    for variant in plan["queries"][1:3]:
        remaining = deadline - asyncio.get_running_loop().time()

        if remaining <= 0:
            attempts.append({"query": variant, "status": "TIMEOUT"})
            break

        try:
            result = await _scj_primary_with_budget(
                variant, chamber, matter, year_from, year_to, limit, remaining,
            )
        except asyncio.TimeoutError:
            attempts.append({
                "query": variant,
                "status": "TIMEOUT",
            })
            break
        except HTTPException as exc:
            attempts.append({
                "query": variant,
                "status": "SEARCH_FAILED",
                "http_status": exc.status_code,
            })
            break

        attempts.append({
            "query": variant,
            "status": result.get("status"),
            "candidate_count": len(result.get("results", [])),
            "official_results_reported":
                result.get("official_results_reported"),
        })

        low_candidates.extend(
            result.get("low_relevance_candidates", [])
        )

        if result.get("results"):
            candidates = []
            seen = set()

            for raw in result["results"]:
                item = dict(raw)
                url = item.get("source_url")

                key = (
                    ("URL", url) if url else
                    (
                        "IDENTITY",
                        item.get("decision_number"),
                        item.get("date"),
                        item.get("tribunal"),
                        item.get("case_number"),
                    )
                )

                if key in seen:
                    continue

                seen.add(key)
                item["matched_query"] = variant
                item["legal_relevance_verified"] = False
                item["relevance_review_required"] = True
                candidates.append(item)

            return {
                **result,
                "query": q,
                "effective_query": variant,
                "results": candidates[:limit],
                "search_strategy": "PROGRESSIVE_LEGAL_EXPANSION",
                "search_attempts": attempts,
                "legal_relevance_verified": False,
                "ratio_decidendi_verified": False,
                "review_required": True,
            }

        if result.get("status") in {
            "ACCESS_FAILED", "EXTRACTION_FAILED"
        }:
            break

    unique_low = {}

    for item in low_candidates:
        key = (
            item.get("source_url"),
            item.get("decision_number"),
            item.get("date"),
            item.get("tribunal"),
        )
        unique_low.setdefault(key, item)

    incomplete = any(
        item.get("status") in {
            "TIMEOUT", "SEARCH_FAILED",
            "ACCESS_FAILED", "EXTRACTION_FAILED",
        }
        for item in attempts
    )

    return {
        **original,
        "status": (
            "PARTIAL_SEARCH" if incomplete
            else original.get("status")
        ),
        "search_strategy": "PROGRESSIVE_LEGAL_EXPANSION",
        "search_attempts": attempts,
        "low_relevance_candidates":
            list(unique_low.values())[:limit],
        "legal_relevance_verified": False,
        "ratio_decidendi_verified": False,
        "review_required": True,
    }



def install(app: FastAPI) -> None:
    @app.get("/v1/scj/search", operation_id="searchScjDecisions")
    async def search_scj(
        q: str = Query(min_length=2, max_length=240),
        chamber: str | None = Query(default=None, max_length=80),
        matter: str | None = Query(default=None, max_length=80),
        year_from: int | None = Query(default=None, ge=1908, le=2100),
        year_to: int | None = Query(default=None, ge=1908, le=2100),
        limit: int = Query(default=10, ge=1, le=20),
    ):
        return await search_scj_candidates(
            q, chamber, matter, year_from, year_to, limit
        )

    @app.post("/v1/extract-foundations", operation_id="extractVerifiedFoundations")
    async def extract_verified_foundations(req: FoundationExtractionRequest):
        return await extract_decision_passages(req)
