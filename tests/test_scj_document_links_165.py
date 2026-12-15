from bs4 import BeautifulSoup
from juris_164 import _scj_listing_pdf_candidates, _scj_archive_incomplete


def test_direct_listing_pdf_candidates_are_unverified_and_deduplicated():
    html = '<a href="/SCJ-PS-25-1389.pdf">PDF</a>' * 2
    rows = _scj_listing_pdf_candidates(BeautifulSoup(html, 'html.parser'), 'https://poderjudicial.gob.do/', lambda h: h == 'poderjudicial.gob.do')
    assert len(rows) == 1
    assert rows[0]['decision_number'] == 'SCJ-PS-25-1389'
    assert not rows[0]['official_document_verified']
    assert not rows[0]['ratio_decidendi_verified']


def test_listing_rejects_untrusted_and_ambiguous_links():
    html = '<a href="https://example.org/SCJ-PS-25-1389.pdf">PDF</a><a href="/SCJ-PS-25-1389-SCJ-PS-25-1390.pdf">PDF</a><a href="/other.pdf">SCJ-PS-25-1389</a>'
    assert not _scj_listing_pdf_candidates(BeautifulSoup(html, 'html.parser'), 'https://poderjudicial.gob.do/', lambda h: h == 'poderjudicial.gob.do')


def test_incomplete_archive_not_equivalent_to_no_match():
    for status in ('TIMEOUT', 'ACCESS_FAILED', 'EXTRACTION_FAILED'):
        assert _scj_archive_incomplete({'status': status, 'search_executed': True})
    assert _scj_archive_incomplete({'status': 'CANDIDATES_FOUND', 'search_executed': True, 'article_failures': 1})
    assert not _scj_archive_incomplete({'status': 'NO_RESULTS_CONFIRMED', 'search_executed': True})
