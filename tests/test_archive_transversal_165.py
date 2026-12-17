import asyncio
import hashlib
from io import BytesIO
import pytest
from pypdf import PdfWriter
import public_normative_archive_165 as a
import public_normative_bridge_165 as b
import public_legislative_sources_165 as s

@pytest.fixture
def pdf():
    w=PdfWriter(); w.add_blank_page(width=100,height=100)
    out=BytesIO(); w.write(out); return out.getvalue()

@pytest.mark.parametrize('identity,heading,article', [('CODIGO_TRABAJO','Código de Trabajo','88'),('CODIGO_PROCEDIMIENTO_CIVIL','Código de Procedimiento Civil','1')])
def test_code_archive(monkeypatch,pdf,identity,heading,article):
    url=b.PUBLIC_EDITIONS[identity][1]
    pages=[{'page':1,'text':f'{heading}\nArt. {article}.- Texto candidato.\nArt. {int(article)+1}.- Siguiente.'}]
    monkeypatch.setattr(a,'read_archive',lambda *args:pdf)
    monkeypatch.setattr(a,'read_ocr',lambda *args:pages)
    async def no_network(*args,**kwargs): pytest.fail('network not expected')
    monkeypatch.setattr(b,'recover_document',no_network)
    diag=[]; items=asyncio.run(b.recover_public_articles(f'Artículo {article} del {heading}',diag))
    assert len(items)==1,diag
    assert items[0]['extraction_method']=='OCR_OPERATOR_SUPPLIED'
    assert not items[0]['article_verified'] and not items[0]['official_source_verified']
    assert a.seed_archive(url,pdf,hashlib.sha256(pdf).hexdigest(),identity,article,instrument_type='code',preserve_unresolved=True)['status']=='PREVIEW'

def test_regulation_archive(monkeypatch,pdf):
    pages=[{'page':1,'text':'Reglamento de aplicación de la Ley núm. 4-23\nArtículo 123.- Texto candidato.\nArtículo 124.- Siguiente.'}]
    monkeypatch.setattr(a,'read_archive',lambda *args:pdf)
    monkeypatch.setattr(a,'read_ocr',lambda *args:pages)
    async def no_network(*args,**kwargs): pytest.fail('network not expected')
    monkeypatch.setattr(s,'recover_document',no_network)
    items=asyncio.run(s.recover_jce_regulation('Reglamento Ley 4-23',['123'],[]))
    assert len(items)==1 and items[0]['instrument_type']=='reglamento'
    assert not items[0]['article_verified']
    assert a.seed_archive(s.JCE_REGULATION,pdf,hashlib.sha256(pdf).hexdigest(),'4-23','123',instrument_type='regulation',preserve_unresolved=True)['status']=='PREVIEW'

def test_wrong_binding_and_pinned(pdf):
    sha=hashlib.sha256(pdf).hexdigest()
    with pytest.raises(ValueError): a.seed_archive(s.JCE_REGULATION,pdf,sha,'CODIGO_TRABAJO','88',instrument_type='code',preserve_unresolved=True)
    with pytest.raises(ValueError,match='Pinned edition'): a.seed_archive(b.PUBLIC_EDITIONS['CODIGO_CIVIL'][1],pdf,sha,'CODIGO_CIVIL','1384',instrument_type='code',preserve_unresolved=True)
    assert b.extract_public_articles(pdf,'CODIGO_CIVIL',['1384'],pages=[{'page':1,'text':'Código Civil\nArt. 1384.- Texto.\nArt. 1385.- Siguiente.'}])==[]
