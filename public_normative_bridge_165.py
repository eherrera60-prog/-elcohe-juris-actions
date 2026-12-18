"""Independent public retrieval; never reads the private normative registry."""
import asyncio
import hashlib
import logging
from normative_engine_165 import (allowed_source, recover_document, extract_pages,
    named_normative_reference, identify_named_document, locate_named_document_article)
from scj_query_strategy_165 import legal_route, legal_routes

# Curated institutional URLs. Pinned editions reject changed bytes.
PUBLIC_EDITIONS = {
    'CODIGO_CIVIL': ('Código Civil',
        'https://transparencia.poderjudicial.gob.do/documentos/PDF/codigos/CodigoCivil.pdf',
        '68666e52c1e45588c1780ce6c013282d20aca81c811b1e3091bc69283c87b1e1'),
    # Institutional URLs previously identified; editions are not pinned yet.
    'CODIGO_PROCEDIMIENTO_CIVIL': ('Código de Procedimiento Civil',
        'https://poderjudicial.gob.do/wp-content/uploads/2021/06/Codigo_Procedimiento_Civil.pdf', None),
    'CODIGO_TRABAJO': ('Código de Trabajo',
        'https://poderjudicial.gob.do/wp-content/uploads/2021/06/Codigo_Trabajo.pdf', None),
}


def extract_public_articles(data, identity, articles, *, pages=None):
    title, url, expected = PUBLIC_EDITIONS[identity]
    observed = hashlib.sha256(data).hexdigest()
    if not allowed_source(url) or (expected is not None and observed != expected):
        return []
    pages = extract_pages(data) if pages is None else pages
    identified = identify_named_document(pages, identity)
    if len(identified.get('candidates', [])) != 1:
        return []
    items = []
    for article in articles[:3]:
        located = locate_named_document_article(pages, identified, article)
        candidates = located.get('candidates', [])
        if located.get('status') != 'ARTICLE_CANDIDATE' or len(candidates) != 1:
            continue
        c = candidates[0]
        if c.get('truncated') or not c.get('following_article_detected') or not 1 <= len(c['text']) <= 4000:
            continue
        items.append({'id': f'PUBLIC-PDF-{identity}-{article}', 'title': title,
            'instrument_type': 'instrumento', 'instrument_number': identity,
            'article': article, 'text': c['text'], 'source_url': url,
            'start_page': c['start_page'], 'end_page': c['end_page'],
            'sha256': observed, 'verified': False,
            'reference_kind': 'PUBLIC_DOCUMENT_EXTRACT',
            'public_bytes_matched': expected is not None, 'vigency_verified': False,
            'notice': ('PDF institucional recuperado; huella de edición coincidente. ' if expected else 'PDF institucional recuperado; huella observada, sin edición cotejada. ') + 'Extracción automática delimitada; fidelidad visual y vigencia pendientes.'})
    return items


async def recover_public_articles(query, diagnostics=None):
    diagnostics = diagnostics if diagnostics is not None else []

    from normative_registry_165 import (
        explicit_historical_penal_selection
    )

    if explicit_historical_penal_selection(query):
        diagnostics.append({
            "status": "EXPLICIT_HISTORICAL_EDITION_SELECTED",
            "public_recovery_deferred": True,
            "reason": "REGISTERED_HISTORICAL_EDITION_REQUESTED",
            "vigency_verified": False,
            "review_required": True,
        })
        return []

    route = legal_route(query)
    routes = legal_routes(query)
    if len(routes) > 1 and all(r['article'] for r in routes):
        groups = await asyncio.gather(*(recover_public_articles(r['reference'], diagnostics) for r in routes))
        return [item for group in groups for item in group][:8]
    reference = named_normative_reference(route['reference'] if route else query) or {}
    refs = reference.get('references', [])
    if reference.get('association_review_required') or not refs:
        from public_legislative_sources_165 import recover_numbered_law
        try:
            return await asyncio.wait_for(recover_numbered_law((route["reference"] + " " + query) if route and not route["article"] else query, diagnostics), 25)
        except asyncio.TimeoutError:
            diagnostics.append({"status": "PUBLIC_RECOVERY_TIMEOUT"})
            return []
    identity = refs[0]['instrument_identity']
    if identity not in PUBLIC_EDITIONS or any(r['instrument_identity'] != identity for r in refs):
        return []
    try:
        from public_normative_archive_165 import recover_archived_articles
        def extract(data, *, pages=None):
            return extract_public_articles(data, identity, [r['article'] for r in refs], pages=pages)
        items = await recover_archived_articles(PUBLIC_EDITIONS[identity][1], extract, diagnostics)
        if items:
            return items
        recovered = await asyncio.wait_for(recover_document(PUBLIC_EDITIONS[identity][1]), 15)
        if recovered.get('status') != 'DOCUMENT_RECOVERED':
            diagnostics.append({'status': recovered.get('status', 'RECOVERY_FAILED')})
            return []
        items = await asyncio.wait_for(asyncio.to_thread(extract_public_articles,
            recovered['content'], identity, [r['article'] for r in refs]), 12)
        diagnostics.append({'status': 'ARTICLE_CANDIDATES' if items else 'NO_DELIMITED_ARTICLES', 'count': len(items)})
        return items
    except Exception as exc:
        diagnostics.append({"status": "EXTRACTION_OR_RECOVERY_ERROR", "error_type": type(exc).__name__})
        logging.getLogger(__name__).warning('public_normative_recovery_failed type=%s', type(exc).__name__)
        return []
