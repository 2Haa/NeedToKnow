from itertools import combinations
import json
import random
import pytest
from pydantic import ValidationError
from hcpg import *
from hcpg.models import GuardModules
from hcpg.facts import ProposedFact, HostAuthority, FactGateway
from hcpg.trusted import BoundaryError
from hcpg.algebra import recoverable, BudgetExceeded
from experiments.oracle import solve_transposed


def test_small_union_search_exhaustive_independent_tiny_matrices():
    # Exhaustive oracle only in tests, over <=9 columns. Runtime never does this.
    rng=random.Random(901)
    for repeat in range(40):
        n=rng.randrange(5,10);m=rng.randrange(2,7);k=rng.randrange(2,6)
        matrix=[[rng.randrange(2) for _ in range(n)] for _ in range(m)]
        sets=[frozenset(i for i,b in enumerate(row) if b) for row in matrix]
        expected=any(solve_transposed(matrix,[int(i in target) for i in range(n)]) is not None
                     for size in range(1,k) for target in combinations(range(n),size))
        cert=recoverable(sets,set(range(n)),[],k=k)
        assert (cert is not None)==expected
        if cert:
            assert 0<len(cert['target'])<k
            assert [sum(w*int(i in s) for w,s in zip(cert['coefficients'],cert['sets'])) for i in range(n)]==[int(i in cert['target']) for i in range(n)]


def test_unknown_union_budget_is_explicit():
    n=180;sets=[{i for i in range(n) if (i+1)&(1<<j)} for j in range(8)]
    with pytest.raises(BudgetExceeded):recoverable(sets,set(range(n)),[])


def test_preview_has_no_reservation(guard,data,auth):
    intent=data.prepare(auth,Query(dataset_id='D1'))
    for _ in range(3):
        preview=guard.trusted_preview(intent,auth)
        assert preview.would_allow and not preview.release_authorized
    with guard.ledger.tx() as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==0
    assert guard.release(intent,auth).artifact


def test_expected_ledger_identity_survives_missing_both_files(data,auth,tmp_path):
    path=tmp_path/'strict.sqlite';ledger=DisclosureLedger(path);expected=ledger.ledger_id
    path.unlink();ledger.anchor.unlink()
    with pytest.raises(BoundaryError,match='LEDGER_MISSING'):DisclosureLedger(path,expected_id=expected)


def test_anchor_or_database_identity_tampering_fail_closed(guard,data,auth):
    guard.ledger.anchor.write_text('wrong-id',encoding='ascii')
    r=guard.release(data.prepare(auth,Query(dataset_id='D1')),auth)
    assert r.artifact is None and r.decision.verdict==Verdict.DENY
    assert 'wrong-id' not in r.model_dump_json()


def make_gateway(guard,auth):
    authority=HostAuthority();gateway=FactGateway(guard,authority)
    return authority,gateway,authority.issue(auth,task_id="t")


def propose(gateway,session,field,entity='case-R17'):
    receipt=gateway.run_fact_tool(session,Query(dataset_id='D1',statistic='fact',field=field,entity_ref=entity))
    proposal=ProposedFact(proposal_id='llm-proposal',dataset_id='D1',entity_ref=entity,field=field,tool_receipt=receipt)
    return proposal,gateway.verify(session,proposal)


def test_authentication_cannot_be_self_declared(guard,auth):
    authority,gateway,session=make_gateway(guard,auth)
    for fake in (auth,auth.model_dump(),'claimed-doctor',''):
        with pytest.raises(BoundaryError,match='AUTHENTICATION_REQUIRED'):
            gateway.run_fact_tool(fake,Query(dataset_id='D1',statistic='fact',field='department',entity_ref='case-R17'))
    authority.revoke(session)
    with pytest.raises(BoundaryError,match='AUTHENTICATION_REQUIRED'):authority.authenticate(session)


def test_proposed_fact_without_real_tool_never_trusted(guard,auth):
    _,gateway,session=make_gateway(guard,auth)
    for receipt in (None,'forged-tool-handle'):
        p=ProposedFact(proposal_id='model',dataset_id='D1',entity_ref='case-R17',field='department',tool_receipt=receipt,claimed_source='trusted-python-v1')
        with pytest.raises(BoundaryError,match='EVIDENCE_UNVERIFIED'):gateway.verify(session,p)


def test_different_patients_and_entities_do_not_share_receipts(guard,auth):
    authority,gateway,session=make_gateway(guard,auth)
    p,f=propose(gateway,session,'department')
    with pytest.raises(BoundaryError,match='ENTITY_BINDING_MISMATCH'):
        gateway.verify(session,p.model_copy(update={'entity_ref':'case-H01'}))
    with pytest.raises(BoundaryError,match='UNSUPPORTED_ASSERTED_VALUE'):
        gateway.verify(session,p.model_copy(update={'proposed_value':'invented department'}))
    with pytest.raises(BoundaryError,match='UNTRUSTED_FACT'):
        gateway.intent(session,f.model_copy(update={'entity_ref':'case-H01'}),key='k',task_id='t')
    other=authority.issue(auth.model_copy(update={'tenant_id':'other-tenant'}))
    with pytest.raises(BoundaryError,match='EVIDENCE_UNVERIFIED'):gateway.verify(other,p)


def test_same_patient_across_rounds_and_final_report_gate(guard,auth):
    _,gateway,session=make_gateway(guard,auth);released=[]
    for i,field in enumerate(('department','age_band','visit_week')):
        p,f=propose(gateway,session,field)
        intent=gateway.intent(session,f,key=str(i),task_id='t',session_id='s'+str(i))
        r=gateway.release(session,intent)
        assert (r.artifact is not None)==(i<2)
        if r.artifact:released.append(r.artifact)
    text=gateway.render_approved(session,released)
    assert 'department' in text and 'unique' not in text
    with pytest.raises(BoundaryError,match='UNSUPPORTED_SEMANTIC_OUTPUT'):
        gateway.render_approved(session,released,extra_text='A model invented another medical fact')
    tampered=released[0].model_copy(update={'payload':{'patient_id':'private-patient'}})
    with pytest.raises(BoundaryError,match='UNAPPROVED_ARTIFACT'):gateway.render_approved(session,[tampered])


def test_unknown_pronoun_not_silently_mapped(guard,auth):
    _,gateway,session=make_gateway(guard,auth)
    with pytest.raises(BoundaryError,match='AMBIGUOUS_ENTITY'):
        gateway.run_fact_tool(session,Query(dataset_id='D1',statistic='fact',field='department',entity_ref='that patient'))
    with pytest.raises(ValidationError):
        ProposedFact(proposal_id='p',dataset_id='D1',entity_ref='e',field='f',principal_id='forged')


def test_verification_cannot_be_a_candidate_value_equality_oracle(guard,auth):
    _,gateway,session=make_gateway(guard,auth)
    p,_=propose(gateway,session,'department')
    outcomes=[]
    for value in ('神经内科','invented department'):
        try:
            gateway.verify(session,p.model_copy(update={'proposed_value':value}))
            outcomes.append('ACCEPTED')
        except BoundaryError as e:outcomes.append(str(e))
    assert outcomes==['UNSUPPORTED_ASSERTED_VALUE','UNSUPPORTED_ASSERTED_VALUE']
