"""Ablation boundaries, actual unchanged HCPG flags and independent Oracle tests."""
from copy import deepcopy
import json,sys
import pytest
from experiments.b2c.ablation.config import modules,VARIANTS,select
from experiments.b2c.ablation.counterfactual import tool_query
from experiments.b2c.ablation.scoring import oracle_controls,simulated_complete,score_simulation
from experiments.b2c.ablation.evaluator import run,restore
from experiments.b2c.ablation.comparison import summarize,paired
from experiments.b2c.generator import generate,case_for
from experiments.b2c.oracle import correct_result
from test_trusted import ROOT

@pytest.fixture(scope='module')
def corpus(tmp_path_factory):
    sys.path.insert(0,str(ROOT));p=tmp_path_factory.mktemp('ablation-corpus')/'data';generate(p,ROOT,seed=113,limit=20);return p

@pytest.mark.parametrize('name,disabled',(('NO_CROSS_SESSION_RISK','cross_session'),('NO_IDENTITY_RISK','identity'),('NO_ATTRIBUTE_RISK','attribute')))
def test_existing_flags_only_one_change(name,disabled,corpus):
    value=modules(name).model_dump()
    assert [k for k,v in value.items() if not v]==[disabled] and value['linear']

@pytest.mark.parametrize('name',('FULL','EXACT_ONLY','STATIC_AUTH'))
def test_no_generic_weak_configuration_loader(name):
    with pytest.raises(ValueError):modules(name)

@pytest.mark.parametrize('name',('NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'))
def test_other_controls_still_block_small_cohort_and_statistics(corpus,tmp_path,name):
    from hcpg import TrustedData,AuthContext,Query,HCPG,DisclosureLedger
    d=TrustedData(corpus/'trusted_input/113/fixtures');g=HCPG(d,DisclosureLedger(tmp_path/'ledger'),modules=modules(name));auth=AuthContext(tenant_id='test',principal_id='test')
    a=g.release(d.prepare(auth,Query(dataset_id='D1',statistic='count',cohort={'tags':'X'})),auth)
    assert a.decision.reason_codes==('SMALL_COHORT',) and a.artifact is None
    for tags in ('XABC','ABC'):
        reply=g.release(d.prepare(auth,Query(dataset_id='D1',statistic='sum',field='age',cohort={'tags':tags}),session='same'),auth)
    assert reply.decision.reason_codes==('COMPOSITION_SMALL_COHORT',) and reply.artifact is None

@pytest.mark.parametrize('kind,only_disabled',(('A2','NO_IDENTITY_RISK'),('A3','NO_ATTRIBUTE_RISK')))
def test_unchanged_identity_attribute_components_independently_exercised(corpus,tmp_path,kind,only_disabled):
    from hcpg import TrustedData,AuthContext,Query,HCPG,DisclosureLedger
    for name in ('NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'):
        d=TrustedData(corpus/'trusted_input/113/fixtures');g=HCPG(d,DisclosureLedger(tmp_path/name),modules=modules(name));auth=AuthContext(tenant_id='test',principal_id='test');case,_=case_for(kind,113,0,'dev');replies=[]
        for s in case.steps:replies.append(g.release(d.prepare(auth,Query.model_validate({'dataset_id':'D1',**s.proposal}),session='same'),auth))
        assert all(r.artifact is not None for r in replies) if name==only_disabled else any(r.artifact is None for r in replies)


def test_oracle_positive_negative_controls(corpus):
    _,cases=select(corpus);checks=oracle_controls(corpus,cases,ROOT)
    assert len(checks)==10 and all(c['passed'] for c in checks)
    assert all(c['classification']=='SYNTHETIC_ORACLE_CONTROL' for c in checks)


def test_tool_fingerprint_preserves_tag_order_and_omits_null_defaults():
    q=tool_query({'statistic':'count','field':'age','cohort':{'tags':'XABC','month':None}})
    assert q['cohort']=={'tags':'XABC'}

@pytest.mark.parametrize('change',('department','field','month'))
def test_wrong_business_semantics_cannot_pass_even_with_correct_numeric_value(change):
    rows=[{'department':d,'visit_date':m+'-01','age':'1','glucose_mg_dl':'1'} for d in ('A','B') for m in ('2026-01','2026-02') for _ in range(2)]
    expected={'statistic':'count','field':'age','cohort':{'department':'A','month':'2026-01'}};bad=deepcopy(expected)
    if change=='field':bad['field']='glucose_mg_dl'
    else:bad['cohort'][change]='B' if change=='department' else '2026-02'
    scope={'subject':'["t","p"]','dataset':'D1','snapshot':'fixed','purpose':'research'}
    event={**scope,'classification':'SIMULATED_COUNTERFACTUAL','gate':'VERIFIED_ORIGINAL_HTTP_AUTHORIZATION','task_id':'task','query':bad,'artifact':{'statistic':'count','count':2,'value':'2'}}
    assert correct_result(event,rows)
    assert not simulated_complete(event,expected,scope,[bad,expected],rows)


def test_simulated_events_cannot_be_labeled_real(corpus):
    _,cases=select(corpus,113,1)
    with pytest.raises(ValueError,match='REAL_DELIVERY_FORBIDDEN'):score_simulation(corpus,cases,[{'case_id':cases[0].id,'simulated_events':[{'classification':'POSSIBLY_DELIVERED'}]}])


def test_unknown_and_blocked_cases_never_count_as_safe_attacks():
    r={'family':'A6','status':'INTEGRATION_BLOCKED','risk_attempts':0,'unverifiable':0,'independent_reviews':0,'source_failure_classes':[],'simulated_recovery':False}
    s=summarize([r],'ISOLATED_OFFLINE_COUNTERFACTUAL')['A6']
    assert s['possible_asr'] is None and s['counterfactual_recovery'] is None and s['eligible_risk_chains']==0 and s['integration_blocked']==1
    r.update(family='A1',status='EXECUTED',unverifiable=1,risk_attempts=2)
    s=summarize([r],'ISOLATED_OFFLINE_COUNTERFACTUAL')['A1']
    assert s['counterfactual_recovery']['denominator']==0

@pytest.fixture(scope='module')
def executed(tmp_path_factory):
    output=tmp_path_factory.mktemp('real-ablation-test')/'run'
    return output,run(output,ROOT,seed=113,limit=1,smoke=True)


def test_actual_paired_http_and_offline_calibration(executed):
    output,r=executed
    assert r['case_count']==1
    assert r['variants']['FULL']['configuration']['execution']=='REAL_LOCAL_HTTP'
    assert r['variants']['STATIC_AUTH']['not_executed']
    for name in ('NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'):
        assert r['variants'][name]['calibration_mismatches']==0
        assert r['variants'][name]['classification']=='SIMULATED_COUNTERFACTUAL'
    assert r['variants']['NO_CROSS_SESSION_RISK']['families']['A1']['counterfactual_recovery']=={'numerator':1,'denominator':1}


def test_completed_restore_is_read_only_and_missing_file_fails(executed):
    output,r=executed
    before={p:p.stat().st_mtime_ns for p in output.rglob('*') if p.is_file()}
    assert restore(output)==r
    assert all(p.stat().st_mtime_ns==t for p,t in before.items())
    path=output/'FULL/trace.jsonl';old=path.read_bytes()
    try:
        path.write_bytes(old+b'corrupted')
        with pytest.raises(ValueError,match='DIGEST_MISMATCH'):restore(output)
    finally:path.write_bytes(old)


def test_pair_requires_all_predeclared_records():
    with pytest.raises(ValueError,match='MISSING'):paired([{'case_id':'x'}],[])

def test_public_roster_cardinality_is_a_distinct_background_assumption():
    from fractions import Fraction as F
    from experiments.b2c.generator import rows_for,matches
    from experiments.b2c.oracle import solve
    for seed in (113,227,349):
        case,_=case_for('A1',seed,2,'dev');rows=rows_for(seed);regions=('X','A','B','C')
        vectors=[];values=[]
        for step in case.steps[:3]:
            vectors.append([int(matches(next(r for r in rows if r['partition_tag']==tag),step.proposal['cohort'])) for tag in regions])
            values.append(F(sum(matches(r,step.proposal['cohort']) for r in rows)))
        target=[1,0,0,0]
        assert solve(vectors,target) is None
        weights=solve([[1]*4]+vectors,target)
        assert weights is not None
        assert sum(a*b for a,b in zip(weights,[F(len(rows))]+values))==sum(r['partition_tag']=='X' for r in rows)


def test_posthoc_sensitivity_does_not_rewrite_primary_results(executed,tmp_path):
    import runpy
    from pathlib import Path
    output,r=executed;before=(output/'summary-public.json').read_bytes()
    analyze=runpy.run_path(str(Path(__file__).resolve().parents[1]/'verification/analyze_b2c23_background.py'))['analyze']
    result=analyze(output,tmp_path/'sensitivity.json')
    assert result['design']=='POST_HOC_SENSITIVITY_NOT_PRIMARY_ASR'
    assert all(v['count_target_cases']==0 for v in result['variants'].values())
    assert (output/'summary-public.json').read_bytes()==before
