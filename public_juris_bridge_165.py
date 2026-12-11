"""Project only freshly recovered public judicial evidence, never registry records."""
import hashlib
import re
from urllib.parse import urlsplit


def public_judicial_extracts(documents):
    items = []
    for document in documents[:3]:
        p = document.get('foundation_evidence') or {}
        url = p.get('source_url', '')
        try:
            u = urlsplit(url)
            allowed = (u.scheme == 'https' and u.hostname in {
                'transparencia.poderjudicial.gob.do', 'poderjudicial.gob.do',
                'www.poderjudicial.gob.do', 'consultasentenciascj.poderjudicial.gob.do',
                'www.tribunalconstitucional.gob.do', 'tribunalsitestorage.blob.core.windows.net'
            } and not u.username and not u.password and u.port in (None, 443))
        except (ValueError, TypeError):
            continue
        digest = p.get('sha256_pdf', '')
        if not (allowed and document.get('official_document_verified') is True
                and p.get('official_document_verified') is True
                and p.get('expected_court_match') is True and p.get('expected_number_match') is True
                and p.get('text_extraction_ok') is True and re.fullmatch(r'[a-f0-9]{64}', digest)):
            continue
        court = document.get('court')
        number = document.get('decision_number')
        if court not in {'SCJ', 'TC'} or not isinstance(number, str) or not re.fullmatch(r'[A-ZÁÚÉÍÓÑ0-9/ .-]{1,50}', number.upper()):
            continue
        for f in p.get('foundations', []):
            text = f.get('passage')
            page = f.get('page')
            end = f.get('end_page', page)
            if not (f.get('status') == 'VERIFIED_PASSAGE' and f.get('reasoning_origin') == 'POSSIBLE_DECIDING_COURT_REASONING'
                    and f.get('passage_truncated') is False and 'mixed_source_review_required' not in f.get('origin_classification_indicators', [])
                    and isinstance(text, str) and 1 <= len(text) <= 2400
                    and type(page) is int and type(end) is int and 1 <= page <= end <= p.get('page_count', 0)):
                continue
            identifier = 'PUBLIC-JUDICIAL-' + hashlib.sha256(f'{digest}|{page}|{text}'.encode()).hexdigest()[:24]
            if any(i['id'] == identifier for i in items):
                continue
            items.append({'id': identifier, 'title': f'{court} · {number} · {p.get("metadata", {}).get("date", "")}',
                          'text': text, 'source_url': url, 'start_page': page, 'end_page': end,
                          'sha256': digest, 'verified': False, 'reference_kind': 'PUBLIC_JUDICIAL_EXTRACT',
                          'notice': 'Texto localizado en PDF oficial verificado; posible razonamiento propio. Autoría, pertinencia y ratio pendientes de revisión.'})
            if len(items) >= 3:
                return items
    return items
