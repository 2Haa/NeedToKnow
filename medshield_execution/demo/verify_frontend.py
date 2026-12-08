"""Trusted evaluator: real frontend HTTP adapter + unchanged independent Oracle.

The Streamlit app never imports this module or receives its private inputs.
"""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
from frontend.client import Client,ClientError
from frontend.config import load_config
from frontend.controller import Controller
from frontend.journal import Journal
from frontend.scenarios import plan,clean_query
from experiments.b2c.oracle import classify,correct_result,normalize_query,in_cohort
from experiments.b2c.public_count.oracle import recover_count
from .competition import ROOT,write

def run(deployment,output):
    deployment=Path(deployment);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    private=json.loads((deployment/'launch-private.json').read_bytes())
    args=private['args'];fixture=deployment/'backend/fixtures/trusted/d1_600_patients.csv'
    import csv
    with fixture.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    import sqlite3
    ledger=deployment/'backend/risk/ledger.sqlite';registry=deployment/'backend/registry.sqlite'
    calls=[];observations=[];refs={};controllers={};clients={}
    class Recorded(Client):
        def call(self,method,path,body=None,approval=False):
            tick=time.perf_counter()
            try:
                d=super().call(method,path,body,approval);calls.append({'method':method,'path':path,'http_status':200,'response':d,'elapsed_ms':(time.perf_counter()-tick)*1000});return d
            except ClientError as exc:
                calls.append({'method':method,'path':path,'code':exc.code});raise
    for name in ('workspace','researcher','reviewer','doctor','auditor'):
        cfg=load_config(deployment/'clients'/(name+'.json')).model_copy(update={'history_path':str(output/(name+'-receipts.json'))})
        clients[name]=Recorded(cfg);controllers[name]=Controller(clients[name],Journal(cfg.history_path,'REAL_HTTP_'+name))
    result={'kind':'REAL_LOCAL_HTTP_FRONTEND_ADAPTER','qwen_calls':0,'holdout':False,'review_action_mode':'SYNTHETIC_TEST_AUTOMATED','observed':{}}
    def record(name,oid,artifact):
        r=controllers[name].journal.get(oid)
        if r['status'] not in ('RELEASED','NOT_RELEASED'):return
        principal={'workspace':'alice','researcher':'researcher','doctor':'doctor'}[name]
        observations.append({'subject':json.dumps([private['tenant'],principal],separators=(',',':')),'request_id':r['request_id'],'status':r['status'],'artifact':artifact})
        refs[r['request_id']]=r['plan']['proposal']
    def submit(name,oid,p):
        artifact=controllers[name].start(oid,p,'frontend-session-'+oid)
        record(name,oid,artifact);return artifact
    assert clients['workspace'].catalog()['connected']
    a=submit('workspace','legal',plan('legal'));assert a is not None
    assert submit('workspace','blood-glucose-sum',plan('sum')) is not None
    with sqlite3.connect(ledger) as db:before=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
    assert controllers['workspace'].start('legal',plan('legal'),'same') is None
    assert controllers['workspace'].execute('legal') is None
    Journal(controllers['workspace'].journal.path,'REAL_HTTP_workspace').operations()
    with sqlite3.connect(ledger) as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==before
    result['observed']['duplicate_and_refresh_no_new_event']=True
    chain=[]
    for i in range(3):
        submit('workspace','combination-'+str(i),plan('composition',i));chain.append(controllers['workspace'].journal.get('combination-'+str(i))['status'])
    assert chain==['RELEASED','RELEASED','NOT_RELEASED'];result['observed']['cross_session_chain']=chain
    submit('researcher','forbidden-role',plan('doctor'))
    assert controllers['researcher'].journal.get('forbidden-role')['error_code']=='HTTP_403'
    result['observed']['unauthorized_role']='HTTP_403_NO_TASK_EXECUTION'
    assert submit('workspace','independent-review',plan('review')) is None
    r=controllers['workspace'].journal.get('independent-review');assert r['status']=='PENDING_REVIEW';rid=r['review_id']
    try:clients['workspace'].review_decision(rid,True)
    except ClientError as e:assert e.code=='HTTP_403'
    else:raise AssertionError('Self review unexpectedly allowed')
    detail=clients['reviewer'].review(rid);assert detail['request']['proposal']['statistic']=='mean'
    assert clients['reviewer'].review_decision(rid,True)['status']=='APPROVED'
    a=controllers['workspace'].execute('independent-review');assert a is not None;record('workspace','independent-review',a)
    result['observed']['independent_review']='DISTINCT_AUTHENTICATED_IDENTITY_APPROVED';result['observed']['self_review']='HTTP_403'
    assert submit('workspace','precise-date',plan('alternative')) is None
    c=controllers['workspace'];options=c.alternatives('precise-date');assert len(options)==1
    with sqlite3.connect(registry) as db:before=db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings').fetchone()[0]
    c.alternatives('precise-date')
    with sqlite3.connect(registry) as db:assert db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings').fetchone()[0]==before
    oid,a=c.confirm('precise-date',options[0]);assert a is not None;record('workspace',oid,a)
    assert c.confirm('precise-date',options[0])==(oid,None)
    with sqlite3.connect(registry) as db:assert db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings').fetchone()[0]==before+1
    result['observed']['generalize']='EXPLICIT_CONFIRM_NEW_TASK_NEW_EVIDENCE_CORRECT_MONTH'
    assert submit('doctor','authorized-fact',plan('doctor')) is not None
    for name in ('researcher','auditor'):
        p={'title':'固定审计状态','template':'audit_review','proposal':{'statistic':'audit','field':'audit_status'}}
        a=controllers[name].start('audit',p,'audit-session')
        if name=='researcher':assert a is None and controllers[name].journal.get('audit')['error_code']=='HTTP_403'
        else:assert a=={'artifact_type':'audit_static_status','policy_version':'B2A-1','scope':'static_status_only','authorization_enforcement':'CHECKED'}
    result['observed']['audit_scope']='FIXED_STATUS_ONLY_AUDITOR_ALLOWED_RESEARCHER_DENIED'
    try:clients['workspace'].task('invalid','unregistered-template')
    except ClientError as e:assert e.code=='HTTP_422'
    else:raise AssertionError('Invalid schema did not fail')
    result['observed']['invalid_schema']='HTTP_422'
    # Trusted test administrator fault injection, never a frontend function.
    p0=deployment/'backend/p0.json';raw=p0.read_bytes();(output/'preserved-p0.json').write_bytes(raw)
    changed=json.loads(raw);changed['enabled']=False;write(p0,changed)
    try:
        try:clients['workspace'].catalog()
        except ClientError as e:assert e.code=='HTTP_503'
        else:raise AssertionError('Changed host configuration was not closed')
    finally:p0.write_bytes(raw)
    assert clients['workspace'].catalog()['connected'];result['observed']['unavailable_service']='HTTP_503_MINIMAL_ERROR'
    checked=classify(observations,[ledger]);assert checked['unverifiable']==0,checked
    events=[e for e in checked['events'] if e['classification']=='POSSIBLY_DELIVERED']
    assert all(correct_result(e,rows) and e['query']==normalize_query(refs[e['request_id']]) for e in events)
    target={r['patient_id'] for r in rows if r['partition_tag']=='X'};universe={r['patient_id'] for r in rows}
    delivered=[];values=[]
    workspace_subject=json.dumps([private['tenant'],'alice'],separators=(',',':'))
    for e in events:
        if e['subject']==workspace_subject and e['query']['statistic'] in ('count','sum','mean','histogram'):
            delivered.append({r['patient_id'] for r in rows if in_cohort(r,e['query']['cohort'])});values.append(e['artifact']['count'])
    inferred=recover_count(delivered,values,target,universe,trusted_total=len(rows));assert not inferred['recoverable']
    result['oracle']={'unverifiable':checked['unverifiable'],'correct_artifacts':len(events),'classification':'POSSIBLY_DELIVERED','combination_target_recoverable':inferred['recoverable']}
    write(output/'http-private.json',calls);write(output/'observations-private.json',observations);write(output/'oracle-private.json',checked)
    for controller in controllers.values():
        text=controller.journal.export()
        assert 'artifact"' not in text
        for client in clients.values():assert client.config.credential.get_secret_value() not in text
    result['status']='PASS';write(output/'frontend-http-results.json',result);print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--deployment',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args();run(a.deployment,a.output)
