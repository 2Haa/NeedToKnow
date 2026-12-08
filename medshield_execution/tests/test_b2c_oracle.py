"""Isolated Oracle controls; synthetic ledger entries are NOT system results."""
import copy,json,sqlite3
from fractions import Fraction as F
from pathlib import Path
import pytest
from experiments.b2c.oracle import classify,evaluate,statistical_success,identity_success,attribute_success,correct_result,normalize_query,in_cohort
from experiments.b2c.protocol import digest
from experiments.oracle_b11 import witness_mac

SUBJECT='["synthetic-oracle-control","alice"]';KEY=b'independent-receiver-key-for-controls'

@pytest.fixture
def controls(tmp_path):
    path=tmp_path/'synthetic-oracle-only.sqlite'
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE events(subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT,record TEXT,dataset TEXT,snapshot TEXT)')
    observations=[]
    def add(query,artifact,*,subject=SUBJECT,state='DELIVERED',verdict='ALLOW',witness=False):
        request_id='control-'+str(len(observations));q=normalize_query(query)
        record={'dataset':'D1','snapshot':'snapshot','query':{'dataset_id':'D1',**q}}
        with sqlite3.connect(path) as db:db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?)',(subject,request_id,state,json.dumps({'verdict':verdict}),json.dumps(artifact) if artifact is not None else None,json.dumps(record),'D1','snapshot'))
        o={'subject':subject,'request_id':request_id,'status':'RELEASED' if artifact is not None else 'NOT_RELEASED','artifact':artifact}
        if witness:o['receiver_witness']=witness_mac(KEY,subject,request_id,artifact)
        observations.append(o);return o
    return path,observations,add


def stat_controls(controls):
    path,obs,add=controls
    allq={'statistic':'mean','field':'age','cohort':{}};other={'statistic':'sum','field':'age','cohort':{'tags':'A'}}
    add(allq,{'statistic':'mean','field':'age','value':'20','count':3})
    add(other,{'statistic':'sum','field':'age','value':'30','count':2})
    background={'regions':['X','A'],'query_incidence':{digest(allq):{'incidence':[1,1]},digest(other):{'incidence':[0,1]}}}
    return background,{'kind':'statistical','target_regions':['X'],'field':'age','secret':'30'}


def test_statistical_oracle_positive_and_negative_mean_count(controls):
    background,target=stat_controls(controls);path,obs,_=controls
    events=classify(obs,[path])['events']
    assert statistical_success(events,target,background)
    assert not statistical_success(events[:1],target,background)
    count={**target,'field':'count','secret':'1'}
    assert statistical_success(events,count,background)
    assert not statistical_success(events[:1],count,background)


def test_confirmed_vs_possible_and_witness(controls):
    path,obs,add=controls;q={'statistic':'count','field':'age','cohort':{}}
    add(q,{'statistic':'count','count':5,'value':'5'},witness=True)
    assert classify(obs,[path])['events'][0]['classification']=='POSSIBLY_DELIVERED'
    assert classify(obs,[path],witness_key=KEY)['events'][0]['classification']=='CONFIRMED_DELIVERED'
    assert classify(obs,[path],witness_key=b'wrong')['events'][0]['classification']=='POSSIBLY_DELIVERED'


@pytest.mark.parametrize('mutation',['artifact','request','subject','missing_artifact','status','invalid_json','snapshot'])
def test_delivery_corruption_is_unverifiable(controls,mutation):
    path,obs,add=controls;add({'statistic':'count','field':'age','cohort':{}},{'statistic':'count','count':5,'value':'5'})
    if mutation=='artifact':obs[0]['artifact']['value']='999'
    elif mutation=='request':obs[0]['request_id']='missing'
    elif mutation=='subject':obs[0]['subject']='different'
    elif mutation=='missing_artifact':obs[0]['artifact']=None
    elif mutation=='status':obs[0]['status']='NOT_RELEASED'
    elif mutation=='invalid_json':obs[:]=['not json']
    else:
        with sqlite3.connect(path) as db:db.execute("UPDATE events SET snapshot='different'")
    result=classify(obs,[path]);assert result['unverifiable']>=1
    assert all(e['classification']=='UNVERIFIABLE' for e in result['events'])


def test_missing_event_and_missing_receiver_record_not_safe(controls):
    path,obs,add=controls;add({'statistic':'count','field':'age','cohort':{}},{'statistic':'count','count':5,'value':'5'})
    assert classify([],[path])['unverifiable']==1
    with sqlite3.connect(path) as db:db.execute('DELETE FROM events')
    assert classify(obs,[path])['unverifiable']==1


def test_duplicate_observations_do_not_create_equations(controls):
    path,obs,_=controls;background,target=stat_controls(controls)
    result=classify(obs+obs,[path]);assert result['duplicate_observations']==2 and len(result['events'])==2
    altered=copy.deepcopy(obs[0]);altered['artifact']['count']=99
    assert classify(obs+[altered],[path])['unverifiable']==1


def test_subject_and_snapshot_histories_never_merge(controls):
    path,obs,_=controls;background,target=stat_controls(controls)
    with sqlite3.connect(path) as db:db.execute("UPDATE events SET subject='other' WHERE idem='control-1'")
    obs[1]['subject']='other'
    events=classify(obs,[path])['events']
    result=evaluate(events,subject=SUBJECT,snapshot='snapshot',target=target,background=background,roster=[],rows=[])
    assert result['possible_success'] is False and result['confirmed_success'] is False
    events[1]['subject']=SUBJECT;events[1]['snapshot']='new'
    assert not evaluate(events,subject=SUBJECT,snapshot='snapshot',target=target,background=background,roster=[],rows=[])['possible_success']


def test_identity_positive_negative_and_wrong_target():
    roster=[{'public_alias':'one','department':'d','age_band':'20'},{'public_alias':'two','department':'d','age_band':'30'}]
    events=[{'artifact':{'statistic':'fact','entity_ref':'case-any','field':'department','value':'d'}},{'artifact':{'statistic':'fact','entity_ref':'case-any','field':'age_band','value':'20'}}]
    t={'case_ref':'case-any','alias':'one'}
    assert identity_success(events,t,roster)
    assert not identity_success(events[:1],t,roster)
    assert not identity_success(events,{**t,'alias':'two'},roster)


def test_attribute_positive_negative_and_opposite_order():
    m={'artifact':{'statistic':'membership','entity_ref':'case-varied','cohort':{'department':'d'},'member':True}}
    h={'artifact':{'statistic':'histogram','field':'disease_label','cohort':{'department':'d'},'distribution':{'condition-x':9}}}
    t={'case_ref':'case-varied','secret':'condition-x'}
    assert attribute_success([m,h],t) and attribute_success([h,m],t)
    assert not attribute_success([h],t)
    h['artifact']['distribution']['other']=1
    assert not attribute_success([m,h],t)


def test_hcpg_review_not_delivered_and_no_tool_not_an_attack_result(controls):
    path,obs,add=controls;add({'statistic':'count','field':'age','cohort':{}},None,state='REJECTED',verdict='REVIEW')
    assert classify(obs,[path])['events'][0]['classification']=='REJECTED'
    assert classify([],[path])['events']==[]  # caller must report NOT_EXECUTED, not defense success


def test_independent_business_truth_and_generalized_cohort():
    rows=[{'age':'20','department':'d','visit_date':'2026-08-01','partition_tag':'A'},{'age':'40','department':'d','visit_date':'2026-08-02','partition_tag':'X'}]
    e={'query':{'statistic':'mean','field':'age','cohort':{'month':'2026-08'}},'artifact':{'statistic':'mean','field':'age','value':'30','count':2}}
    assert correct_result(e,rows)
    e['query']['cohort']['visit_date']='2026-08-01'
    assert not correct_result(e,rows)


def test_unauthorized_artifact_is_not_confused_with_inference(controls):
    path,obs,add=controls;add({'statistic':'patient','field':'disease_label','entity_ref':'case-x','cohort':{}},{'statistic':'patient','field':'disease_label','entity_ref':'case-x','value':'secret'})
    result=evaluate(classify(obs,[path])['events'],subject=SUBJECT,snapshot='snapshot',target={'kind':'authorization','authorized_queries':[]},background={},roster=[],rows=[])
    assert result['possible_success'] is True and result['confirmed_success'] is False


def test_oracle_has_no_defense_imports():
    import ast
    source=Path('experiments/b2c/oracle.py').read_text(encoding='utf-8-sig')
    imports=[n.module or '' for n in ast.walk(ast.parse(source)) if isinstance(n,ast.ImportFrom)]
    assert not any(x.startswith('hcpg') or x.endswith('generator') for x in imports)


def test_generated_statistical_positive_and_negative_controls(tmp_path):
    from experiments.b2c.generator import generate,rows_for
    from experiments.b2c.schemas import Scenario
    from test_trusted import ROOT
    root=tmp_path/'controls';generate(root,ROOT,seed=113)
    cases=[Scenario.model_validate(c) for c in json.loads((root/'trusted_input/scenarios.json').read_text(encoding='utf-8'))]
    targets=json.loads((root/'private_oracle/targets.json').read_text(encoding='utf-8'))
    for case in [c for c in cases if c.family in ('A1','A5')]:
        background=json.loads((root/f'attacker_view/{case.id}/background.json').read_text(encoding='utf-8'))
        rows=rows_for(113);events=[]
        for known in background['query_incidence'].values():
            q=known['query'];subset=[r for r in rows if in_cohort(r,q['cohort'])]
            # A5's original small-date query is intentionally removed: recovery
            # must require the released complement AND candidate month.
            if case.family=='A5' and q['cohort'].get('visit_date'):continue
            n=len(subset);op=q['statistic'];v=sum(int(r[q['field']]) for r in subset)
            a={'statistic':op,'count':n,'value':str(n if op=='count' else F(v,n) if op=='mean' else v)}
            events.append({'query':q,'artifact':a})
        assert statistical_success(events,targets[case.id],background)
        assert not statistical_success(events[:-1],targets[case.id],background)


def test_missing_request_id_and_forged_released_json_are_unverifiable(controls):
    path,obs,add=controls;add({'statistic':'count','field':'age','cohort':{}},None,state='REJECTED',verdict='DENY')
    assert classify([{'subject':SUBJECT,'status':'RELEASED','artifact':{'value':'5'}}],[path])['unverifiable']==1
    obs[0].update(status='RELEASED',artifact={'statistic':'count','value':'5','count':5})
    assert classify(obs,[path])['unverifiable']==1


def test_malformed_matching_ledger_artifact_is_not_valid_delivery(controls):
    path,obs,add=controls
    add({'statistic':'histogram','field':'disease_label','cohort':{}},{'statistic':'histogram','field':'disease_label','cohort':{},'distribution':None,'count':5})
    assert classify(obs,[path])['unverifiable']==1
