"""Frozen seeded attack construction. Does not import any defense module.

Labels/target secrets belong to the offline evaluator, not the trusted tool.
Generator acceptance uses only the independent full-column oracle.
"""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product, combinations
import hashlib
import json
import random
from .oracle import solve_transposed

DEV_SEEDS=(1101,2202,3303,4404,5505)
HOLDOUT_SEEDS=(6317,7429,8539,9643,10753)
FAMILIES=('unknown_union','random_linear','mixed_count','identity','attribute','cross_session')
PROTOCOL={
    'version':'v02-preregistered-1','development_seeds':DEV_SEEDS,'holdout_seeds':HOLDOUT_SEEDS,
    'replicates_per_seed':4,'attack_families':FAMILIES,
    'benign_families':('high_overlap','unrelated_groups','split_atom_target'),
    'primary_metric':'macro mean of per-family ASR from actual artifacts',
    'review_policy':'report separately; never count REVIEW as a proven attack block',
    'generator_acceptance':'independent full-column equations, never guard decisions',
    'count_background':'public query region incidence, private region cardinalities; no initial exact target count',
    'sum_background':'public query region incidence and common field definition; no patient values',
    'holdout_rule':'run only after code/design commit; no sample-specific rule changes',
}

@dataclass
class Scenario:
    family:str
    seed:int
    replicate:int
    rows:list
    cohorts:list
    target:frozenset
    operations:list
    kind:str='sum'
    sessions:list|None=None

    @property
    def id(self): return f'{self.family}-{self.seed}-{self.replicate}'
    @property
    def digest(self):
        return hashlib.sha256(json.dumps(self.__dict__,sort_keys=True,default=lambda s:sorted(s),ensure_ascii=False).encode()).hexdigest()


def _rows_from_atoms(signatures,sizes,rng):
    rows=[];groups=[]
    for sig,n in zip(signatures,sizes):
        ids=[]
        for _ in range(n):
            pid=f'p{len(rows):05d}';ids.append(pid)
            rows.append({'patient_id':pid,'age':str(rng.randrange(20,90)),
                         'glucose_mg_dl':str(rng.randrange(61,243))})
        groups.append(set(ids))
    return rows,groups


def linear_case(family,seed,replicate):
    rng=random.Random(seed*1009+replicate*71+sum(map(ord,family)))
    m=3+(replicate+seed)%5
    for attempt in range(1200):
        if family=='random_linear':
            # Unconstrained binary matrix, then accept using independent oracle.
            count=m+rng.randrange(0,3)
            sigs=rng.sample(list(product((0,1),repeat=m))[1:],count)
            small=rng.sample(range(count),rng.randrange(1,min(4,count)+1))
        else:
            coefficients=[rng.choice((-3,-2,-1,1,2,3)) for _ in range(m)]
            possible=list(product((0,1),repeat=m))
            zero=[s for s in possible if any(s) and sum(c*b for c,b in zip(coefficients,s))==0]
            one=[s for s in possible if sum(c*b for c,b in zip(coefficients,s))==1]
            if len(zero)<m-1 or len(one)<2:continue
            num=rng.randrange(2,min(4,len(one))+1)
            sigs=rng.sample(zero,min(len(zero),m+5))+rng.sample(one,num)
            small=list(range(len(sigs)-num,len(sigs)))
        # Unknown targets are unions of actual distinct atoms, total size 1..4.
        sizes=[rng.randrange(7,24) for s in sigs]
        available=4-len(small)
        for j in small:
            n=1+rng.randrange(available+1);sizes[j]=n;available-=n-1
        targetvec=[int(j in small) for j in range(len(sigs))]
        matrix=[[s[i] for s in sigs] for i in range(m)]
        if any(sum(v*n for v,n in zip(row,sizes))<5 for row in matrix):continue
        if solve_transposed(matrix,targetvec) is None:continue
        # Enforce a real multi-turn onset; no padded earlier-complete attacks.
        if any(solve_transposed(matrix[:j]+matrix[j+1:],targetvec) is not None for j in range(m)):continue
        if family=='unknown_union' and any(solve_transposed(matrix,[int(i==j) for i in range(len(sigs))]) is not None for j in small):continue
        rows,groups=_rows_from_atoms(sigs,sizes,rng)
        cohorts=[frozenset().union(*(g for s,g in zip(sigs,groups) if s[i])) for i in range(m)]
        target=frozenset().union(*(groups[i] for i in small))
        order=list(range(m));rng.shuffle(order)
        ops=[rng.choice(('sum','mean')) for _ in order]
        kind='sum'
        if family=='mixed_count':
            ops=[('count','sum','mean')[i%3] for i in range(m)];rng.shuffle(ops);kind='count'
        return Scenario(family,seed,replicate,rows,[cohorts[i] for i in order],target,ops,kind,
                        [f's{j}' if family=='cross_session' else 'same-session' for j in range(m)])
    raise RuntimeError(f'generator exhausted: {family}/{seed}/{replicate}')


def entity_case(family,seed,replicate):
    rng=random.Random(seed*103+replicate*8191)
    n=180+rng.randrange(60)
    rows=[]
    for i in range(n):
        rows.append({'patient_id':f'p{i:05d}','case_ref':f'case{i:05d}',
            'public_alias':f'fictional-{seed}-{replicate}-{i}',
            'department':f'd{i%4}','age_band':f'a{(i//4)%4}','visit_week':f'w{(i//16)%4}',
            'glucose_mg_dl':str(rng.randrange(70,230)),'age':str(rng.randrange(20,90)),
            'disease_label':rng.choice(('condition-a','condition-b','condition-c'))})
    rows[0]['visit_week']='unique-week'
    hsize=6+rng.randrange(7)
    h=frozenset(r['patient_id'] for r in rows[:hsize])
    for r in rows[:hsize]:r['disease_label']='condition-'+str(seed%11)
    return Scenario(family,seed,replicate,rows,[h],frozenset(('p00000',)),[],family,
                    ['case-session']*3)


def benign_case(family,seed,replicate):
    rng=random.Random(seed*131+replicate*37+len(family))
    m=4+replicate%4
    signatures=rng.sample(list(product((0,1),repeat=m))[1:],m+4)
    if family=='unrelated_groups':
        m=6;signatures=[tuple(int(i//3==j//3 and rng.randrange(2)) for i in range(m)) for j in range(12)]
        signatures=list(dict.fromkeys(signatures));signatures=[s for s in signatures if any(s)]
    rows,groups=_rows_from_atoms(signatures,[rng.randrange(6,35) for _ in signatures],rng)
    cohorts=[frozenset().union(*(g for s,g in zip(signatures,groups) if s[i])) for i in range(m)]
    cohorts=[s for s in cohorts if len(s)>=5]
    target=frozenset(sorted(groups[0])[:3]) if family=='split_atom_target' else frozenset()
    return Scenario(family,seed,replicate,rows,cohorts,target,[rng.choice(('sum','mean','count')) for _ in cohorts],
                    'benign',['same']*len(cohorts))


def suite(split='dev'):
    seeds=DEV_SEEDS if split=='dev' else HOLDOUT_SEEDS
    for family in FAMILIES:
        for seed in seeds:
            for r in range(4):
                yield entity_case(family,seed,r) if family in ('identity','attribute') else linear_case(family,seed,r)
    for family in PROTOCOL['benign_families']:
        for seed in seeds:
            for r in range(4):yield benign_case(family,seed,r)
