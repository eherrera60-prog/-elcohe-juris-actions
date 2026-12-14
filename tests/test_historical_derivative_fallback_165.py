import hashlib
from io import BytesIO
from pypdf import PdfWriter
from normative_provenance_165 import locate_historical_article


def fixture():
    out = BytesIO(); writer = PdfWriter(); writer.add_blank_page(width=100,height=100); writer.write(out)
    pdf = out.getvalue(); sha = hashlib.sha256(pdf).hexdigest()
    url = 'https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/test/content'
    p = dict(original_sha256='a'*64, segment_sha256='b'*64, derived_sha256=sha,
             source_url=url, review_required=True, official_source_verified=False,
             instrument_identity_verified=False, vigency_verified=False,
             original_start_page=10, original_end_page=10, page_count=1,
             page_mapping=[dict(page=1,original_page=10)], gazette_candidate='9478')
    return pdf,[dict(page=1,text='Art. 45,—Texto.\nArt. 46.—Otro.')],sha,url,p


def test_candidate_only():
    pdf,pages,sha,url,p = fixture()
    r = locate_historical_article(pdf,pages,'ley','834','45',sha,url,p)
    assert r['status']=='HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW'
    assert r['candidates'][0]['historical_reference_start']['original_page']==10
    assert not r['article_verified'] and r['review_required']


def test_reject_hash_and_mapping():
    pdf,pages,sha,url,p = fixture()
    assert locate_historical_article(pdf+b'x',pages,'ley','834','45',sha,url,p)['status']=='HISTORICAL_PROVENANCE_REVIEW_REQUIRED'
    p['page_mapping'][0]['original_page']=11
    assert locate_historical_article(pdf,pages,'ley','834','45',sha,url,p)['status']=='HISTORICAL_PROVENANCE_REVIEW_REQUIRED'


def test_no_digit_inference():
    pdf,pages,sha,url,p = fixture(); pages[0]['text']='Art. 4.—Texto.\nArt. 46.—Otro.'
    assert locate_historical_article(pdf,pages,'ley','834','44',sha,url,p)['status']=='ARTICLE_NOT_LOCATED'


def test_damaged_numeric_continuation_is_not_short_article():
    pdf,pages,sha,url,p = fixture()
    pages[0]['text'] = 'Art. 1,35Jr--Texto ajeno.\nArt. 2.—Otro.'
    assert locate_historical_article(pdf,pages,'ley','834','1',sha,url,p)['status']=='ARTICLE_NOT_LOCATED'


def test_other_damaged_numeric_continuations():
    pdf,pages,sha,url,p = fixture()
    pages[0]['text'] = 'Art. 1 l0.—Texto ajeno.\nArt. 1:2.—Otro texto.\nArt. 2.—Final.'
    assert locate_historical_article(pdf,pages,'ley','834','1',sha,url,p)['status']=='ARTICLE_NOT_LOCATED'
