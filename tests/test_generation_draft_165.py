import asyncio
import legal_generation_165 as g
from web_client_165 import render_context


def test_explicit_subject(monkeypatch):
    monkeypatch.setattr(g, 'configured', lambda: True)
    monkeypatch.setenv('ELCOHE_GENERATION_DRAFT_SUBJECTS', 'allowed')
    assert g.can_generate_draft({'role':'user','sub':'allowed'})
    assert not g.can_generate_draft({'role':'user','sub':'other'})
    assert not g.can_generate_draft({'role':'public','sub':'allowed'})
    assert asyncio.run(g.generate_pilot({'query':'private'}, {'role':'user','sub':'allowed'}, True, draft=True))['status']=='PILOT_QUERY_NOT_ALLOWED'
    assert asyncio.run(g.generate_pilot({}, {'role':'user','sub':'allowed'}, False, draft=True))['status']=='DISABLED'


def test_verified_only():
    flags = dict(article_verified=True, official_source_verified=True, vigency_verified=True)
    record = dict(flags, text='public text', title='Law')
    entry = dict(kind='NORMATIVE', record=record, permissions=flags)
    context = {'legal_audit':{'evidence_catalog':{'ok':entry,'bad':dict(entry,record=dict(record, text_truncated=True)), 'private':dict(entry,kind='KNOWLEDGE'), 'candidate':dict(entry,permissions={})}}}
    assert [x['id'] for x in g.public_verified_payload(context)] == ['ok']


def test_page_group_and_draft():
    pages = [dict(instrument_type='ley',instrument_number='834',version_id=19,page=i,text='<script>') for i in (1,2)]
    result = {'normative_evidence':{'page_candidates':pages}, 'generation_pilot':{'draft':True,'generation_executed':True,'status':'PILOT_GENERATED','text':'Uno\nDos'}}
    html = render_context(result, {'role':'user'})
    assert html.count('<h3>Ley 834</h3>') == 1
    assert 'Página 1' in html and 'Página 2' in html
    assert '<script>' not in html and 'Uno\nDos' in html
