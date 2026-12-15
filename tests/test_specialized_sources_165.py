import asyncio
import public_legislative_sources_165 as s
from legal_generation_165 import audit_reference_coverage


def test_jce_download_and_untrusted_hosts():
    assert s.document_link(s.JCE_REGULATION)
    assert not s.document_link(s.JCE_REGULATION.replace('jce.gob.do', 'evil.example'))
    assert not s.document_link(s.JCE_REGULATION.replace('31821', 'abc'))
    assert not s.candidate_links(f'<a href="{s.JCE_REGULATION}">Reglamento de Ley 4-23</a>', s.CATALOGS[-1], '4-23')


def test_civil_registry_topic_routes_without_number(monkeypatch):
    async def single(query, number, articles, diagnostics):
        return [{'law': number}]
    monkeypatch.setattr(s, 'recover_single_law', single)
    assert {x['law'] for x in asyncio.run(s.recover_numbered_law('Anulación errónea de acta de nacimiento'))} == {'4-23', '39-25'}


def test_gazette_index_excluded():
    pages = [{'page': 1, 'text': 'Ley 4-23 índice'}, {'page': 3, 'text': 'NÚMERO: 4-23\nArtículo 1.- Objeto.\nArtículo 2.- Final.'}]
    assert s.gazette_scope(pages, s.KNOWN_LAWS['4-23'], '4-23') == pages[1:]
    assert not s.gazette_scope(pages, s.KNOWN_LAWS['4-23'], '39-25')


def test_reference_screen_rejects_unmatched_citations():
    evidence = [{'id':'a','title':'Ley 4-23'}]
    result = audit_reference_coverage({'text':'Ley 4-23 y Ley 39-25; TC/0019/24', 'evidence_ids':['a']}, evidence)
    assert result['unmatched_references'] == ['39-25', 'TC/0019/24']
    assert not result['semantic_verified']
