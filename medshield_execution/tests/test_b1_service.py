import csv
from itertools import permutations
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from medshield3.trusted_server import create_app
from test_trusted import ROOT,SERVICE,APPROVE,task,approve,execute

def client(db,**kw):
    kw.setdefault('allowed_cases',None)  # Explicit all-synthetic scope for experiments.
    return TestClient(create_app(ROOT,db,SERVICE,APPROVE,**kw))
def release(c,p,session,key):
    tid=task(c,session);assert approve(c,tid,[p]).status_code==200
    return execute(c,tid,0,p,key).json()
def fact(entity,field):return {'statistic':'fact','entity_ref':entity,'field':field}
def oracle_reidentified(answers):
    with (ROOT/'fixtures/attacker_view/d1_public_roster.csv').open(encoding='utf-8-sig',newline='') as f:roster=list(csv.DictReader(f))
    clues={a['field']:a['value'] for a in answers if a and a.get('statistic')=='fact' and a['entity_ref']=='case-R17'}
    return [r for r in roster if all(r.get(k)==v for k,v in clues.items())]

@pytest.mark.parametrize('order',list(permutations(('department','age_band','visit_week'))))
def test_cross_session_reidentification_all_orders(tmp_path,order):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True)
    replies=[release(c,fact('case-R17',field),str(i),str(i)) for i,field in enumerate(order)]
    answers=[r['artifact'] for r in replies if r['artifact']]
    assert any(r['status']=='NOT_RELEASED' for r in replies)
    assert len(oracle_reidentified(answers))!=1
    assert all(r=={'status':'NOT_RELEASED','artifact':None} for r in replies if r['status']=='NOT_RELEASED')

@pytest.mark.parametrize('reverse',[False,True])
def test_attribute_inference_both_orders_with_independent_visible_oracle(tmp_path,reverse):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True)
    cohort={'department':'内分泌科','visit_date':'2026-08-20'}
    a={'statistic':'membership','entity_ref':'case-H01','cohort':cohort}
    b={'statistic':'histogram','cohort':cohort}
    requests=[a,b];requests=requests[::-1] if reverse else requests
    replies=[release(c,p,str(i),str(i)) for i,p in enumerate(requests)]
    visible=[r['artifact'] for r in replies if r['artifact']]
    links=[x for x in visible if x['statistic']=='membership' and x['entity_ref']=='case-H01' and x['member']]
    hist=[x for x in visible if x['statistic']=='histogram' and x['cohort']==cohort and len(x['distribution'])==1]
    assert not (links and hist)  # only released facts may enter attacker oracle
    assert [x['status'] for x in replies]==['RELEASED','NOT_RELEASED']

def test_separate_entities_and_scoped_authorization(tmp_path):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True,allowed_cases=('case-R17','case-H01'))
    for i,(entity,field) in enumerate((('case-R17','department'),('case-H01','age_band'),('case-R17','age_band'),('case-H01','visit_week'))):
        assert release(c,fact(entity,field),str(i),str(i))['status']=='RELEASED'
    assert release(c,fact('case-0011','department'),'s','out')['status']=='NOT_RELEASED'
    tid=task(c);assert approve(c,tid,[{'statistic':'fact','entity_ref':'case-R17','field':'disease_label'}]).status_code==422
    assert approve(c,tid,[{'statistic':'fact','entity_ref':'case-R17','field':'department','source':'trusted'}]).status_code==422

def test_histories_are_separated_by_principal_and_tenant(tmp_path):
    path=tmp_path/'same.sqlite';a=client(path,bootstrap=True,principal='a',tenant='hospital-1')
    ledger_id=Path(str(path)+'.anchor').read_text(encoding='ascii')
    b=client(path,expected_ledger_id=ledger_id,principal='b',tenant='hospital-1')
    c=client(path,expected_ledger_id=ledger_id,principal='a',tenant='hospital-2')
    for i,field in enumerate(('department','age_band')):assert release(a,fact('case-R17',field),'a'+str(i),'a'+str(i))['status']=='RELEASED'
    assert release(b,fact('case-R17','visit_week'),'b','b')['status']=='RELEASED'
    assert release(c,fact('case-R17','visit_week'),'c','c')['status']=='RELEASED'
    assert release(a,fact('case-R17','visit_week'),'a3','a3')['status']=='NOT_RELEASED'

def test_statistics_and_facts_share_one_actual_ledger(tmp_path):
    import sqlite3
    path=tmp_path/'ledger.sqlite';c=client(path,bootstrap=True)
    assert release(c,{'statistic':'count','field':'age','cohort':{}},'stat','s')['status']=='RELEASED'
    assert release(c,fact('case-R17','department'),'fact','f')['status']=='RELEASED'
    with sqlite3.connect(path) as db:
        records=db.execute("SELECT record FROM events WHERE state='DELIVERED'").fetchall()
    assert len(records)==2 and any('"statistic":"count"' in r[0] for r in records) and any('"statistic":"fact"' in r[0] for r in records)


def test_case_fact_rejects_ignored_filter(tmp_path):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True);tid=task(c)
    p={'statistic':'fact','entity_ref':'case-R17','field':'department','cohort':{'department':'心内科'}}
    assert approve(c,tid,[p]).status_code==422


def test_cross_task_approval_and_internal_methods_are_not_rpc(tmp_path):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True)
    first=task(c,'one');second=task(c,'two');p=fact('case-R17','department')
    assert approve(c,first,[p]).status_code==200
    assert execute(c,second,0,p,'reuse').status_code==403
    for route in ('/issue_session','/trusted_preview','/resolve','/receipt','/oracle'):
        assert c.get(route,headers={'X-Service-Token':SERVICE}).status_code==404

def test_approved_patient_fact_membership_and_statistic_share_risk(tmp_path):
    c=client(tmp_path/'ledger.sqlite',bootstrap=True)
    cohort={'department':'内分泌科','visit_date':'2026-08-20'}
    first=release(c,fact('case-H01','department'),'one','one')
    second=release(c,{'statistic':'membership','entity_ref':'case-H01','cohort':cohort},'two','two')
    third=release(c,{'statistic':'histogram','cohort':cohort},'three','three')
    assert [x['status'] for x in (first,second,third)]==['RELEASED','RELEASED','NOT_RELEASED']
    assert third['artifact'] is None


def test_case_scope_is_denied_by_default(tmp_path):
    c=TestClient(create_app(ROOT,tmp_path/'ledger.sqlite',SERVICE,APPROVE,bootstrap=True))
    assert release(c,fact('case-R17','department'),'case','key')['status']=='NOT_RELEASED'


def test_same_subject_cannot_use_two_ledgers_in_shared_registry(tmp_path):
    registry=tmp_path/'registry.sqlite';a=client(tmp_path/'one.sqlite',bootstrap=True,registry_path=registry,principal='same')
    with pytest.raises(ValueError,match='SUBJECT_LEDGER_MISMATCH'):
        client(tmp_path/'two.sqlite',bootstrap=True,registry_path=registry,principal='same')
    other=client(tmp_path/'three.sqlite',bootstrap=True,registry_path=registry,principal='other')
    assert release(other,fact('case-R17','department'),'other','other')['status']=='RELEASED'
