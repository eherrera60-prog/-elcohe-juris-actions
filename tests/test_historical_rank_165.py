from normative_registry_165 import rank_historical_pages
from public_legislative_sources_165 import gazette_scope, ALTERNATE_LAWS


def test_rank_distant_articles_and_continuation():
    pages = [{'page': i, 'version_id': 19, 'text': f'Art. {i*4-3}.— Texto\nArt. {i*4}.— Texto'} for i in range(1, 34)]
    result = rank_historical_pages(pages, ['1', '44'])
    assert {1, 2, 10, 11, 12} <= {p['page'] for p in result}
    assert len(result) <= 6
    assert all('article' not in p for p in result)


def test_alternate_edition_scoped():
    pages = [{'page': 1, 'text': 'Ley Orgánica del Tribunal Superior Electoral\nNúm. 39-25\nArtículo 49.- Texto propio.'},
             {'page': 2, 'text': 'Ley núm. 40-25\nArtículo 50.- Texto ajeno.'}]
    result = gazette_scope(pages, ALTERNATE_LAWS['39-25'][0], '39-25')
    assert 'Texto propio' in result[0]['text']
    assert not any('Texto ajeno' in p['text'] for p in result)
