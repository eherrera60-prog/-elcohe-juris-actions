"""Validación estructural de procedencia histórica, no certificación jurídica."""
import re
from fastapi import HTTPException


def validate_historical_provenance(manifest, package, source_url):
    def reject():
        raise HTTPException(422, "Procedencia histórica incompatible.")
    if not isinstance(manifest, dict):
        reject()
    for key in ("original_sha256", "segment_sha256", "derived_sha256"):
        if not isinstance(manifest.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", manifest[key]):
            reject()
    if (manifest.get("derived_sha256") != package["sha256"]
        or manifest.get("instrument_number") != package["instrument_number"]
        or package["instrument_type"] != "ley"
        or manifest.get("source_url") != source_url
        or not source_url.startswith("https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/")
        or manifest.get("review_required") is not True
        or any(manifest.get(k) is not False for k in ("official_source_verified", "instrument_identity_verified", "vigency_verified", "document_stored"))):
        reject()
    a,b = manifest.get("original_start_page"),manifest.get("original_end_page")
    count = package["page_count"]
    rows = manifest.get("pages")
    if (type(a) is not int or type(b) is not int or a < 1 or b-a+1 != count
        or manifest.get("page_count") != count or not isinstance(rows,list) or len(rows) != count):
        reject()
    if any(not isinstance(row,dict) or row.get("page") != i or row.get("original_page") != a+i-1 for i,row in enumerate(rows,1)):
        reject()
    if not isinstance(manifest.get("gazette_candidate"),str) or not re.fullmatch(r"[0-9]+",manifest["gazette_candidate"]):
        reject()
    return {"institution":"Senado de la República Dominicana", "source_url":source_url,
            "gazette_candidate":manifest["gazette_candidate"], "original_sha256":manifest["original_sha256"],
            "segment_sha256":manifest["segment_sha256"], "derived_sha256":manifest["derived_sha256"],
            "original_start_page":a,"original_end_page":b,"page_count":count,
            "page_mapping":[{"page":i,"original_page":a+i-1} for i in range(1,count+1)],
            "extraction_methods":[p["extraction_method"] for p in package["pages"]],
            "review_required":True,"official_source_verified":False,"instrument_identity_verified":False,"vigency_verified":False}


def historical_page_reference(hit):
    """Map derivative pages to the original, without certifying either."""
    p = hit.get('historical_provenance')
    if hit.get('source_type') != 'HISTORICAL_SEGMENT_UNVERIFIED':
        return {}
    invalid = {'historical_provenance_status': 'INCONSISTENT_OR_MISSING'}
    if not isinstance(p, dict):
        return invalid
    if any(not isinstance(p.get(k), str) or not re.fullmatch(r'[0-9a-f]{64}', p[k])
           for k in ('original_sha256', 'segment_sha256', 'derived_sha256')):
        return invalid
    url = p.get('source_url')
    if (p['derived_sha256'] != hit.get('document_sha256')
        or not isinstance(url, str) or url != hit.get('source_url')
        or not url.startswith('https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/')
        or p.get('review_required') is not True
        or any(p.get(k) is not False for k in ('official_source_verified', 'instrument_identity_verified', 'vigency_verified'))):
        return invalid
    a, b, n, page = (p.get('original_start_page'), p.get('original_end_page'), p.get('page_count'), hit.get('page'))
    if any(type(x) is not int for x in (a,b,n,page)) or not (1 <= a <= b and n == b-a+1 and 1 <= page <= n):
        return invalid
    mapping = p.get('page_mapping')
    if not isinstance(mapping, list) or len(mapping) != n or any(row != {'page': i, 'original_page': a+i-1} for i,row in enumerate(mapping,1)):
        return invalid
    gazette = p.get('gazette_candidate')
    if not isinstance(gazette, str) or not re.fullmatch(r'[0-9]+', gazette):
        return invalid
    return {'historical_provenance_status': 'STRUCTURALLY_CONSISTENT_PENDING_REVIEW',
            'historical_reference': {'source_url': url, 'gazette_candidate': gazette,
                'original_page': a+page-1, 'original_sha256': p['original_sha256'],
                'segment_sha256': p['segment_sha256'], 'derived_sha256': p['derived_sha256'],
                'review_required': True}}


def locate_historical_article(pdf, pages, kind, number, article, sha, url, provenance):
    """Read-only fallback for an already registered historical derivative.

    The stored mapping is not a certification of the original scan or OCR.
    """
    import hashlib
    from normative_engine_165 import extract_pages, locate_article, result
    failure = result('HISTORICAL_PROVENANCE_REVIEW_REQUIRED')
    if kind != 'ley' or not isinstance(pdf, bytes) or hashlib.sha256(pdf).hexdigest() != sha:
        return failure
    try:
        count = len(extract_pages(pdf))
    except Exception:
        return failure
    if [p['page'] for p in pages] != list(range(1, count + 1)):
        return failure
    refs = [historical_page_reference(dict(p, historical_provenance=provenance,
             source_type='HISTORICAL_SEGMENT_UNVERIFIED', document_sha256=sha,
             source_url=url)) for p in pages]
    if not refs or any(r.get('historical_provenance_status') != 'STRUCTURALLY_CONSISTENT_PENDING_REVIEW' for r in refs):
        return failure
    # The caller selects the exact registered instrument/version by number.
    # Do not infer missing digits or certify the boundaries of OCR passages.
    from normative_engine_165 import (
        separate_legislative_closure,
        historical_834_safe_numbers,
    )

    body = separate_legislative_closure(pages)["body_pages"]

    evidence = locate_article(
        body, article,
        instrument_number=number,
        historical=True
    )

    if (
        str(number) == "834"
        and evidence.get("candidates")
        and str(article).strip() not in
            historical_834_safe_numbers(body)
    ):
        evidence = {
            **evidence,
            "status": "HISTORICAL_BOUNDARY_REVIEW_REQUIRED",
            "documentary_candidates": evidence["candidates"],
            "candidates": [],
            "article_recovery_complete": False,
            "boundary_review_required": True,
            "article_verified": False,
            "vigency_verified": False,
            "review_required": True,
        }

    evidence['identity_basis'] = 'REGISTERED_HISTORICAL_DERIVATIVE_PENDING_REVIEW'
    for candidate in evidence.get('candidates', []):
        candidate.update(identity_basis=evidence['identity_basis'],
                         historical_reference_start=refs[candidate['start_page']-1]['historical_reference'],
                         historical_reference_end=refs[candidate['end_page']-1]['historical_reference'],
                         boundary_review_required=True, review_required=True)
    if evidence.get('candidates'):
        evidence['status'] = 'HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW'
    return evidence
