"""Procedencia de facsímiles históricos; no certifica texto ni vigencia."""
import hashlib
import re
import unicodedata
from pathlib import Path


def sha256(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def historical_headings(pages, number):
    """Fórmula legislativa explícita; no corrige dígitos OCR."""
    pattern = re.compile(r'(?im)^[ \t]*el\s+congreso\s+nacional\s+en\s+nombre\s+de\s+la\s+rep[uú]blica[\s:,.–—-]*(?:ha\s+dado\s+la\s+siguiente\s+ley[\s:,.–—-]*)?n[uú]mero[ \t]+(\d+(?:-\d+)?)(?=[\s:,.–—-]|$)')
    return [{'page': p['page'], 'offset': m.start(), 'heading': m.group(0).strip(), 'end_offset': m.end(), 'historical_formula': True}
            for p in pages for m in pattern.finditer(p['text']) if m.group(1) == number]


def provenance(parent, segment, derived, evidence, start, end, hashes, number):
    from pypdf import PdfReader
    for path, expected in zip((parent, segment, derived), hashes, strict=True):
        if sha256(path) != expected:
            raise ValueError('HASH_MISMATCH: ' + str(path))
    if evidence['original_sha256'] != hashes[0] or evidence['segment_sha256'] != hashes[1]:
        raise ValueError('EVIDENCE_HASH_MISMATCH')
    if (evidence['original_start_page'], evidence['original_end_page']) != (2269, 2347):
        raise ValueError('EVIDENCE_RANGE_MISMATCH')
    if len(PdfReader(parent).pages) != 5226 or len(PdfReader(segment).pages) != 79:
        raise ValueError('PARENT_PAGE_COUNT_MISMATCH')
    if len(PdfReader(derived).pages) != end-start+1:
        raise ValueError('DERIVED_PAGE_COUNT_MISMATCH')
    rows = [p for p in evidence['pages'] if start <= p['original_page'] <= end]
    if [p['original_page'] for p in rows] != list(range(start,end+1)):
        raise ValueError('INCOMPLETE_OCR_MAPPING')
    return {'status':'REVIEW_REQUIRED', 'instrument_number':str(number),
            'source_url':'https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/aa7e82cd-08dc-4665-b173-69876f962f8a/content',
            'gazette_candidate':'9478', 'original_sha256':hashes[0], 'segment_sha256':hashes[1],
            'derived_sha256':hashes[2], 'original_start_page':start, 'original_end_page':end,
            'page_count':end-start+1, 'pages':[{'page':i,'original_page':p['original_page'],
            'direct_text':p.get('direct_text',''),'ocr_text':p.get('ocr_text',''),
            'ocr_status':p.get('ocr_status')} for i,p in enumerate(rows,1)],
            'official_source_verified':False,'instrument_identity_verified':False,
            'vigency_verified':False,'review_required':True,'document_stored':False}
