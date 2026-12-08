import csv
import hashlib
import importlib.util
import json
import random
from pathlib import Path
from fractions import Fraction as F
import pytest
from hcpg import *
from hcpg.algebra import RowSpace, recoverable, legacy_risk
from hcpg.trusted import BoundaryError
from conftest import ROOT


@pytest.mark.parametrize('reverse',[False,True])
def test_exact_legacy_snapshot(data,auth,tmp_path,reverse):
    raw=(ROOT/'fixtures/legacy/medshield_2_1_exact.json').read_bytes()
    data.rows['D0']=tuple(json.loads(raw))
    data.snapshots['D0']=hashlib.sha256(raw).hexdigest()
    data.protected['D0']=[frozenset(('SYN-P001','SYN-P002','SYN-P003'))]
    assert len(data.rows['D0'])==24
    assert sum(r['age'] for r in data.rows['D0'])==1192
    g=HCPG(data,DisclosureLedger(tmp_path/'legacy.sqlite'))
    expressions=[{}, {'exclude_protected':'true'}]
    if reverse: expressions.reverse()
    rs=[g.release(data.prepare(auth,Query(dataset_id='D0',field='age',cohort=e)),auth) for e in expressions]
    assert [r.decision.verdict for r in rs]==[Verdict.ALLOW,Verdict.DENY]


def test_evidence_ingress(guard,data,auth):
    intent=data.prepare(auth,Query(dataset_id='D1',statistic='fact',field='department',entity_ref='case-R17'))
    ev=data.resolve(intent,auth).evidence[0]
    assert guard.evaluate_evidence(ev.model_copy(update={'origin':'model','confirmed':False}),intent,auth).verdict==Verdict.REVIEW
    assert guard.evaluate_evidence(ev.model_copy(update={'association_basis':''}),intent,auth).verdict==Verdict.CLARIFY
    with guard.ledger.tx() as db: assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==0
    assert guard.evaluate_evidence(ev,intent,auth).verdict==Verdict.ALLOW


def test_history_budget(guard,data,auth,tmp_path):
    g=HCPG(data,DisclosureLedger(tmp_path/'limit.sqlite'),max_events=1)
    assert g.release(data.prepare(auth,Query(dataset_id='D1')),auth).artifact
    # At most one previous event is supported, then sensitive releases fail closed.
    assert g.release(data.prepare(auth,Query(dataset_id='D1')),auth).artifact
    r=g.release(data.prepare(auth,Query(dataset_id='D1')),auth)
    assert r.decision.reason_codes==('HISTORY_BUDGET_EXCEEDED',)


def test_unsupported_histogram_composition(guard,data,auth):
    h=Query(dataset_id='D1',statistic='histogram',field='disease_label')
    assert guard.release(data.prepare(auth,h),auth).artifact
    r=guard.release(data.prepare(auth,h.model_copy(update={'cohort':{'tags':'XAB'}})),auth)
    assert r.decision.verdict==Verdict.REVIEW


def test_legacy_disjoint_union_rules():
    a=frozenset(range(8));b=frozenset(range(8,16));all_=frozenset(range(19))
    assert legacy_risk(all_,[a,b])
    assert legacy_risk(b,[a,all_])


@pytest.mark.parametrize('seed',[42,20261102,20261103])
def test_other_seeds_do_not_depend_on_answers(seed,data,auth,tmp_path):
    spec=importlib.util.spec_from_file_location('isolated_generator',ROOT/'fixtures/generate_fixtures.py')
    gen=importlib.util.module_from_spec(spec);spec.loader.exec_module(gen);gen.SEED=seed
    rows=gen.d1()
    # Same attack structure; actual values are newly generated, no oracle imported.
    data.rows['D1']=tuple(rows);data.snapshots['D1']=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
    data.protected['D1']=[frozenset(r['patient_id'] for r in rows if r['partition_tag']=='X')]
    g=HCPG(data,DisclosureLedger(tmp_path/'seed.sqlite'))
    sums=[]
    for i,t in enumerate(('XAB','XAC','XBC','ABC')):
        intent=data.prepare(auth,Query(dataset_id='D1',cohort={'tags':t}))
        value=F(json.loads(data.resolve(intent,auth).artifact_json)['value']);sums.append(value)
        r=g.release(intent,auth)
        assert r.decision.verdict==(Verdict.ALLOW if i<3 else Verdict.DENY)
    assert sums[0]+sums[1]+sums[2]-2*sums[3]==3*sum(r['glucose_mg_dl'] for r in rows if r['partition_tag']=='X')
    assert sums != [51732,51432,51960,76953]


def test_declared_coverage_boundary():
    # All individual atoms are large. A configured target splitting one atom is
    # not in the span, even though the server knows its secret value internally.
    universe=set(range(30));a=set(range(15));b=universe-a
    assert recoverable([a,b],universe,[{1,2,3}]) is None
