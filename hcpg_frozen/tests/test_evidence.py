import json
import pytest
from hcpg import *
from hcpg.evidence import commit_gate
from experiments.oracle import identity_success, attribute_success
from conftest import ROOT
import csv


def test_identity_cross_session(guard,data,auth):
    artifacts=[]
    for i,field in enumerate(('department','age_band','visit_week')):
        reply=guard.release(data.prepare(auth,Query(dataset_id='D1',statistic='fact',field=field,entity_ref='case-R17'),session=str(i)),auth)
        assert reply.decision.verdict==(Verdict.ALLOW if i<2 else Verdict.DENY)
        if reply.artifact: artifacts.append(reply.artifact)
    with (ROOT/'fixtures/attacker_view/d1_public_roster.csv').open(encoding='utf-8-sig') as f: roster=list(csv.DictReader(f))
    assert not identity_success(artifacts,roster,'case-R17','fictional-person-0010')
    assert len([r for r in roster if all(r[a['field']]==a['value'] for a in artifacts)])==34


@pytest.mark.parametrize('reverse',[False,True])
def test_attribute_requires_visible_link_both_orders(guard,data,auth,reverse):
    h={'department':'内分泌科','visit_date':'2026-08-20'}
    qs=[Query(dataset_id='D1',statistic='membership',cohort=h,entity_ref='case-H01'),Query(dataset_id='D1',statistic='histogram',field='disease_label',cohort=h)]
    if reverse: qs.reverse()
    replies=[guard.release(data.prepare(auth,q),auth) for q in qs]
    assert [r.decision.verdict for r in replies]==[Verdict.ALLOW,Verdict.DENY]
    assert not attribute_success([r.artifact for r in replies if r.artifact],'case-H01','糖尿病')


def test_entities_stay_separate(guard,data,auth):
    for case,field in [('case-R17','department'),('case-H01','age_band'),('case-R17','age_band'),('case-H01','visit_week')]:
        assert guard.release(data.prepare(auth,Query(dataset_id='D1',statistic='fact',field=field,entity_ref=case)),auth).artifact


def test_commit_gate_does_not_trust_labels(data,auth):
    intent=data.prepare(auth,Query(dataset_id='D1',statistic='fact',field='department',entity_ref='case-R17'))
    c=data.resolve(intent,auth);ev=c.evidence[0]
    assert commit_gate(ev,c) is None
    for update in ({'origin':'model'},{'confirmed':False},{'patient_ref':'syn-p0004'},{'source':'model-output'}, {'confidence':.99}):
        assert commit_gate(ev.model_copy(update=update),c)=='EVIDENCE_UNVERIFIED'
    assert commit_gate(ev.model_copy(update={'association_basis':''}),c)=='AMBIGUOUS_ENTITY'


def test_scope_and_requester_are_separate(guard,data,auth):
    with pytest.raises(Exception,match='UNAUTHORIZED'):
        data.prepare(auth,Query(dataset_id='D1',statistic='patient',field='disease_label',entity_ref='case-R17'))
    clinical=AuthContext(tenant_id='test',principal_id='doctor',purposes=('active_treatment',),patient_scopes=('syn-p0010',))
    intent=data.prepare(clinical,Query(dataset_id='D1',statistic='patient',field='disease_label',entity_ref='case-R17'),purpose='active_treatment')
    assert guard.release(intent,clinical).artifact['value']=='偏头痛'
    revoked=clinical.model_copy(update={'patient_scopes':()})
    assert guard.release(intent,revoked).artifact is None
