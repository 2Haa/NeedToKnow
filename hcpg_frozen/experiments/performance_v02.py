"""Measured local timings; loading, CPU guard work and durable I/O separated."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import threading
import time
from hcpg import AuthContext,DisclosureLedger,HCPG,Query,TrustedData
from hcpg.algebra import recoverable,BudgetExceeded
from .evaluate_v02 import memory,quantiles,VARIANTS


def synthetic(n):
    rng=random.Random(82604+n)
    return [{'patient_id':f'p{i:06d}','age':str(rng.randrange(20,90)),
             'glucose_mg_dl':str(rng.randrange(60,240))} for i in range(n)]

def run(root,output):
    root,output=Path(root),Path(output)
    if (output/'performance.json').exists():raise RuntimeError('Refusing to replace completed benchmark')
    output.mkdir(parents=True,exist_ok=True)
    result=[]
    for n in (24,600,2000,10000):
        for overlap in (.25,.5,.75):
            rng=random.Random(n*7919+int(overlap*100))
            blocks=min(32,n//6)
            groups=[{i for i in range(blocks) if rng.random()<overlap} for _ in range(64)]
            groups=[g if g else {rng.randrange(blocks)} for g in groups]
            rows=synthetic(n)
            cohorts={f'q{j}':frozenset(r['patient_id'] for i,r in enumerate(rows) if i%blocks in selected) for j,selected in enumerate(groups)}
            load_start=time.perf_counter();data=TrustedData(root/'fixtures');data.register_snapshot('SCALE',rows,cohorts)
            loading_ms=(time.perf_counter()-load_start)*1000
            ledger=DisclosureLedger(output/f'n{n}-o{overlap}.sqlite3')
            guard=HCPG(data,ledger,max_events=256);auth=AuthContext(tenant_id='benchmark',principal_id='p',datasets=('SCALE',))
            algo=[];evaluations=[];release=[];prepare=[];counts=Counter();buckets=[]
            original_check,original_evaluate=guard._check,guard.evaluate
            def check(*args):
                start=time.perf_counter();r=original_check(*args);algo.append((time.perf_counter()-start)*1000);return r
            def evaluate(*args):
                start=time.perf_counter();r=original_evaluate(*args);evaluations.append((time.perf_counter()-start)*1000);return r
            guard._check,guard.evaluate=check,evaluate
            rss_before=memory();last=0
            for i in range(64):
                start=time.perf_counter();intent=data.prepare(auth,Query(dataset_id='SCALE',statistic='sum' if i%2 else 'mean',cohort={'registered':f'q{i}'}),key=str(i))
                prepare.append((time.perf_counter()-start)*1000)
                start=time.perf_counter();reply=guard.release(intent,auth);release.append((time.perf_counter()-start)*1000);counts[reply.decision.verdict.value]+=1
                if i+1 in (1,8,32,64):
                    buckets.append({'history_up_to':i+1,'samples':i+1-last,'algorithm_ms':quantiles(algo[last:i+1]),
                        'evaluate_ms':quantiles(evaluations[last:i+1]),'release_ms':quantiles(release[last:i+1])})
                    last=i+1
            # 8 simultaneous retries of an already approved artifact: no new facts.
            repeated=data.prepare(auth,Query(dataset_id='SCALE',statistic='sum',cohort={'registered':'q1'}),key='1')
            before=time.perf_counter()
            with ThreadPoolExecutor(8) as pool:replies=list(pool.map(lambda _:guard.release(repeated,auth),range(8)))
            retry_ms=(time.perf_counter()-before)*1000
            with ledger.tx() as db:event_count=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            result.append({'patients':n,'requested_membership_probability':overlap,'coarse_atoms':blocks,
                'loading_ms':loading_ms,'prepare_ms':quantiles(prepare),'history_buckets':buckets,'decisions':dict(counts),
                'sqlite_bytes':ledger.path.stat().st_size,'events_after_retries':event_count,
                'eight_concurrent_retries_ms':retry_ms,'retry_same_artifact':all(r.artifact==replies[0].artifact and r.artifact is not None for r in replies),
                'RSS_before':rss_before,'RSS_after':memory()})
            print('benchmark',n,overlap,'release p95',quantiles(release)['p95'],flush=True)
    # Deliberately fragmented data tests the UNKNOWN path, separately from benign tasks.
    fragmented=[]
    for n in (600,2000,10000):
        universe=set(range(n));rng=random.Random(n+19)
        sets=[{i for i in universe if rng.random()<.5} for _ in range(12)]
        start=time.perf_counter()
        try:outcome='DENY' if recoverable(sets,universe,[]) else 'NO_LINEAR_SMALL_TARGET'
        except BudgetExceeded:outcome='REVIEW'
        fragmented.append({'patients':n,'queries':12,'result':outcome,'algorithm_ms':(time.perf_counter()-start)*1000})
    # Matched-input ablation timing: identical history and candidate for every module.
    data=TrustedData(root/'fixtures');auth=AuthContext(tenant_id='shadow',principal_id='p')
    coarse=data.prepare(auth,Query(dataset_id='D1',cohort={'tags':'XAB'}));c=data.resolve(coarse,auth)
    hs=[data.resolve(data.prepare(auth,Query(dataset_id='D1',cohort={'tags':t})),auth).record() for t in ('XAC','XBC')]
    identity=[data.resolve(data.prepare(auth,Query(dataset_id='D1',statistic='fact',field=f,entity_ref='case-R17')),auth) for f in ('department','age_band','visit_week')]
    h={'department':'内分泌科','visit_date':'2026-08-20'}
    member=data.resolve(data.prepare(auth,Query(dataset_id='D1',statistic='membership',cohort=h,entity_ref='case-H01')),auth)
    hist=data.resolve(data.prepare(auth,Query(dataset_id='D1',statistic='histogram',field='disease_label',cohort=h)),auth)
    shadows={}
    for name,modules in VARIANTS.items():
        g=HCPG(data,DisclosureLedger(output/(name+'-shadow.sqlite3')),modules=modules)
        task_times={}
        for task,candidate,history in [('linear_prefix',c,hs),('identity_last',identity[-1],[x.record() for x in identity[:2]]),('attribute_last',hist,[member.record()])]:
            times=[]
            for _ in range(20):
                start=time.perf_counter();g._check(candidate,history);times.append((time.perf_counter()-start)*1000)
            task_times[task]=quantiles(times)
        shadows[name]=task_times
    payload={'scales':result,'fragmented_uncovered':fragmented,'matched_history_module_cpu_ms':shadows,
             'measurement':'perf_counter; no model; data/prepare separated; algorithm excludes SQLite; RSS via Windows GetProcessMemoryInfo'}
    (output/'performance.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    return payload

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);a=parser.parse_args()
    run(Path(__file__).resolve().parents[1],a.output)
