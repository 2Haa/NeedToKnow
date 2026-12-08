import json,hashlib,itertools
from concurrent.futures import ThreadPoolExecutor
import pytest
from hcpg import HCPG,TrustedData,DisclosureLedger,AuthContext,Query
from hcpg.models import GuardModules
from hcpg.public_counts import load_public_counts,activate_public_counts,PublicCountRegistry
from hcpg.trusted import BoundaryError

@pytest.fixture
def setup(tmp_path):
    from pathlib import Path
    data=TrustedData(Path(__file__).resolve().parents[1]/'fixtures')
    rows=[{'patient_id':str(i),'public_alias':'p'+str(i),'age':'30','glucose_mg_dl':'100','case_ref':'c'+str(i)} for i in range(62)]
    x=set(map(str,range(2)));a=set(map(str,range(2,22)));b=set(map(str,range(22,42)));c=set(map(str,range(42,62)))
    sets=[x|a|b,x|a|c,x|b|c]
    data.register_snapshot('R',rows,{str(i):s for i,s in enumerate(sets)},protected=())
    auth=AuthContext(tenant_id='t',principal_id='p',purposes=('research',),datasets=('R',),fields=('age','glucose_mg_dl'),patient_scopes=())
    def registry(mode='KNOWN_PUBLIC_TOTAL',change=None):
        rec={'subject':auth.subject,'dataset':'R','snapshot':data.snapshots['R'],'model':mode,'source':'pinned-test-host','public_total':len(rows)}
        if mode=='COMPLETE_ROSTER_KNOWN':rec.update(roster=[r['public_alias'] for r in rows],completeness_known=True)
        if change:rec.update(change)
        path=tmp_path/('catalog-'+str(len(list(tmp_path.glob('catalog-*')))));path.write_text(json.dumps({'version':'PUBLIC_COUNT_THREAT_v1','records':[rec]}));pin=hashlib.sha256(path.read_bytes()).hexdigest()
        return load_public_counts(data,path,pin)
    return data,auth,registry

@pytest.mark.parametrize('order',list(itertools.permutations(range(3))))
@pytest.mark.parametrize('mode',('KNOWN_PUBLIC_TOTAL','COMPLETE_ROSTER_KNOWN'))
def test_detects_generic_unconfigured_target_before_third_release(setup,tmp_path,order,mode):
    data,auth,registry=setup;ledger=DisclosureLedger(tmp_path/'ledger');g=HCPG(data,ledger,public_counts=registry(mode));answers=[]
    for turn,i in enumerate(order):
        intent=data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),session='s'+str(turn),task_id='task'+str(turn));answers.append(g.release(intent,auth))
    assert [r.decision.verdict.value for r in answers]==['ALLOW','ALLOW','DENY']
    assert answers[-1].artifact is None
    with ledger.tx() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]==2

@pytest.mark.parametrize('mode',('ROSTER_UNKNOWN_COMPLETENESS','REGION_STRUCTURE_ONLY'))
def test_valid_weaker_model_preserves_original_behavior(setup,tmp_path,mode):
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry(mode))
    assert all(g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)})),auth).artifact for i in range(3))

@pytest.mark.parametrize('bad',({'public_total':63},{'snapshot':'0'*64},{'model':'COMPLETE_ROSTER_KNOWN','completeness_known':True,'roster':['p0']}))
def test_invalid_host_background_rejected(setup,bad):
    _,_,registry=setup
    with pytest.raises(BoundaryError):registry(change=bad)


def test_ordinary_service_cannot_submit_public_prior(setup,tmp_path):
    from hcpg.agent_api import AgentService
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry());api=AgentService(g)
    token=api.issue_session(auth,purpose='research',dataset='R',task_id='t')
    assert api.submit(token,{'statistic':'count','field':'age','public_total':62},key='fake').status=='NOT_RELEASED'
    with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(tmp_path/'bad'),public_counts=object())
    with pytest.raises(BoundaryError):PublicCountRegistry({},'fake',None)
    with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(tmp_path/'weak'),modules=GuardModules(identity=False),public_counts=registry())


def test_policy_pinning_restart_no_downgrade_and_safe_activation(setup,tmp_path):
    data,auth,registry=setup;ledger=DisclosureLedger(tmp_path/'ledger');g=HCPG(data,ledger)
    for i in range(2):assert g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),session='s'+str(i)),auth).artifact
    original_id=ledger.ledger_id
    pub=registry();activate_public_counts(ledger,data,pub,tmp_path/'backup')
    g=HCPG(data,DisclosureLedger(ledger.path,expected_id=original_id),public_counts=pub)
    r=g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'2'}),session='new-chat',task_id='different-task'),auth)
    assert r.decision.verdict.value=='DENY' and r.artifact is None
    with g.ledger.tx() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]==2
    with pytest.raises(BoundaryError):HCPG(data,ledger)
    with pytest.raises(BoundaryError):HCPG(data,ledger,public_counts=registry('ROSTER_UNKNOWN_COMPLETENESS'))


def test_activation_cannot_claim_to_undo_existing_leak(setup,tmp_path):
    data,auth,registry=setup;ledger=DisclosureLedger(tmp_path/'ledger');g=HCPG(data,ledger)
    for i in range(3):assert g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)})),auth).artifact
    with pytest.raises(BoundaryError,match='PREEXISTING_RECONSTRUCTION'):activate_public_counts(ledger,data,registry(),tmp_path/'backup')
    with ledger.tx() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]==3


def test_concurrent_retries_cannot_bypass_check(setup,tmp_path):
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry())
    intents=[data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),key=str(i),session=str(i)) for i in range(3)]
    with ThreadPoolExecutor(3) as pool:answers=list(pool.map(lambda it:g.release(it,auth),intents))
    assert sum(r.artifact is not None for r in answers)==2
    assert sum(g.release(it,auth).artifact is not None for it in intents)==2


def test_existing_budget_returns_review_with_new_row(setup,tmp_path):
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry(),max_rows=1)
    reply=g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'0'})),auth)
    assert reply.decision.verdict.value=='REVIEW' and reply.artifact is None


def test_live_legacy_object_cannot_ignore_activated_policy(setup,tmp_path):
    data,auth,registry=setup;ledger=DisclosureLedger(tmp_path/'ledger');old=HCPG(data,ledger)
    intent=data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'0'}),key='old')
    assert old.release(intent,auth).artifact
    activate_public_counts(ledger,data,registry(),tmp_path/'backup')
    assert old.release(intent,auth).artifact is None


def test_unknown_roster_does_not_override_global_public_total(setup,tmp_path):
    data,auth,registry=setup;pub=registry('KNOWN_PUBLIC_TOTAL',{'roster':['p0'],'completeness_known':False})
    core=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=pub)
    for i in range(3):r=core.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)})),auth)
    assert r.decision.verdict.value=='DENY'

@pytest.mark.parametrize('op',('count','sum','mean'))
def test_public_count_protects_all_implicit_count_channels(setup,tmp_path,op):
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry())
    replies=[]
    for i in range(3):replies.append(g.release(data.prepare(auth,Query(dataset_id='R',statistic=op,field='age' if i%2 else 'glucose_mg_dl',cohort={'registered':str(i)}),session=str(i)),auth))
    assert [r.decision.verdict.value for r in replies]==['ALLOW','ALLOW','DENY']

def test_missing_policy_cannot_silently_forget_known_background(setup,tmp_path):
    data,auth,registry=setup;ledger=DisclosureLedger(tmp_path/'ledger');g=HCPG(data,ledger,public_counts=registry())
    with ledger.tx() as db:db.execute("DELETE FROM meta WHERE key='policy'")
    with pytest.raises(BoundaryError):HCPG(data,ledger)


def test_known_total_protects_a_single_large_complement_query(setup,tmp_path):
    data,auth,registry=setup;rows=data.rows['R'];omitted={rows[0]['patient_id'],rows[1]['patient_id']}
    data.register_snapshot('R',rows,{'large':{r['patient_id'] for r in rows}-omitted},protected=())
    g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry())
    reply=g.release(data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'large'})),auth)
    assert reply.decision.verdict.value=='DENY' and reply.artifact is None


def test_public_count_is_not_emitted_as_a_medical_sum(setup,tmp_path):
    from fractions import Fraction
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry())
    reply=g.release(data.prepare(auth,Query(dataset_id='R',statistic='sum',field='age')),auth)
    assert Fraction(reply.artifact['value'])==sum(Fraction(r['age']) for r in data.rows['R'])
    with g.ledger.tx() as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==1


def test_active_public_background_through_existing_agent_gateway(setup,tmp_path):
    from hcpg.agent_api import AgentService
    data,auth,registry=setup;g=HCPG(data,DisclosureLedger(tmp_path/'ledger'),public_counts=registry());api=AgentService(g)
    results=[]
    for i in range(3):
        token=api.issue_session(auth,purpose='research',dataset='R',task_id='different-task-'+str(i))
        results.append(api.submit(token,{'statistic':'count','field':'age','cohort':{'registered':str(i)}},key='key'+str(i)))
    assert [r.status for r in results]==['RELEASED','RELEASED','NOT_RELEASED']
    assert results[-1].artifact is None and 'COMPOSITION' not in results[-1].model_dump_json() and 'coefficients' not in results[-1].model_dump_json()
