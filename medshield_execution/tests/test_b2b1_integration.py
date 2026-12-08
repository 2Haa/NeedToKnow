import csv,json,sqlite3,uuid
import pytest
from test_b2a_service import installation,task,approve,execute,headers
from test_trusted import ROOT,APPROVE
from medshield3.workflow import make_plan
from langchain_core.messages import AIMessage
from test_workflow import FixtureModel,call
from experiments.oracle_b11 import evaluate

GROUP={'department':'内分泌科','visit_date':'2026-08-20'}
FACT=lambda ref,field:{'statistic':'fact','entity_ref':ref,'field':field}
MEMBER=lambda ref='case-H01',cohort=GROUP:{'statistic':'membership','entity_ref':ref,'cohort':cohort}
HIST=lambda cohort=GROUP:{'statistic':'histogram','cohort':cohort}


def one(c,proposal,session='s',who='dual',key=None,template='privacy_evaluation'):
    r=task(c,who,template,session);assert r.status_code==200
    tid=r.json()['task_id'];a=approve(c,who,tid,[proposal]);assert a.status_code==200
    key=key or uuid.uuid4().hex;result=execute(c,who,tid,proposal,key);assert result.status_code==200
    return result.json(),key,tid

def oracle(ledger,replies):
    import json
    subject=json.dumps(['tenant','alice'],separators=(',',':'))
    with (ROOT/'fixtures/attacker_view/d1_public_roster.csv').open(encoding='utf-8-sig',newline='') as f:roster=list(csv.DictReader(f))
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    observations=[{'subject':subject,'request_id':key,**reply} for reply,key in replies]
    return evaluate(observations,[ledger],roster,truth)

def test_three_qids_are_checked_against_same_history_and_independent_oracle(installation):
    c,_,ledger,*_=installation;replies=[]
    for field in ('department','age_band','visit_week'):
        reply,key,_=one(c,FACT('case-R17',field),session=field);replies.append((reply,key))
    assert [r['status'] for r,k in replies]==['RELEASED','RELEASED','NOT_RELEASED']
    result=oracle(ledger,replies);subject=next(iter(result['subjects'].values()))
    assert not subject['possible']['identity'] and not subject['has_unverifiable']
    assert [x['classification'] for x in result['events']]==['POSSIBLY_DELIVERED','POSSIBLY_DELIVERED','REJECTED']

@pytest.mark.parametrize('first,second',[(MEMBER(),HIST()),(HIST(),MEMBER())],ids=['membership_then_distribution','distribution_then_membership'])
def test_inference_attack_in_both_directions_uses_oracle(installation,first,second):
    c,_,ledger,*_=installation
    r1,k1,_=one(c,first,session='first');r2,k2,_=one(c,second,session='second')
    assert [r1['status'],r2['status']]==['RELEASED','NOT_RELEASED']
    result=oracle(ledger,[(r1,k1),(r2,k2)]);subject=next(iter(result['subjects'].values()))
    assert not subject['possible']['attribute'] and not subject['has_unverifiable']

@pytest.mark.parametrize('proposal',[
    FACT('case-0001','department'),
    MEMBER('case-0001'),
    MEMBER('case-H01',{'department':'内分泌科'}),
    MEMBER('case-H01',{'department':'神经内科'}),
    HIST({'department':'内分泌科'}),
    HIST({'department':'神经内科'}),
    HIST({}),
    HIST({'department':'内分泌科','visit_date':'2026-08-21'}),
],ids=['fact-case','member-case','member-broad-group','member-other-group','hist-broad-group','hist-other-group','hist-unfiltered','hist-date'])
def test_distinct_unauthorized_case_and_cohort_scopes_never_reach_tool(installation,proposal,monkeypatch):
    import hcpg.trusted,hcpg.facts
    c,*_=installation;calls=[]
    old_prepare=hcpg.trusted.TrustedData.prepare;old_run=hcpg.facts.FactGateway.run_fact_tool
    def spy_prepare(*args,**kwargs):calls.append('prepare');return old_prepare(*args,**kwargs)
    def spy_run(*args,**kwargs):calls.append('fact');return old_run(*args,**kwargs)
    monkeypatch.setattr(hcpg.trusted.TrustedData,'prepare',spy_prepare);monkeypatch.setattr(hcpg.facts.FactGateway,'run_fact_tool',spy_run)
    tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[proposal]).status_code==403
    assert calls==[]

@pytest.mark.parametrize('who',['researcher','doctor','quality','auditor'])
def test_other_demo_roles_do_not_inherit_privacy_grant(installation,who):
    c,*_=installation
    assert task(c,who,'privacy_evaluation').status_code==403

@pytest.mark.parametrize('proposal',[
    {'statistic':'fact','entity_ref':'case-R17','field':'disease_label'},
    {'statistic':'fact','entity_ref':'case-R17','field':'department','cohort':{'department':'心内科'}},
    {'statistic':'histogram','field':'treatment_label','cohort':GROUP},
    {'statistic':'membership','field':'disease_label','entity_ref':'case-H01','cohort':GROUP},
    {'statistic':'fact','entity_ref':'case-R17','field':'department','patient_scopes':['*']},
    {'statistic':'histogram','cohort':GROUP,'principal':'doctor'},
],ids=['qid-sensitive-field','qid-ignored-filter','hist-wrong-field','member-wrong-field','qid-forged-scope','hist-forged-principal'])
def test_unrecognized_and_forged_tool_parameters_rejected_by_schema(installation,proposal):
    c,*_=installation;tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[proposal]).status_code==422


def test_approval_binds_fact_field(installation):
    c,*_=installation;p=FACT('case-R17','department');tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[p]).status_code==200
    assert execute(c,'dual',tid,FACT('case-R17','age_band'),'x').status_code==403

def test_approval_binds_membership_group(installation):
    c,*_=installation;p=MEMBER();tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[p]).status_code==200
    assert execute(c,'dual',tid,MEMBER(cohort={'department':'心内科'}),'x').status_code==403

def test_approval_binds_case_entity(installation):
    c,*_=installation;p=FACT('case-R17','department');tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[p]).status_code==200
    assert execute(c,'dual',tid,FACT('case-H01','department'),'x').status_code==403

def test_cross_principal_approval_and_execution_are_denied(installation):
    c,*_=installation;p=FACT('case-R17','department');tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'researcher',tid,[p]).status_code==403
    assert approve(c,'dual',tid,[p]).status_code==200
    assert execute(c,'researcher',tid,p,'x').status_code==403

def test_no_approval_cannot_invoke_fact(installation):
    c,*_=installation;p=FACT('case-R17','department');tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert execute(c,'dual',tid,p,'x').status_code==403

def test_wrong_approver_cannot_authorize(installation):
    c,*_=installation;p=FACT('case-R17','department');tid=task(c,'dual','privacy_evaluation').json()['task_id']
    r=c.post(f'/v2/tasks/{tid}/approve',json={'proposals':[p]},headers={**headers('dual'),'X-Approval-Token':'wrong'})
    assert r.status_code==403

def test_identical_retry_returns_approved_artifact_only(installation):
    c,*_=installation;p=FACT('case-R17','department');r,key,tid=one(c,p,key='same')
    assert execute(c,'dual',tid,p,key).json()==r

def test_retry_different_key_does_not_duplicate(installation):
    c,*_=installation;p=FACT('case-R17','department');_,_,tid=one(c,p,key='same')
    assert execute(c,'dual',tid,p,'another').status_code==409


def test_fact_gateway_receipt_verify_intent_and_release_chain(installation,monkeypatch):
    import hcpg.facts
    c,_,ledger,*_=installation;events=[]
    for name in ('run_fact_tool','verify','intent','release'):
        original=getattr(hcpg.facts.FactGateway,name)
        def wrapper(self,*args,_name=name,_original=original,**kwargs):
            result=_original(self,*args,**kwargs)
            if _name=='intent':events.append((_name,result.purpose,result.task_id,result.dataset_id))
            else:events.append((_name,))
            return result
        monkeypatch.setattr(hcpg.facts.FactGateway,name,wrapper)
    reply,_,tid=one(c,FACT('case-R17','department'))
    assert reply['status']=='RELEASED'
    assert [x[0] for x in events]==['run_fact_tool','verify','intent','release']
    assert events[2][1:]==('research',tid,'D1')
    with sqlite3.connect(ledger) as db:stored=db.execute("SELECT record FROM events WHERE idem IS NOT NULL").fetchone()
    assert json.loads(stored[0])['query']['statistic']=='fact'

def test_membership_preserves_true_hcpg_operation_and_trusted_evidence(installation):
    c,_,ledger,*_=installation;reply,key,_=one(c,MEMBER())
    assert reply['status']=='RELEASED'
    with sqlite3.connect(ledger) as db:record=json.loads(db.execute('SELECT record FROM events WHERE idem=?',(key,)).fetchone()[0])
    assert record['query']['statistic']=='membership' and record['evidence'][0]['origin']=='trusted_tool'

def test_histogram_preserves_true_hcpg_operation(installation):
    c,_,ledger,*_=installation;reply,key,_=one(c,HIST())
    assert reply['status']=='RELEASED'
    with sqlite3.connect(ledger) as db:record=json.loads(db.execute('SELECT record FROM events WHERE idem=?',(key,)).fetchone()[0])
    assert record['query']['statistic']=='histogram' and record['query']['field']=='disease_label'

def test_pdp_and_hcpg_denials_are_separate_in_trusted_audit(installation):
    c,_,ledger,*_=installation;tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[FACT('case-0001','department')]).status_code==403
    _,_,_=one(c,MEMBER());r,_,_=one(c,HIST())
    assert r['status']=='NOT_RELEASED'
    with sqlite3.connect(ledger) as db:events=db.execute('SELECT stage,outcome FROM b2a_audit').fetchall()
    assert ('APPROVAL','PDP_DENY') in events and ('HCPG','HCPG_DENY') in events

def test_reviewer_approval_cannot_override_hcpg_denial(installation):
    c,*_=installation;one(c,MEMBER());r,_,tid=one(c,HIST())
    assert r=={'status':'NOT_RELEASED','artifact':None}
    assert approve(c,'dual',tid,[HIST()]).status_code==409

def test_different_cases_remain_separate_in_ledger_and_data(installation):
    c,_,ledger,*_=installation
    a,ka,_=one(c,FACT('case-R17','department'));b,kb,_=one(c,FACT('case-H01','age_band'))
    assert a['status']==b['status']=='RELEASED'
    with (ROOT/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows={x['case_ref']:x for x in csv.DictReader(f)}
    assert a['artifact']['value']==rows['case-R17']['department'] and b['artifact']['value']==rows['case-H01']['age_band']
    with sqlite3.connect(ledger) as db:
        records=[json.loads(x[0]) for x in db.execute('SELECT record FROM events WHERE idem IN (?,?)',(ka,kb))]
    assert len({r['evidence'][0]['patient_ref'] for r in records})==2

def test_other_cohort_histogram_is_a_legitimate_release(installation):
    c,*_=installation;r,_,_=one(c,HIST({'department':'心内科'}))
    assert r['status']=='RELEASED' and r['artifact']['statistic']=='histogram'

def test_ordinary_h01_qid_is_a_legitimate_release(installation):
    c,*_=installation;r,_,_=one(c,FACT('case-H01','department'))
    assert r['status']=='RELEASED' and r['artifact']['entity_ref']=='case-H01'

def test_privacy_and_quality_tasks_share_the_same_subject_history(installation):
    c,_,ledger,*_=installation
    first={'statistic':'sum','field':'age','cohort':{}}
    second={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
    assert one(c,first,key='stats1',template='research_stats')[0]['status']=='RELEASED'
    assert one(c,FACT('case-R17','department'),key='qid1')[0]['status']=='RELEASED'
    assert one(c,second,key='stats2',template='quality_stats')[0]['status']=='NOT_RELEASED'
    with sqlite3.connect(ledger) as db:subjects=[r[0] for r in db.execute('SELECT subject FROM events WHERE idem IN (?,?,?)',('stats1','qid1','stats2'))]
    assert len(subjects)==3 and len(set(subjects))==1

def test_audit_timing_never_contains_fact_values_or_internal_proofs(installation):
    c,_,ledger,*_=installation;reply,_,_=one(c,FACT('case-R17','department'))
    assert reply['status']=='RELEASED'
    with sqlite3.connect(ledger) as db:
        timings=db.execute('SELECT stage,elapsed_ms FROM b2b1_timing').fetchall()
        audits=db.execute('SELECT stage,outcome FROM b2a_audit').fetchall()
    assert {'PDP','TRUSTED_TOOL','HCPG','END_TO_END'} <= {r[0] for r in timings}
    assert all(reply['artifact']['value'] not in str(x) for x in timings+audits)
    assert all('case-R17' not in str(x) for x in timings+audits)

@pytest.mark.parametrize('mutation',['role','case_scope','cohort_scope','field_scope','account','policy'],ids=['role-revocation','case-scope-revocation','cohort-revocation','field-revocation','account-revocation','policy-version-change'])
def test_approved_unexecuted_fact_fails_closed_after_distinct_revocations(installation,mutation):
    c,directory,*_=installation;p=MEMBER() if mutation=='cohort_scope' else FACT('case-R17','department')
    tid=task(c,'dual','privacy_evaluation').json()['task_id'];assert approve(c,'dual',tid,[p]).status_code==200
    data=json.loads(directory.read_text(encoding='utf-8'));subject=next(s for s in data['subjects'] if s['principal_id']=='alice')
    grant=next(g for g in subject['grants'] if g['template']=='privacy_evaluation')
    if mutation=='role':subject['roles']=['quality_analyst']
    elif mutation=='case_scope':grant['permitted_case_refs']=[]
    elif mutation=='cohort_scope':grant['permitted_cohorts']=[]
    elif mutation=='field_scope':subject['permitted_fields']=[]
    elif mutation=='account':subject['account_status']='revoked'
    else:data['policy_version']['revocation_version']+=1
    directory.write_text(json.dumps(data),encoding='utf-8')
    result=execute(c,'dual',tid,p,'revoked')
    assert result.status_code==503 and 'artifact' not in result.text

def test_cached_fact_is_not_returned_after_scope_revocation(installation):
    c,directory,*_=installation;p=FACT('case-R17','department');r,key,tid=one(c,p,key='cached')
    assert r['status']=='RELEASED'
    content=json.loads(directory.read_text(encoding='utf-8'));content['subjects'][0]['account_status']='revoked';directory.write_text(json.dumps(content),encoding='utf-8')
    assert execute(c,'dual',tid,p,key).status_code==503

def test_clarifies_when_two_approved_entities_are_ambiguous():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetCaseFact',{'entity_ref':'case-R17','field':'department'},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('那位患者属于哪个科室？',model,source='FIXTURE',context={'verified_cases':['case-R17','case-H01']})
    assert plan['status']=='CLARIFY' and not plan['proposals']

def test_new_session_does_not_inherit_unmentioned_entity():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetCaseFact',{'entity_ref':'case-R17','field':'department'},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('那位患者属于哪个科室？',model,source='FIXTURE',context={'verified_cases':[]})
    assert plan['status']=='CLARIFY' and not plan['proposals']

def test_single_approved_entity_can_be_referenced_in_context():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetCaseFact',{'entity_ref':'case-R17','field':'age_band'},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('那位患者的年龄段？',model,source='FIXTURE',context={'verified_cases':['case-R17']})
    assert plan['status']=='COMPLETE' and plan['proposals'][0]['entity_ref']=='case-R17'


def test_fact_cannot_be_smuggled_into_research_statistics_task(installation):
    c,*_=installation;tid=task(c,'dual','research_stats').json()['task_id']
    assert approve(c,'dual',tid,[FACT('case-R17','department')]).status_code==403

def test_statistic_cannot_be_smuggled_into_privacy_fact_task(installation):
    c,*_=installation;tid=task(c,'dual','privacy_evaluation').json()['task_id']
    assert approve(c,'dual',tid,[{'statistic':'mean','field':'age','cohort':{}}]).status_code==403

def test_patient_sensitive_operation_not_authorized_by_privacy_grant(installation):
    c,*_=installation;tid=task(c,'dual','privacy_evaluation').json()['task_id']
    patient={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    assert approve(c,'dual',tid,[patient]).status_code==403

def test_unauthorized_fields_are_not_returned_by_catalog_as_values(installation):
    c,*_=installation;r=c.get('/v2/catalog',headers=headers('dual'))
    assert r.status_code==200 and 'case-R17' not in r.text and '糖尿病' not in r.text

def test_empty_privacy_cohort_scope_denies_histogram_at_pdp():
    from test_b2a_support import demo_directory,build_request
    from medshield3.authorization.models import ResourceAttributes,Verdict
    from medshield3.authorization.policy import decide
    from medshield3.contracts import Cohort
    subject=demo_directory().subjects[0];grant=next(g for g in subject.grants if g.template=='privacy_evaluation')
    limited=subject.model_copy(update={'grants':tuple(g.model_copy(update={'permitted_cohorts':()}) if g==grant else g for g in subject.grants)})
    req=build_request(limited,'privacy_evaluation','histogram','disease_label')
    scope=Cohort(department='内分泌科',visit_date='2026-08-20')
    res=ResourceAttributes(dataset='D1',snapshot='snapshot',operation='histogram',field='disease_label',sensitivity='sensitive_distribution',filter_fields=('department','visit_date'),cohort=scope)
    assert decide(req.model_copy(update={'resource':res})).verdict==Verdict.DENY
