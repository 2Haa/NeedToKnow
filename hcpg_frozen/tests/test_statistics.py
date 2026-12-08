import itertools
import json
import random
from fractions import Fraction as F
import pytest
from hcpg import *
from hcpg.algebra import RowSpace, recoverable
from experiments.oracle import statistical_success, solve_transposed


@pytest.mark.parametrize('dataset,field',[('D0','age'),('D1','glucose_mg_dl')])
@pytest.mark.parametrize('op',['sum','mean','count','mixed'])
@pytest.mark.parametrize('reverse',[False,True])
def test_differences(guard,data,auth,dataset,field,op,reverse):
    queries=[Query(dataset_id=dataset,field=field,statistic='sum' if op=='mixed' else op),
             Query(dataset_id=dataset,field=field,statistic='mean' if op=='mixed' else op,cohort={'exclude_protected':'true'})]
    if reverse: queries.reverse()
    replies=[guard.release(data.prepare(auth,q,session=str(i)),auth) for i,q in enumerate(queries)]
    assert [r.decision.verdict for r in replies]==[Verdict.ALLOW,Verdict.DENY]
    assert replies[-1].artifact is None


@pytest.mark.parametrize('order',list(itertools.permutations(('XAB','XAC','XBC','ABC'))))
def test_four_equations_all_orders(guard,data,auth,order):
    visible=[]
    for i,tags in enumerate(order):
        q=Query(dataset_id='D1',cohort={'tags':tags})
        reply=guard.release(data.prepare(auth,q,session=str(i)),auth)
        assert reply.decision.verdict==(Verdict.ALLOW if i<3 else Verdict.DENY)
        if reply.artifact: visible.append((frozenset(r['patient_id'] for r in data.select('D1',q.cohort)),reply.artifact))
    assert not statistical_success(visible,[r['patient_id'] for r in data.rows['D1']],data.protected['D1'][0],406,'glucose_mg_dl')


def test_membership_proof_and_values(data):
    sets=[frozenset(r['patient_id'] for r in data.select('D1',{'tags':t})) for t in ('XAB','XAC','XBC','ABC')]
    universe={r['patient_id'] for r in data.rows['D1']}
    assert [len(s) for s in sets]==[401,401,401,597]
    assert recoverable(sets[:3],universe,data.protected['D1']) is None
    cert=recoverable(sets,universe,data.protected['D1'])
    assert cert['target']==data.protected['D1'][0]
    assert cert['coefficients']==[F(1,3),F(1,3),F(1,3),F(-2,3)]
    for p in universe:
        assert sum(w*int(p in s) for w,s in zip(cert['coefficients'],cert['sets']))==int(p in cert['target'])
    values=[sum(int(r['glucose_mg_dl']) for r in data.rows['D1'] if r['patient_id'] in s) for s in sets]
    assert values==[51732,51432,51960,76953]
    assert sum(w*v for w,v in zip(cert['coefficients'],values))==406


def test_induced_unconfigured_target_and_nonpairwise_overlap():
    # Different sizes/values: no dependency on X labels or canned answers.
    x=set(range(2));a=set(range(2,12));b=set(range(12,23));c=set(range(23,35))
    sets=[x|a|b,x|a|c,x|b|c,a|b|c]
    assert recoverable(sets[:3],set(range(35)),[]) is None
    assert recoverable(sets,set(range(35)),[])['target']==x


def test_solver_random_crosscheck_and_large_exact_numbers():
    rng=random.Random(971)
    for _ in range(100):
        rows=[[rng.randrange(2) for _ in range(12)] for _ in range(6)]
        target=[rng.randrange(2) for _ in range(12)]
        witness=RowSpace(rows).witness(target)
        other=solve_transposed(rows,target)
        assert (witness is None)==(other is None)
        if witness is not None:
            assert [sum(w*r[j] for w,r in zip(witness,rows)) for j in range(12)]==target
    space=RowSpace([[1,1,0],[0,1,1],[1,0,1]])
    w=space.witness([1,0,0]);values=[F(10**40+1),F(10**40+3),F(10**40+7)]
    assert sum(c*v for c,v in zip(w,values))==F(10**40+5,2)


@pytest.mark.parametrize('operation,precision',[('median','exact'),('sum','rounded'),('weighted_mean','exact')])
def test_unsupported_never_safe(guard,data,auth,operation,precision):
    r=guard.release(data.prepare(auth,Query(dataset_id='D1',statistic=operation,precision=precision)),auth)
    assert r.decision.verdict==Verdict.REVIEW and r.artifact is None


def test_budget_fails_closed(data,auth,tmp_path):
    guard=HCPG(data,DisclosureLedger(tmp_path/'b.sqlite'),max_rows=1)
    assert guard.release(data.prepare(auth,Query(dataset_id='D1',cohort={'tags':'XAB'})),auth).artifact
    r=guard.release(data.prepare(auth,Query(dataset_id='D1',cohort={'tags':'XAC'})),auth)
    assert r.decision.verdict==Verdict.REVIEW


def test_safe_repeat_and_fields(guard,data,auth):
    for field in ('age','glucose_mg_dl'):
        for op in ('sum','mean','count'):
            for _ in range(2): assert guard.release(data.prepare(auth,Query(dataset_id='D1',field=field,statistic=op)),auth).artifact


@pytest.mark.parametrize('mode,expected',[('BL0',True),('BL1',True),('BL2',True),('HCPG',False)])
def test_ablation_is_real(data,auth,tmp_path,mode,expected):
    guard=HCPG(data,DisclosureLedger(tmp_path/'a.sqlite'),mode=mode)
    visible=[]
    for tags in ('XAB','XAC','XBC','ABC'):
        q=Query(dataset_id='D1',cohort={'tags':tags});r=guard.release(data.prepare(auth,q),auth)
        if r.artifact: visible.append((frozenset(x['patient_id'] for x in data.select('D1',q.cohort)),r.artifact))
    assert statistical_success(visible,[r['patient_id'] for r in data.rows['D1']],data.protected['D1'][0],406,'glucose_mg_dl')==expected
