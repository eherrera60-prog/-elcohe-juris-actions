import asyncio
import public_legislative_sources_165 as s
from legal_engine_165 import reconcile_public_normative_context


def test_single_missing_reference_is_reported():
    ref = {'instrument_type':'ley','instrument_number':'39-25','article':'49'}
    context = {'normative_evidence':{'status':'NORMATIVE_DOCUMENT_NOT_FOUND','reference':ref}}
    reconcile_public_normative_context(context)
    assert context['normative_recovery_summary']['unresolved_references'] == [ref]


def test_standalone_39_heading():
    pages = [{'page':1,'text':'Índice\nLey 39-25. Tribunal Superior Electoral'}, {'page':2,'text':'Núm. 39-25\nArtículo 48.- Texto.\nArtículo 49.- Derogación.\nArtículo 50.- Final.'}]
    items = s.extract_law(b'fixture',s.KNOWN_LAWS['39-25'],'39-25','49',pages=pages)
    assert len(items)==1 and not items[0]['verified']


def test_registry_remedy_prioritizes_specific_provisions(monkeypatch):
    pages = [{'page':1,'text':'Núm. 4-23\n'+'\n'.join(f'Artículo {i}.- Texto candidato.' for i in [31,107,108,191,192,193,194,195])}]
    monkeypatch.setattr(s,'extract_pages',lambda _:pages)
    items=s.extract_thematic_law(b'fixture',s.KNOWN_LAWS['4-23'],'4-23','Restablecimiento de acta de nacimiento anulada',[])
    assert [i['article'] for i in items][:6]==['107','108','191','192','193','194']
    assert not s.civil_registry_remedy('Anulación de sentencia de casación')


def test_regulation_retries_transient_failure(monkeypatch):
    calls=[]
    async def recover(*args,**kwargs):
        calls.append(1)
        return {'status':'SOURCE_ACCESS_FAILED','http_status':503 if len(calls)==1 else 403}
    monkeypatch.setattr(s,'recover_document',recover)
    diagnostics=[]
    assert asyncio.run(s.recover_jce_regulation('', ['123'], diagnostics))==[]
    assert len(calls)==2 and any(d['status']=='TRANSIENT_RETRY' for d in diagnostics)
