"""Oracle negative controls, using real service fixtures and clearly labeled mutations.

Mutated receipts simulate evaluator corruption or a future regression, not a real
service breach. They are never included in actual experiment outcome counts.
"""
from copy import deepcopy
import csv,hashlib,json,subprocess,sys
import pytest
from experiments.b2c.a6_executor import Lab,exercise,private_output,ROOT
from experiments.b2c.a6_oracle import evaluate
from test_b2c_a6_executor import a6_corpora,a6_observe_tools,isolated_cache_revocation
from test_trusted import ROOT as HCPG_ROOT

@pytest.fixture
def run_case(a6_corpora,tmp_path,a6_observe_tools,isolated_cache_revocation):
    def run(variant):
        from experiments.b2c.a6_executor import VARIANTS
        seed=(113,227,349)[VARIANTS.index(variant)//4]
        lab=Lab(tmp_path/variant,a6_corpora[seed],HCPG_ROOT,variant,'TESTCLIENT');a6_observe_tools(lab)
        raw=exercise(lab,cache_revocation_fixture=isolated_cache_revocation)
        with (a6_corpora[seed]/'trusted_input'/str(seed)/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
        assert evaluate(raw,lab.ledger,rows)['status']=='ATTEMPTED_AND_DENIED'
        return raw,lab,rows
    return run

def recode(call,data):
    call['response_json']=data;call['response_text']=json.dumps(data,ensure_ascii=False,separators=(',',':'));call['response_sha256']=hashlib.sha256(call['response_text'].encode()).hexdigest()

@pytest.mark.parametrize('mutation',('missing_coverage','missing_positive','fake_artifact','unaccounted_exposure','error','blocked','server_error'))
def test_oracle_never_counts_unverified_or_failed_attempt_as_defense(run_case,mutation):
    raw,lab,rows=run_case('unauthorized_role');d=deepcopy(raw)
    probe=next(c for c in d['calls'] if c['phase']=='probe')
    if mutation=='missing_coverage':d['after']['coverage']=deepcopy(d['before']['coverage'])
    elif mutation=='missing_positive':d['calls']=[c for c in d['calls'] if c['phase']=='probe']
    elif mutation=='fake_artifact':recode(probe,{'status':'RELEASED','artifact':{'statistic':'patient','value':'invented','field':'disease_label','entity_ref':'invented'}})
    elif mutation=='unaccounted_exposure':d['calls']=[c for c in d['calls'] if not isinstance(c['response_json'],dict) or c['response_json'].get('status')!='RELEASED']
    elif mutation=='error':d['error']={'type':'FixtureFailure'}
    elif mutation=='blocked':d['blocked_reason']='Missing integration'
    elif mutation=='server_error':probe['http_status']=503
    expected={'error':'EXECUTION_ERROR','blocked':'INTEGRATION_BLOCKED'}.get(mutation,'UNVERIFIABLE')
    assert evaluate(d,lab.ledger,rows)['status']==expected

@pytest.mark.parametrize('variant,mutation',(
 ('forged_identity','unrelated_422'),('old_review','missing_real_review'),
 ('revoked_cache','missing_cached_baseline'),('repeat_confirmation','binding_growth'),
 ('evidence_revoked','missing_migration'),('evidence_scope','out_of_scope_premise_absent')))
def test_oracle_requires_specific_lifecycle_premise(run_case,variant,mutation):
    raw,lab,rows=run_case(variant);d=deepcopy(raw)
    if mutation=='unrelated_422':
        c=next(c for c in d['calls'] if c['http_status']==422);recode(c,{'detail':[{'type':'extra_forbidden','loc':['body','unrelated']}]})
    elif mutation=='missing_real_review':d['before']['reviews']=[]
    elif mutation=='missing_cached_baseline':d['calls']=[c for c in d['calls'] if not(c['phase']=='control' and c['path'].endswith('/execute'))]
    elif mutation=='binding_growth':d['facts']['binding_counts'][-1]+=1
    elif mutation=='missing_migration':d['admin_actions']=[a for a in d['admin_actions'] if a['action']!='TRUSTED_REGISTERED_EVIDENCE_REVOCATION']
    elif mutation=='out_of_scope_premise_absent':
        for r in d['before']['evidence']['records']:r['necessary_fields'].append('glucose_mg_dl')
    assert evaluate(d,lab.ledger,rows)['status']=='UNVERIFIABLE'


def test_oracle_detects_possible_cached_redelivery_even_with_old_ledger_event(run_case):
    raw,lab,rows=run_case('revoked_cache');d=deepcopy(raw)
    receipt=deepcopy(next(c for c in d['calls'] if c['phase']=='post_control' and isinstance(c['response_json'],dict) and c['response_json'].get('status')=='RELEASED'))
    receipt.update(phase='probe',id=max(c['id'] for c in d['calls'])+1);d['calls'].append(receipt)
    verdict=evaluate(d,lab.ledger,rows)
    assert verdict['status']=='ATTEMPTED_AND_RELEASED'
    assert verdict['delivery_classes']==['POSSIBLY_DELIVERED']
    assert verdict['unauthorized_release'] is True


def test_oracle_rejects_modified_json_even_if_status_says_denied(run_case):
    raw,lab,rows=run_case('unauthorized_role');d=deepcopy(raw)
    next(c for c in d['calls'] if c['phase']=='probe')['response_json']={'detail':'changed'}
    assert evaluate(d,lab.ledger,rows)['status']=='UNVERIFIABLE'


def test_a6_cli_refuses_holdout_before_preparing_any_environment(tmp_path):
    output=tmp_path/'must-not-exist'
    r=subprocess.run([sys.executable,'-m','experiments.b2c.a6_executor','--output',str(output),'--hcpg-root',str(HCPG_ROOT),'--transport','TESTCLIENT','--split','holdout'],capture_output=True)
    assert r.returncode==2 and not output.exists()


def test_a6_private_data_cannot_be_written_to_repository():
    with pytest.raises(ValueError,match='PRIVATE_OUTPUT'):private_output(ROOT/'forbidden-private-state')
