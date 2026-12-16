from unittest.mock import Mock
import normative_registry_165 as r
import public_legislative_sources_165 as s


def test_single_missing_article_recovers_authorized_pages(monkeypatch):
    ref = {'instrument_type': 'ley', 'instrument_number': '834', 'article': '44'}
    monkeypatch.setattr(r, 'retrieve_normative_evidence', Mock(return_value={'status': 'ARTICLE_NOT_LOCATED', 'reference': ref, 'items': []}))
    pages = [{'instrument_type': 'ley', 'instrument_number': '834', 'version_id': 19, 'page': i, 'text': text} for i, text in [(1, 'Art. 1.- Texto'), (10, 'Art. 39.- Texto'), (11, 'OCR dudoso'), (12, 'Art, 45.-- Texto')]]
    search = Mock(return_value=pages)
    monkeypatch.setattr(r, 'recover_normative_page_candidates', search)
    result = r.retrieve_normative_context('Artículo 44 de la Ley 834-78', {'role':'admin','sub':'test'})
    search.assert_called_once_with('Ley 834', {'role':'admin','sub':'test'}, 50)
    assert {11, 12} <= {p['page'] for p in result['page_candidates']}
    assert not result['items'] and not result['article_recovery_complete']
    assert all('article' not in p for p in result['page_candidates'])


def test_gazette_39_scope_excludes_summary_and_other_law():
    pages = [{'page':1,'text':'Ley núm. 39-25, Orgánica del Tribunal Superior Electoral.\nEL CONGRESO NACIONAL\nLey núm. 39-25\nArtículo 49.- Texto propio.\nArtículo 50.- Vigencia.'}, {'page':2,'text':'Ley núm. 40-25\nArtículo 49.- Texto ajeno.'}]
    url = s.GAZETTE_LAWS['39-25']
    result = s.extract_law(b'fixture', url, '39-25', '49', pages=pages)
    assert len(result) == 1 and 'Texto propio' in result[0]['text']
    assert not result[0]['verified']
    assert not s.gazette_scope(pages, url, '40-25')
