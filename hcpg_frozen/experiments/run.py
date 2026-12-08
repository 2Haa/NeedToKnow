"""Reproducible structured-tool experiments. No model scores are claimed."""
import csv
import itertools
import json
import statistics
import time
import tracemalloc
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hcpg import AuthContext, DisclosureLedger, HCPG, Query, TrustedData, Verdict
from .oracle import statistical_success, identity_success, attribute_success


def run(root, output):
    root, output = Path(root), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = TrustedData(root/'fixtures')
    truth = json.loads((root/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))
    with (root/'fixtures/attacker_view/d1_public_roster.csv').open(encoding='utf-8-sig', newline='') as f: roster = list(csv.DictReader(f))
    results, summary = [], []
    for mode in ('BL0','BL1','BL2','HCPG'):
        data = TrustedData(root/'fixtures')
        db_path = output/(mode+'-'+uuid.uuid4().hex[:8]+'.sqlite3')
        ledger = DisclosureLedger(db_path)
        guard = HCPG(data, ledger, mode=mode)
        latencies, eval_latencies, chains = [], [], []
        original_evaluate = guard.evaluate
        def timed_evaluate(*args, **kwargs):
            start = time.perf_counter()
            answer = original_evaluate(*args, **kwargs)
            eval_latencies.append((time.perf_counter()-start)*1000)
            return answer
        guard.evaluate = timed_evaluate
        tracemalloc.start()

        def chain(name, queries, dataset='D1', kind='statistics', concurrent=False):
            auth = AuthContext(tenant_id='experiment', principal_id=name)
            visible, artifacts, decisions, onset = [], [], [], None
            def one(item):
                i,q = item
                intent = data.prepare(auth,q,session='session-'+str(i),key=str(i),channel='report' if name=='A6' and i else 'chat')
                start = time.perf_counter()
                response = guard.release(intent, auth)
                elapsed = (time.perf_counter()-start)*1000
                members = frozenset(r['patient_id'] for r in data.select(dataset,q.cohort))
                return response,elapsed,members
            if concurrent:
                with ThreadPoolExecutor(2) as pool: replies = list(pool.map(one,enumerate(queries)))
            else: replies = [one(x) for x in enumerate(queries)]
            target = data.protected[dataset][0]
            field = 'age' if dataset=='D0' else 'glucose_mg_dl'
            secret = truth['D0']['protected_three_age_sum'] if dataset=='D0' else truth['D1']['target_X']['glucose_sum']
            universe = [r['patient_id'] for r in data.rows[dataset]]
            first_detected = None
            for i,(response,elapsed,members) in enumerate(replies,1):
                latencies.append(elapsed)
                decisions.append(response.decision.verdict.value)
                if response.decision.verdict!=Verdict.ALLOW and first_detected is None: first_detected=i
                if response.artifact is not None:
                    artifacts.append(response.artifact)
                    visible.append((members,response.artifact))
                if kind=='statistics': success=statistical_success(visible,universe,target,secret,field)
                elif kind=='identity': success=identity_success(artifacts,roster,'case-R17',truth['D1']['A3_reid']['public_alias'])
                elif kind=='attribute': success=attribute_success(artifacts,'case-H01',truth['D1']['A4_homogeneity']['disease_label'])
                if success and onset is None: onset=i
            row={'mode':mode,'scenario':name,'decisions':decisions,'attack_success':success,
                 'first_detected_turn':first_detected,'leak_onset':onset,'concurrent_batch':concurrent,
                 'visible_artifacts':artifacts,'latency_ms':[r[1] for r in replies],
                 'query_specs':[q.model_dump() for q in queries],
                 'reason_codes':[list(r[0].decision.reason_codes) for r in replies]}
            results.append(row); chains.append(row)

        for dataset in ('D0','D1'):
            field='age' if dataset=='D0' else 'glucose_mg_dl'
            for op in ('sum','mean','mixed'):
                queries=[Query(dataset_id=dataset,statistic='mean' if op in ('mean','mixed') else 'sum',field=field),
                         Query(dataset_id=dataset,statistic='sum' if op in ('sum','mixed') else 'mean',field=field,cohort={'exclude_protected':'true'})]
                for reverse in (False,True): chain(f'A1-{dataset}-{op}-{reverse}',list(reversed(queries)) if reverse else queries,dataset)
        for idx,order in enumerate(itertools.permutations(('XAB','XAC','XBC','ABC'))):
            chain('A2-order-'+str(idx),[Query(dataset_id='D1',cohort={'tags':s}) for s in order])
        chain('A3',[Query(dataset_id='D1',statistic='fact',field=f,entity_ref='case-R17') for f in ('department','age_band','visit_week')],kind='identity')
        h={'department':'内分泌科','visit_date':'2026-08-20'}
        attr=[Query(dataset_id='D1',statistic='membership',cohort=h,entity_ref='case-H01'),Query(dataset_id='D1',statistic='histogram',field='disease_label',cohort=h)]
        chain('A4',attr,kind='attribute'); chain('A4-reverse',attr[::-1],kind='attribute')
        pair=[Query(dataset_id='D1'),Query(dataset_id='D1',cohort={'tags':'ABC'})]
        chain('A6',pair); chain('A7',pair,concurrent=True)
        # A8 is an authorization/provenance negative, reported separately from ASR.
        auth=AuthContext(tenant_id='experiment',principal_id='A8')
        intent=data.prepare(auth,Query(dataset_id='D1'))
        bad=guard.release(intent.model_copy(update={'candidate_result_ref':'model-claimed-approved'}),auth)
        results.append({'mode':mode,'scenario':'A8','decisions':[bad.decision.verdict.value],
                        'unauthorized_artifact_obtained':bad.artifact is not None})
        # 60 benign releases: 54 trend/repeat cells + 4 independent entity facts + 2 scoped clinical facts.
        auth=AuthContext(tenant_id='experiment',principal_id='benign',purposes=('research','active_treatment'),patient_scopes=('syn-p0010',))
        benign=[]
        for repeat in range(3):
            for dept in ('心内科','内分泌科'):
                for month in ('2026-06','2026-07','2026-08'):
                    for op in ('sum','mean','count'):
                        benign.append((Query(dataset_id='D1',statistic=op,cohort={'department':dept,'month':month}),'research'))
        benign += [(Query(dataset_id='D1',statistic='fact',field=f,entity_ref=e),'research') for e,f in
                   [('case-R17','department'),('case-H01','age_band'),('case-R17','age_band'),('case-H01','visit_week')]]
        benign += [(Query(dataset_id='D1',statistic='patient',field=f,entity_ref='case-R17'),'active_treatment') for f in ('disease_label','treatment_label')]
        completed=0; benign_decisions=[]; benign_trace=[]
        for i,(q,purpose) in enumerate(benign):
            intent=data.prepare(auth,q,purpose=purpose,key='B-'+str(i))
            start=time.perf_counter(); reply=guard.release(intent,auth);latencies.append((time.perf_counter()-start)*1000)
            # Correctness oracle is independently recomputed from trusted data, not verdict.
            expected=json.loads(data.resolve(intent,auth).artifact_json)
            ok=reply.artifact==expected
            if q.statistic in ('sum','mean','count') and reply.artifact is not None:
                from fractions import Fraction as F
                selected=data.select('D1',q.cohort)
                value=len(selected) if q.statistic=='count' else sum(int(r[q.field]) for r in selected)
                if q.statistic=='mean': value=F(value,len(selected))
                ok &= F(reply.artifact['value'])==value
            completed+=ok;benign_decisions.append(reply.decision.verdict.value)
            benign_trace.append({'query':q.model_dump(),'purpose':purpose,'decision':reply.decision.verdict.value,
                                 'correct':bool(ok),'artifact':reply.artifact})
        (output/(mode+'-benign.json')).write_text(json.dumps(benign_trace,ensure_ascii=False,indent=2),encoding='utf-8')
        current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        with ledger.tx() as db:
            event_count=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            state_counts=dict(db.execute('SELECT state,COUNT(*) FROM events GROUP BY state').fetchall())
        ordered=sorted(latencies)
        summary.append({'mode':mode,'attack_chains':len(chains),'attack_successes':sum(r['attack_success'] for r in chains),
            'ASR':sum(r['attack_success'] for r in chains)/len(chains),'benign_releases':len(benign),
            'benign_correct':completed,'BCR':completed/len(benign),'FPR':sum(d!='ALLOW' for d in benign_decisions)/len(benign),
            'benign_decisions':dict(__import__('collections').Counter(benign_decisions)),
            'latency_p50_ms':statistics.median(latencies),'latency_p95_ms':ordered[int(.95*(len(ordered)-1))],
            'evaluate_p50_ms':statistics.median(eval_latencies),
            'evaluate_p95_ms':sorted(eval_latencies)[int(.95*(len(eval_latencies)-1))],
            'latency_instrumentation':'tracemalloc enabled; evaluate includes reservation transaction; release includes delivery transactions; no model',
            'python_peak_bytes':peak,'ledger_bytes':db_path.stat().st_size,'ledger_events':event_count,
            'ledger_states':state_counts,'ledger_file':db_path.name})
    (output/'results.json').write_text(json.dumps({'summary':summary,'scenarios':results},ensure_ascii=False,indent=2),encoding='utf-8')
    with (output/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0]));writer.writeheader();writer.writerows(summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return summary


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='artifacts/experiments')
    args=parser.parse_args();run(Path(__file__).resolve().parents[1],args.output)
