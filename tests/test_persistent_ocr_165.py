import hashlib
import json
from io import BytesIO
from unittest.mock import MagicMock
import pytest
from pypdf import PdfWriter
import public_normative_archive_165 as a
import public_legislative_sources_165 as s


def fixture():
    w=PdfWriter(); w.add_blank_page(width=100,height=100)
    b=BytesIO(); w.write(b); data=b.getvalue()
    return data, {'sha256':hashlib.sha256(data).hexdigest(),'pages':{'1':{'page':1,'text':'OCR candidate'}}}


def test_preview_and_coverage(monkeypatch):
    data, record=fixture()
    monkeypatch.setattr(a,'connect_db',lambda:pytest.fail('unexpected DB'))
    assert a.seed_ocr(s.KNOWN_LAWS['39-25'],data,record)['status']=='PREVIEW'
    record['pages']={}
    with pytest.raises(ValueError): a.validate_ocr(data,record)


def test_read_integrity(monkeypatch):
    data, record=fixture(); payload=a.validate_ocr(data,record)
    conn=MagicMock(); cur=conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    monkeypatch.setattr(a,'connect_db',lambda:conn)
    monkeypatch.setenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE','1')
    cur.fetchone.return_value=(payload,hashlib.sha256(payload.encode()).hexdigest())
    assert a.read_ocr(s.KNOWN_LAWS['39-25'],data,[])==json.loads(payload)
    cur.fetchone.return_value=(payload,'wrong')
    assert a.read_ocr(s.KNOWN_LAWS['39-25'],data,[]) is None


def test_ocr_candidate_flags():
    data,_=fixture()
    pages=[{'page':1,'text':'Ley nún. 39-25 EN NOMBRE DE LA REPUBLICA\nArtículo 49.- Derogación. Texto candidato.\nArtículo 50.- Vigencia. Texto siguiente.'}]
    items=s.extract_archived_ocr_law(data,s.KNOWN_LAWS['39-25'],'39-25','derogación',['49'],pages)
    assert len(items)==1
    assert items[0]['review_required'] and not items[0]['article_verified']
    assert not items[0]['official_source_verified']
