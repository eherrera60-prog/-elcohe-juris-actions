import asyncio
from unittest.mock import AsyncMock, patch
from juris_164 import _scj_archive_candidates, _scj_archive_for_query


def test_multiple_individually_linked_decisions():
    html = '''<article><p>Sentencia SCJ-PS-25-1389 <a href="/a.pdf">PDF</a></p>
    <p>Sentencia SCJ-PS-25-1390 <a href="/b.pdf">PDF</a></p></article>'''
    rows = _scj_archive_candidates(html, 'https://poderjudicial.gob.do/post', '', lambda h: h == 'poderjudicial.gob.do')
    assert [(r['decision_number'], r['source_url'].rsplit('/', 1)[-1]) for r in rows] == [('SCJ-PS-25-1389', 'a.pdf'), ('SCJ-PS-25-1390', 'b.pdf')]
    assert all(not r['official_document_verified'] for r in rows)


def test_ambiguous_link_not_assigned():
    html = '<article>Sentencias SCJ-PS-25-1389 y SCJ-PS-25-1390 <a href="/a.pdf">sentencia</a></article>'
    assert not _scj_archive_candidates(html, 'https://poderjudicial.gob.do/post', '', lambda h: h == 'poderjudicial.gob.do')


def test_filtered_archive_reports_actual_status():
    with patch('juris_164._search_scj_official_archive', new=AsyncMock(return_value={'status':'CANDIDATES_FOUND','results':[{'decision_number':'SCJ-PS-25-1390'}]})):
        r = asyncio.run(_scj_archive_for_query('SCJ-PS-25-1389'))
    assert r['status'] == 'NO_RELEVANT_CANDIDATES'
    assert r['raw_candidate_count'] == r['identity_discarded_count'] == 1
    assert not r['results']
