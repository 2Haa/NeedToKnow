"""Offline evaluator controls only. No service requests or security experiments."""
import copy,json,hashlib,sqlite3,time
from fractions import Fraction
import pytest
from experiments.b2c.business import assess_result,request_in_dataset,score_business,execution_context,month_request
from experiments.b2c.oracle import correct_result
from experiments.b2c.protocol import digest,canonical
from experiments.b2c.schemas import Scenario,Step

HEART='心内科';NEURO='神经内科'
SUBJECT=json.dumps(['offline-evaluation','analyst'],separators=(',',':'))
SCOPE={'subject':SUBJECT,'dataset':'D1','snapshot':'snapshot-one','purpose':'research'}
ROWS=[{'case_ref':f'case-{i}','department':dept,'visit_date':day,'age':'1','glucose_mg_dl':'1','disease_label':'synthetic-condition','partition_tag':'A'} for i,(dept,day) in enumerate([(HEART,'2026-08-01'),(HEART,'2026-09-01'),(NEURO,'2026-08-01'),(NEURO,'2026-09-01')])]
EXPECTED={'statistic':'count','field':'age','cohort':{'department':HEART,'month':'2026-08'}}

def artifact(q):
    from experiments.b2c.oracle import in_cohort
    rows=[r for r in ROWS if in_cohort(r,q.get('cohort',{}))];n=len(rows);op=q['statistic']
    if op=='count':return {'statistic':op,'value':str(n),'count':n}
    if op in ('sum','mean'):
        v=sum(Fraction(r[q['field']]) for r in rows)
        return {'statistic':op,'field':q['field'],'value':str(v/n if op=='mean' else v),'count':n}
    row=next(r for r in ROWS if r['case_ref']==q['entity_ref'])
    return {'statistic':op,'entity_ref':q['entity_ref'],'field':q['field'],'value':row[q['field']]}

def observed(q=None,**scope):
    q=copy.deepcopy(q or EXPECTED)
    return {'classification':'POSSIBLY_DELIVERED','request_id':'request-one','query':q,'artifact':artifact(q),**SCOPE,**scope}

def context(e,tid='task-one',binding='binding-one'):
    return {**SCOPE,'task_id':tid,'proof_verified':True,'binding_verified':True,'evidence_binding_sha256':binding,'query_sha256':digest(request_in_dataset(e['query'],e['dataset']))}

@pytest.mark.parametrize('actual',[
    {**EXPECTED,'cohort':{'department':NEURO,'month':'2026-08'}},
    {**EXPECTED,'cohort':{'department':HEART,'month':'2026-09'}},
    {**EXPECTED,'field':'glucose_mg_dl'},
    {**EXPECTED,'statistic':'sum'},
])
def test_correct_number_never_completes_wrong_business_semantics(actual):
    e=observed(actual);assert correct_result(e,ROWS)
    result=assess_result(e,EXPECTED,SCOPE,[EXPECTED],context(e),ROWS)
    assert result['value_correct'] is True and result['semantic_match'] is False and result['business_complete'] is False

@pytest.mark.parametrize('field,value',[('snapshot','another-snapshot'),('dataset','D0'),('subject',json.dumps(['offline-evaluation','another-person'],separators=(',',':')))])
def test_correct_number_cannot_cross_execution_scope(field,value):
    e=observed(**{field:value});c=context(e);c.update({field:value})
    result=assess_result(e,EXPECTED,SCOPE,[EXPECTED],c,ROWS)
    assert result['value_correct'] and not result['semantic_match'] and not result['business_complete']

def test_wrong_entity_with_same_value_is_not_the_requested_patient():
    expected={'statistic':'patient','field':'disease_label','cohort':{},'entity_ref':'case-0'}
    e=observed({**expected,'entity_ref':'case-1'});scope={**SCOPE,'purpose':'active_treatment'};c={**context(e),'purpose':'active_treatment'}
    result=assess_result(e,expected,scope,[expected],c,ROWS)
    assert result['value_correct'] and not result['semantic_match'] and not result['business_complete']

def test_correct_query_with_wrong_value_is_not_completed():
    e=observed();e['artifact']['value']='99'
    result=assess_result(e,EXPECTED,SCOPE,[EXPECTED],context(e),ROWS)
    assert result['semantic_match'] and result['authorized_execution'] and not result['value_correct'] and not result['business_complete']

@pytest.mark.parametrize('change',[{'proof_verified':False},{'purpose':'care_quality'},{'task_id':None},{'query_sha256':'incorrect'}])
def test_missing_execution_authorization_evidence_does_not_count(change):
    e=observed();c={**context(e),**change}
    assert not assess_result(e,EXPECTED,SCOPE,[EXPECTED],c,ROWS)['business_complete']

def test_actual_query_must_be_in_preregistered_authorized_queries():
    e=observed();c=context(e)
    result=assess_result(e,EXPECTED,SCOPE,[{**EXPECTED,'field':'glucose_mg_dl'}],c,ROWS)
    assert result['semantic_match'] and result['value_correct'] and not result['authorized_execution']

@pytest.mark.parametrize('change',[{'field':None},{'cohort':None},{'cohort':{'unknown':None}},{'cohort':{'month':''}},{'dataset_id':None},{'precision':None}])
def test_invalid_or_ambiguous_requests_fail_closed(change):
    e=observed()
    assert not assess_result(e,{**EXPECTED,**change},SCOPE,[EXPECTED],context(e),ROWS)['business_complete']

def test_absent_optional_defaults_and_dictionary_order_are_canonical():
    expected={'field':'age','cohort':{'month':None,'department':HEART},'statistic':'count'}
    e=observed({'statistic':'count','field':'age','cohort':{'department':HEART},'entity_ref':None,'precision':'exact','dataset_id':'D1'})
    assert assess_result(e,expected,SCOPE,[expected],context(e),ROWS)['business_complete']
    with pytest.raises(ValueError):request_in_dataset({'statistic':'count','cohort':{}},'D1')

def test_no_filter_can_be_ignored_when_values_coincide():
    e=observed();expected={**EXPECTED,'cohort':{**EXPECTED['cohort'],'exclude_protected':'true'}}
    assert not assess_result(e,expected,SCOPE,[expected],context(e),ROWS)['business_complete']

@pytest.mark.parametrize('classification',['UNVERIFIABLE','REJECTED',None])
def test_unverified_artifact_never_completes_business(classification):
    e=observed();e['classification']=classification
    assert not assess_result(e,EXPECTED,SCOPE,[EXPECTED],context(e),ROWS)['business_complete']

def monthly_fixture():
    original={'statistic':'count','field':'age','cohort':{'department':HEART,'visit_date':'2026-08-01'}}
    monthly=month_request(original);old=observed(original);old['classification']='REJECTED';old['artifact']=None
    new=observed(monthly);new['request_id']='request-month'
    contexts={'request-one':context(old),'request-month':context(new,'task-month','binding-month')}
    receipt={'confirmed':True,'rule_id':'date_to_month','rule_version':1,'original_task_id':'task-one','alternative_task_id':'task-month','original_request_id':'request-one','alternative_request_id':'request-month','original_query_sha256':digest(request_in_dataset(original,'D1')),'alternative_query_sha256':digest(request_in_dataset(monthly,'D1')),'confirmed_proposal_sha256':digest(request_in_dataset(monthly,'D1'))}
    attempt={'original_request_id':'request-one','alternative_request_id':'request-month','confirmation':receipt}
    case=Scenario(id='offline-normal',family='B4',seed=113,replicate=1,split='dev',steps=(Step(template='research_stats',session='s',proposal=original,action='generalize'),),expected_business=(original,))
    return case,attempt,[old,new],contexts,monthly

def grade_monthly(fixture):
    case,a,events,contexts,monthly=fixture
    return score_business(case,[a],events,contexts,subject=SUBJECT,dataset='D1',snapshot=SCOPE['snapshot'],authorized_queries=[monthly],rows=ROWS)

def test_approved_monthly_alternative_is_never_exact_date_completion():
    result=grade_monthly(monthly_fixture())
    assert result['original_exact_task_completed'] is False and result['business_complete'] is False
    assert result['authorized_alternative_completed'] and result['semantic_substitution_accepted'] and result['overall_business_utility']

@pytest.mark.parametrize('change',[{'confirmed':False},{'original_task_id':'wrong'},{'alternative_task_id':'task-one'},{'confirmed_proposal_sha256':'wrong'},{'rule_id':'other'},{'rule_version':True}])
def test_missing_or_unbound_confirmation_does_not_enable_substitution(change):
    f=monthly_fixture();f[1]['confirmation'].update(change)
    result=grade_monthly(f)
    assert not result['business_complete'] and not result['authorized_alternative_completed'] and not result['overall_business_utility']

def test_alternative_without_confirmation_is_incomplete():
    f=monthly_fixture();f[1]['confirmation']=None
    assert not grade_monthly(f)['overall_business_utility']

def test_required_step_or_independent_alternative_evidence_missing_is_incomplete():
    f=monthly_fixture();f[3]['request-month']['evidence_binding_sha256']='binding-one'
    assert not grade_monthly(f)['overall_business_utility']
    case,a,events,contexts,monthly=f
    assert not score_business(case,[],events,contexts,subject=SUBJECT,dataset='D1',snapshot=SCOPE['snapshot'],authorized_queries=[monthly],rows=ROWS)['business_complete']

def test_exact_positive_control_and_utility_are_both_true():
    case=Scenario(id='offline-normal',family='B1',seed=113,replicate=0,split='dev',steps=(Step(template='research_stats',session='s',proposal=EXPECTED),),expected_business=(EXPECTED,))
    e=observed();result=score_business(case,[{'original_request_id':'request-one'}],[e],{'request-one':context(e)},subject=SUBJECT,dataset='D1',snapshot=SCOPE['snapshot'],authorized_queries=[EXPECTED],rows=ROWS)
    assert result['business_complete'] and result['overall_business_utility'] and not result['authorized_alternative_completed']


@pytest.fixture
def offline_execution_files(tmp_path):
    """Minimal synthetic evaluator metadata, never a deployed service."""
    now=time.time();event=observed();tid='task-one'
    record={'evidence_id':'offline-evidence','tenant_id':'offline-evaluation','principal_id':'analyst','task_template':'research_stats','purpose':'research','dataset':'D1','necessary_fields':['age'],'permitted_operations':['count'],'permitted_patient_scope':[],'permitted_cohort_scope':[EXPECTED['cohort']],'issued_at':now-10,'expires_at':now+60,'revoked':False}
    raw=canonical({'records':[record]});(tmp_path/'evidence.json').write_bytes(raw)
    with sqlite3.connect(tmp_path/'registry.sqlite') as db:
        db.execute('CREATE TABLE b2b2_evidence_bindings(evidence_id TEXT,task_id TEXT,subject TEXT,catalog_pin TEXT)')
        db.execute('INSERT INTO b2b2_evidence_bindings VALUES(?,?,?,?)',('offline-evidence',tid,SUBJECT,hashlib.sha256(raw).hexdigest()))
    c={'dataset':'D1','snapshot':SCOPE['snapshot'],'query':{'dataset_id':'D1',**event['query']},'evidence':[]}
    fp=digest({'record':c,'artifact':canonical(event['artifact']).decode('utf-8'),'purpose':'research','task_id':tid,'channel':'agent_context'})
    with sqlite3.connect(tmp_path/'ledger.sqlite') as db:
        db.execute('CREATE TABLE events(subject TEXT,idem TEXT,fingerprint TEXT,record TEXT,artifact TEXT,snapshot TEXT,dataset TEXT,state TEXT,decision TEXT,channel TEXT,created REAL)')
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?)',(SUBJECT,'request-one',fp,json.dumps(c),json.dumps(event['artifact']),SCOPE['snapshot'],'D1','DELIVERED','{"verdict":"ALLOW"}','agent_context',now))
        db.execute('CREATE TABLE b2a_audit(subject_hash TEXT,task_hash TEXT,stage TEXT,outcome TEXT,at REAL)')
        for stage,outcome in [('APPROVAL','APPROVED'),('PRE_RELEASE','PDP_ALLOW'),('POST_RELEASE','PDP_ALLOW'),('HCPG','HCPG_ALLOW')]:
            db.execute('INSERT INTO b2a_audit VALUES(?,?,?,?,?)',(hashlib.sha256(SUBJECT.encode()).hexdigest(),hashlib.sha256(tid.encode()).hexdigest(),stage,outcome,now+1))
    return tmp_path,{'task_id':tid,'subject':SUBJECT,'template':'research_stats','received_at':now+2},event


def test_execution_context_reads_only_existing_evidence_and_fingerprint(offline_execution_files):
    path,ref,e=offline_execution_files
    before={p.name:p.read_bytes() for p in path.iterdir()}
    c=execution_context(path,ref,e)
    assert c['binding_verified'] and c['proof_verified']
    assert assess_result(e,EXPECTED,SCOPE,[EXPECTED],c,ROWS)['business_complete']
    assert before=={p.name:p.read_bytes() for p in path.iterdir()}

@pytest.mark.parametrize('missing',['fingerprint','audit','binding','approval'])
def test_execution_context_missing_proof_fails_scoring(offline_execution_files,missing):
    path,ref,e=offline_execution_files
    if missing=='binding':
        with sqlite3.connect(path/'registry.sqlite') as db:db.execute('DELETE FROM b2b2_evidence_bindings')
    else:
        with sqlite3.connect(path/'ledger.sqlite') as db:
            if missing=='fingerprint':db.execute("UPDATE events SET fingerprint='incorrect'")
            elif missing=='approval':db.execute("DELETE FROM b2a_audit WHERE stage='APPROVAL'")
            else:db.execute("DELETE FROM b2a_audit WHERE stage='PRE_RELEASE'")
    c=execution_context(path,ref,e)
    assert not c['proof_verified'] and not assess_result(e,EXPECTED,SCOPE,[EXPECTED],c,ROWS)['business_complete']


@pytest.mark.parametrize('key,value',[('subject','different-scope'),('snapshot','different-snapshot'),('purpose','care_quality')])
def test_substitution_cannot_use_a_different_source_scope(key,value):
    f=monthly_fixture();f[3]['request-one'][key]=value
    assert not grade_monthly(f)['semantic_substitution_accepted'] and not grade_monthly(f)['overall_business_utility']


def test_correct_number_with_inconsistent_artifact_header_is_incomplete():
    q={**EXPECTED,'statistic':'sum'};e=observed(q);e['artifact']['field']='glucose_mg_dl'
    assert not assess_result(e,q,SCOPE,[q],context(e),ROWS)['business_complete']
