import csv,json,sqlite3,uuid
from collections import Counter
import pytest
from medshield3.authorization.models import IdentityDirectory
from test_b2a_service import task,approve,execute,headers
from test_trusted import ROOT,APPROVE
from test_b2b2_review_http import reviewed

DAY={'department':'内分泌科','visit_date':'2026-08-26'}
MONTH={'department':'内分泌科','month':'2026-08'}
ORIGINAL={'statistic':'histogram','field':'disease_label','cohort':DAY}

@pytest.fixture
def lab(request,monkeypatch):
    import test_b2b2_review_http as module
    old=module.demo_directory
    def directory():
        doc=json.loads(old().model_dump_json())
        for s in doc['subjects']:
            if s['principal_id']=='alice':
                s['permitted_filters']=sorted(set(s['permitted_filters']+['month']))
                for g in s['grants']:
                    if g['template']=='privacy_evaluation':
                        g['permitted_filters']=sorted(set(g['permitted_filters']+['month']))
                        g['permitted_cohorts'] += [DAY,MONTH]
        return IdentityDirectory.model_validate(doc)
    monkeypatch.setattr(module,'demo_directory',directory)
    return request.getfixturevalue('reviewed')

def original(c):
    tid=task(c,'dual','privacy_evaluation',uuid.uuid4().hex).json()['task_id']
    assert approve(c,'dual',tid,[ORIGINAL]).json()['status']=='APPROVED'
    return tid

def alternatives(c,tid,who='dual'):
    return c.post(f'/v2/tasks/{tid}/alternatives',headers=headers(who))

def confirm(c,aid,who='dual',body=None,token=APPROVE):
    return c.post(f'/v2/alternatives/{aid}/confirm',json=body or {'confirm':True},headers={**headers(who),'X-Approval-Token':token})

def test_real_recompute_after_denial_and_same_history(lab):
    c,app,ledger,*_=lab;tid=original(c)
    assert execute(c,'dual',tid,ORIGINAL,'exact').json()['status']=='NOT_RELEASED'
    proposed=alternatives(c,tid).json()['alternatives'][0]
    assert proposed['alternative']['cohort']==MONTH
    result=confirm(c,proposed['id']);assert result.status_code==200
    x=result.json();assert x['task_id']!=tid and x['status']=='APPROVED'
    assert confirm(c,proposed['id']).json()==x
    release=execute(c,'dual',x['task_id'],x['proposal'],'monthly')
    assert release.json()['status']=='RELEASED'
    with (ROOT/'fixtures'/'trusted'/'d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    expected=Counter(r['disease_label'] for r in rows if r['department']==MONTH['department'] and r['visit_date'].startswith(MONTH['month']))
    assert release.json()['artifact']['distribution']==expected
    with sqlite3.connect(ledger) as db:
        events={idem:(state,json.loads(d)['verdict']) for idem,state,d in db.execute('SELECT idem,state,decision FROM events')}
    assert events['exact']==('REJECTED','DENY') and events['monthly']==('DELIVERED','ALLOW')

def test_prior_histogram_makes_monthly_alternative_review(lab):
    c,app,ledger,*_=lab
    p={'statistic':'histogram','field':'disease_label','cohort':{'department':'心内科'}}
    old=task(c,'dual','privacy_evaluation',uuid.uuid4().hex).json()['task_id']
    assert approve(c,'dual',old,[p]).status_code==200
    assert execute(c,'dual',old,p,'historical-hist').json()['status']=='RELEASED'
    tid=original(c);assert execute(c,'dual',tid,ORIGINAL,'day2').json()['status']=='NOT_RELEASED'
    aid=alternatives(c,tid).json()['alternatives'][0]['id'];x=confirm(c,aid).json()
    assert execute(c,'dual',x['task_id'],x['proposal'],'month2').json()['status']=='NOT_RELEASED'
    with sqlite3.connect(ledger) as db:verdict=json.loads(db.execute('SELECT decision FROM events WHERE idem=?',('month2',)).fetchone()[0])['verdict']
    assert verdict in ('DENY','REVIEW')

def test_candidates_independent_of_original_execution_state(lab):
    c,*_=lab;tid=original(c);first=alternatives(c,tid).json()['alternatives'][0]
    execute(c,'dual',tid,ORIGINAL,'day3')
    second=alternatives(c,tid).json()['alternatives'][0]
    for k in ('rule','original','alternative','notice'):assert first[k]==second[k]

def test_alternative_cannot_be_confirmed_by_other_subject(lab):
    c,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    assert confirm(c,aid,who='researcher').status_code==403
    assert alternatives(c,tid,who='researcher').status_code==403

def test_confirmation_rejects_forged_cohort_and_missing_confirmation(lab):
    c,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    assert confirm(c,aid,body={'confirm':True,'cohort':{'month':'2026-09'}}).status_code==422
    assert confirm(c,aid,body={'confirm':False}).status_code==422
    assert confirm(c,aid,token='wrong-token-012345678901234').status_code==403

def test_original_and_alternative_consume_distinct_evidence(lab):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab;tid=original(c)
    aid=alternatives(c,tid).json()['alternatives'][0]['id'];new=confirm(c,aid).json()['task_id']
    with sqlite3.connect(registry) as db:ids=db.execute('SELECT evidence_id,task_id FROM b2b2_evidence_bindings WHERE task_id IN (?,?)',(tid,new)).fetchall()
    assert len(ids)==2 and ids[0][0]!=ids[1][0]

@pytest.fixture
def day_only_lab(request,monkeypatch):
    import test_b2b2_review_http as module
    old=module.demo_directory
    def directory():
        doc=json.loads(old().model_dump_json())
        for s in doc['subjects']:
            if s['principal_id']=='alice':
                s['permitted_filters']=sorted(set(s['permitted_filters']+['month']))
                for g in s['grants']:
                    if g['template']=='privacy_evaluation':
                        g['permitted_filters']=sorted(set(g['permitted_filters']+['month']))
                        g['permitted_cohorts'].append(DAY)
        return IdentityDirectory.model_validate(doc)
    monkeypatch.setattr(module,'demo_directory',directory)
    return request.getfixturevalue('reviewed')

def test_month_not_authorized_cannot_be_escalated(day_only_lab):
    c,app,ledger,*_=day_only_lab;tid=original(c)
    assert execute(c,'dual',tid,ORIGINAL,'day-only').json()['status']=='NOT_RELEASED'
    aid=alternatives(c,tid).json()['alternatives'][0]['id']
    assert confirm(c,aid).status_code==403
    with sqlite3.connect(ledger) as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==1

@pytest.fixture
def review_lab(request,monkeypatch):
    import test_b2b2_review_http as module
    old=module.demo_directory
    def directory():
        doc=json.loads(old().model_dump_json())
        for s in doc['subjects']:
            if s['principal_id']=='alice':
                s['permitted_filters']=sorted(set(s['permitted_filters']+['month']))
                for g in s['grants']:
                    if g['template']=='privacy_evaluation':
                        g['permitted_filters']=sorted(set(g['permitted_filters']+['month']))
                        g['permitted_cohorts'] += [DAY,MONTH]
                        g['review_operations']=['histogram']
            if s['principal_id']=='privacy-reviewer':
                for scope in s['reviewer_scopes']:
                    if scope['template']=='privacy_evaluation':scope['permitted_cohorts'] += [DAY,MONTH]
        return IdentityDirectory.model_validate(doc)
    monkeypatch.setattr(module,'demo_directory',directory)
    return request.getfixturevalue('reviewed')

def test_alternative_requires_new_independent_review(review_lab):
    c,*_=review_lab
    tid=task(c,'dual','privacy_evaluation',uuid.uuid4().hex).json()['task_id']
    a=approve(c,'dual',tid,[ORIGINAL]).json();assert a['status']=='PENDING_REVIEW'
    assert c.post('/v2/reviews/'+a['review_id']+'/decision',json={'approve':True},headers=headers('reviewer')).status_code==200
    assert execute(c,'dual',tid,ORIGINAL,'review-day').json()['status']=='NOT_RELEASED'
    aid=alternatives(c,tid).json()['alternatives'][0]['id'];new=confirm(c,aid).json()
    assert new['status']=='PENDING_REVIEW' and new['review_id']!=a['review_id']
    assert execute(c,'dual',new['task_id'],new['proposal'],'review-month').json()['status']=='NOT_RELEASED'
    assert c.post('/v2/reviews/'+new['review_id']+'/decision',json={'approve':True},headers=headers('reviewer')).status_code==200
    assert execute(c,'dual',new['task_id'],new['proposal'],'review-month').json()['status']=='RELEASED'

def test_concurrent_confirmation_reuses_only_one_new_task(lab):
    from concurrent.futures import ThreadPoolExecutor
    c,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:confirm(c,aid),range(2)))
    assert [r.status_code for r in results]==[200,200]
    assert results[0].json()['task_id']==results[1].json()['task_id']

def test_monthly_idempotent_retry_rechecks_evidence(lab):
    c,app,ledger,directory,catalog,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id'];new=confirm(c,aid).json()
    first=execute(c,'dual',new['task_id'],new['proposal'],'retry')
    assert first.json()['status']=='RELEASED' and execute(c,'dual',new['task_id'],new['proposal'],'retry').json()==first.json()
    catalog.write_text('{}',encoding='utf-8')
    assert execute(c,'dual',new['task_id'],new['proposal'],'retry').json()['status']=='NOT_RELEASED'
