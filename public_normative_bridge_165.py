"""Independent public retrieval; never reads the private normative registry."""
import asyncio
import hashlib
import logging
from normative_engine_165 import (recover_document, extract_pages,
    named_normative_reference, identify_named_document, locate_named_document_article)
from scj_query_strategy_165 import legal_route

# Explicitly curated public edition. A changed PDF requires a new review.
PUBLIC_EDITIONS = {
    'CODIGO_CIVIL': ('Código Civil',
        'https://transparencia.poderjudicial.gob.do/documentos/PDF/codigos/CodigoCivil.pdf',
        '68666e52c1e45588c1780ce6c013282d20aca81c811b1e3091bc69283c87b1e1'),
}


def extract_public_articles(data, identity, articles):
    title, url, expected = PUBLIC_EDITIONS[identity]
    if hashlib.sha256(data).hexdigest() != expected:
        return []
    pages = extract_pages(data)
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
            'article': article, 'text': c['text'], 'source_url': url,
            'start_page': c['start_page'], 'end_page': c['end_page'],
            'sha256': expected, 'verified': False,
            'reference_kind': 'PUBLIC_DOCUMENT_EXTRACT',
            'public_bytes_matched': True, 'vigency_verified': False,
            'notice': 'PDF institucional recuperado y coincidente con la huella de la edición registrada; extracción automática delimitada, fidelidad visual y vigencia pendientes.'})
    return items


async def recover_public_articles(query):
    route = legal_route(query)
    reference = named_normative_reference(route['reference'] if route else query) or {}
    refs = reference.get('references', [])
    if reference.get('association_review_required') or not refs:
        return []
    identity = refs[0]['instrument_identity']
    if identity not in PUBLIC_EDITIONS or any(r['instrument_identity'] != identity for r in refs):
        return []
    try:
        recovered = await asyncio.wait_for(recover_document(PUBLIC_EDITIONS[identity][1]), 15)
        if recovered.get('status') != 'DOCUMENT_RECOVERED':
            return []
        return await asyncio.wait_for(asyncio.to_thread(extract_public_articles,
            recovered['content'], identity, [r['article'] for r in refs]), 12)
    except Exception as exc:
        logging.getLogger(__name__).warning('public_normative_recovery_failed type=%s', type(exc).__name__)
        return []
