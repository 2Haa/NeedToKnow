import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from medshield3.trusted_server import create_app

ROOT=Path(os.environ.get('HCPG_ROOT',r'D:\research software\python\MedShield-HCPG-Core'))
SERVICE='s'*32
APPROVE='a'*32

@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(ROOT,tmp_path/'ledger.sqlite',SERVICE,APPROVE,dataset='D0',bootstrap=True))

def task(c,session='s1'):
    r=c.post('/tasks',json={'session_id':session},headers={'X-Service-Token':SERVICE});assert r.status_code==200;return r.json()['task_id']

def approve(c,t,items):
    return c.post(f'/tasks/{t}/approve',json={'proposals':items},headers={'X-Service-Token':SERVICE,'X-Approval-Token':APPROVE})

def execute(c,t,index,p,key):
    return c.post(f'/tasks/{t}/execute',json={'index':index,'proposal':p,'request_id':key},headers={'X-Service-Token':SERVICE})

def test_trusted_boundary_approval_and_injection(client):
    t=task(client);p={'statistic':'sum','field':'age','cohort':{}}
    assert execute(client,t,0,p,'1').status_code==403
    assert client.post(f'/tasks/{t}/approve',json={'proposals':[p]},headers={'X-Service-Token':SERVICE}).status_code==403
    assert approve(client,t,[p]).status_code==200
    assert execute(client,t,0,{'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}},'1').status_code==403
    assert execute(client,t,0,p,'1').json()['artifact']['value']=='1192'
    assert execute(client,t,0,p,'1').json()['artifact']['value']=='1192'
    assert execute(client,t,0,p,'different').status_code==409
    assert client.get('/catalog').status_code==401
    assert client.post('/tasks',json={'session_id':'x','principal_id':'forged'},headers={'X-Service-Token':SERVICE}).status_code==422

def test_cross_session_differential_protection(client):
    p={'statistic':'sum','field':'age','cohort':{}}
    q={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
    a=task(client,'a');assert approve(client,a,[p]).status_code==200
    assert execute(client,a,0,p,'a').json()['status']=='RELEASED'
    b=task(client,'b');assert approve(client,b,[q]).status_code==200
    result=execute(client,b,0,q,'b').json()
    assert result=={'status':'NOT_RELEASED','artifact':None}
    assert '1078' not in str(result)

def test_invalid_fields_and_unapproved_steps(client):
    t=task(client)
    assert approve(client,t,[{'statistic':'sum','field':'disease_label','cohort':{}}]).status_code==422
    assert approve(client,t,[{'statistic':'sum','field':'age','cohort':{'arbitrary_sql':'SELECT'}}]).status_code==422

def test_two_metrics_requires_exact_approval_and_preserves_both(client):
    t=task(client);p={'statistic':'count','field':'age','cohort':{}};q={'statistic':'mean','field':'age','cohort':{}}
    assert approve(client,t,[p,q]).json()['steps']==2
    assert approve(client,t,[p,q]).status_code==409
    assert execute(client,t,1,q,'next').status_code==403
    assert execute(client,t,0,p,'first').json()['artifact']['value']=='24'
    assert execute(client,t,1,q,'second').json()['artifact']['value']=='149/3'

def test_schema_rejects_spoofed_reference_and_bad_auth(client):
    t=task(client);p={'statistic':'sum','field':'age','cohort':{}}
    assert approve(client,t,[p]).status_code==200
    body={'index':0,'proposal':{**p,'candidate_result_ref':'forged'},'request_id':'x'}
    assert client.post(f'/tasks/{t}/execute',json=body,headers={'X-Service-Token':SERVICE}).status_code==422
    assert client.post('/tasks',json={'session_id':'s'},headers={'X-Service-Token':'wrong'}).status_code==401

def test_ledger_requires_explicit_bootstrap_or_pinned_identity(tmp_path):
    path=tmp_path/'pinned.sqlite'
    with pytest.raises(ValueError,match='LEDGER_ID_REQUIRED'):create_app(ROOT,path,SERVICE,APPROVE)
    create_app(ROOT,path,SERVICE,APPROVE,bootstrap=True)
    ledger_id=Path(str(path)+'.anchor').read_text(encoding='ascii')
    with pytest.raises(ValueError,match='BOOTSTRAP_REQUIRES_NEW_LEDGER'):create_app(ROOT,path,SERVICE,APPROVE,bootstrap=True)
    create_app(ROOT,path,SERVICE,APPROVE,expected_ledger_id=ledger_id)
    path.unlink();Path(str(path)+'.anchor').unlink()
    with pytest.raises(Exception,match='LEDGER_MISSING'):create_app(ROOT,path,SERVICE,APPROVE,expected_ledger_id=ledger_id)

def test_denial_does_not_write_private_value_to_agent_audit(client,tmp_path):
    import sqlite3
    a=task(client,'s1');b=task(client,'s2')
    p={'statistic':'sum','field':'age','cohort':{}}
    q={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
    assert approve(client,a,[p]).status_code==200
    assert execute(client,a,0,p,'key1').json()['status']=='RELEASED'
    assert approve(client,b,[q]).status_code==200
    assert execute(client,b,0,q,'key2').json()['status']=='NOT_RELEASED'
    with sqlite3.connect(tmp_path/'ledger.sqlite') as db:
        rows=db.execute('SELECT event,status,elapsed_ms FROM agent_audit').fetchall()
        denied=db.execute("SELECT record,artifact FROM events WHERE state='REJECTED'").fetchall()
    assert denied==[(None,None)]
    assert all('1078' not in str(row) and 'd0-p' not in str(row) for row in rows)
