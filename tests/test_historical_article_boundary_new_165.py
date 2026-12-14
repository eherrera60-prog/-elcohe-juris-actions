from normative_engine_165 import locate_instrument_article

HEADER = 'EL CONGRESO NACIONAL\nEn Nombre de la República\nNUMERO 834\n'

def test_formula_and_comma_heading():
    r = locate_instrument_article([{'page':1,'text':HEADER+'Art, 2.—Texto candidato.\nArt. 3.—Otro texto.'}], 'ley','834','2')
    assert r['status']=='ARTICLE_CANDIDATE'
    assert r['candidates'][0]['text']=='Art, 2.—Texto candidato.'
    assert not r['article_verified'] and r['review_required']

def test_no_digit_inference():
    r=locate_instrument_article([{'page':1,'text':HEADER+'Art, |—Texto.\nArt. 2.—Otro.'}], 'ley','834','1')
    assert r['status']=='ARTICLE_NOT_LOCATED'

def test_modern_document_unchanged():
    r=locate_instrument_article([{'page':1,'text':'Ley 123-24\nArt, 2.—Texto.'}], 'ley','123-24','2')
    assert r['status']=='ARTICLE_NOT_LOCATED'
