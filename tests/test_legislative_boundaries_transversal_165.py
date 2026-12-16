import public_legislative_sources_165 as s


def test_full_historical_number_is_scoped():
    pages = [{'page': 1, 'text': 'Ley 834-1978\nArtículo 1.- Texto.\nLey 845-78\nArtículo 1.- Ajeno.'}]
    scoped = s.gazette_scope(pages, s.GAZETTE_LAWS['834-78'], '834-78')
    assert len(scoped) == 1 and 'Texto.' in scoped[0]['text'] and 'Ajeno' not in scoped[0]['text']


def test_wrong_historical_year_is_rejected():
    pages = [{'page': 1, 'text': 'Ley 834-79\nArtículo 1.- Ajeno.'}]
    assert s.gazette_scope(pages, s.GAZETTE_LAWS['834-78'], '834-78') == []


def test_electoral_heading_with_title():
    pages = [{'page': 1, 'text': 'Ley Orgánica núm. 39-25\nArtículo 48.- Texto.\nArtículo 49.- Texto final.'}]
    scoped = s.gazette_scope(pages, s.KNOWN_LAWS['39-25'], '39-25')
    assert scoped and 'Artículo 49' in scoped[0]['text']


def test_electoral_heading_ambiguity():
    pages = [{'page': 1, 'text': 'Ley núm. 39-25\nLey Orgánica núm. 39-25\nArtículo 49.- Texto.'}]
    assert s.gazette_scope(pages, s.KNOWN_LAWS['39-25'], '39-25') == []
