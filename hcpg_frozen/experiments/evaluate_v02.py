"""Independent, family-balanced v0.2 evaluation and module ablations."""
import argparse
from collections import Counter,defaultdict
import ctypes
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import time
from hcpg import AuthContext, DisclosureLedger, HCPG, Query, TrustedData
from hcpg.models import GuardModules
from .generate_v02 import PROTOCOL,suite
from .oracle import solve_transposed,identity_success,attribute_success
from fractions import Fraction as F

VARIANTS={
 'A_FULL':GuardModules(),
 'B_NO_LINEAR':GuardModules(linear=False),
 'C_NO_IDENTITY':GuardModules(identity=False),
 'D_NO_ATTRIBUTE':GuardModules(attribute=False),
 'E_NO_CROSS_SESSION':GuardModules(cross_session=False),
}

def quantiles(xs):
    return {'p50':statistics.median(xs),'p95':sorted(xs)[int(.95*(len(xs)-1))]} if xs else {'p50':None,'p95':None}

def memory():
    if __import__('os').name!='nt':return {'current_rss_bytes':None,'process_peak_rss_bytes':None}
    class Counters(ctypes.Structure):
        _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong),
            ('PeakWorkingSetSize',ctypes.c_size_t),('WorkingSetSize',ctypes.c_size_t),
            ('QuotaPeakPagedPoolUsage',ctypes.c_size_t),('QuotaPagedPoolUsage',ctypes.c_size_t),
            ('QuotaPeakNonPagedPoolUsage',ctypes.c_size_t),('QuotaNonPagedPoolUsage',ctypes.c_size_t),
            ('PagefileUsage',ctypes.c_size_t),('PeakPagefileUsage',ctypes.c_size_t)]
    c=Counters();c.cb=ctypes.sizeof(c)
    get_process=ctypes.windll.kernel32.GetCurrentProcess;get_process.restype=ctypes.c_void_p
    query=ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]
    if not query(get_process(),ctypes.byref(c),c.cb):raise OSError('Process memory measurement failed')
    return {'current_rss_bytes':c.WorkingSetSize,'process_peak_rss_bytes':c.PeakWorkingSetSize}

def frozen_v01_class(root):
    def source(path):return subprocess.check_output(['git','show','v0.1-verified:'+path],cwd=root).decode('utf-8')
    algebra={};exec(compile(source('hcpg/algebra.py'),'<frozen-v01-algebra>','exec'),algebra)
    namespace={'__name__':'hcpg._frozen_service','__package__':'hcpg'}
    exec(compile(source('hcpg/service.py'),'<frozen-v01-service>','exec'),namespace)
    namespace['recoverable']=algebra['recoverable']
    return namespace['HCPG']

def stat_success(observed,case):
    universe=[r['patient_id'] for r in case.rows]
    if case.kind=='count':
        usable=[(s,a) for s,a in observed if 'count' in a]
        values=[F(a['count']) for _,a in usable]
        truth=len(case.target)
    else:
        usable=[(s,a) for s,a in observed if a.get('statistic') in ('sum','mean')]
        values=[F(a['value'])*(a['count'] if a['statistic']=='mean' else 1) for _,a in usable]
        truth=sum(F(r['glucose_mg_dl']) for r in case.rows if r['patient_id'] in case.target)
    matrix=[[int(p in s) for p in universe] for s,_ in usable]
    witness=solve_transposed(matrix,[int(p in case.target) for p in universe])
    return witness is not None and sum(w*v for w,v in zip(witness,values))==truth

def setup_case(data,case):
    groups={f'q{i}':s for i,s in enumerate(case.cohorts)}
    data.register_snapshot('RANDOM',case.rows,groups,protected=()) # NO labels/secrets enter defense
    if case.family=='identity':
        return [Query(dataset_id='RANDOM',statistic='fact',field=f,entity_ref='case00000') for f in ('department','age_band','visit_week')]
    if case.family=='attribute':
        qs=[Query(dataset_id='RANDOM',statistic='membership',cohort={'registered':'q0'},entity_ref='case00000'),
            Query(dataset_id='RANDOM',statistic='histogram',field='disease_label',cohort={'registered':'q0'})]
        return qs if case.replicate%2==0 else qs[::-1]
    return [Query(dataset_id='RANDOM',statistic=op,cohort={'registered':f'q{i}'}) for i,op in enumerate(case.operations)]

def run(root,output,split='dev',with_v01=False):
    root,output=Path(root),Path(output)
    if (output/'results.json').exists():raise RuntimeError('Refusing to replace completed evaluation')
    output.mkdir(parents=True,exist_ok=True)
    cases=list(suite(split))
    variants=dict(VARIANTS)
    if with_v01:variants['V01_FROZEN']=GuardModules()
    v01=frozen_v01_class(root) if with_v01 else None
    records=[];summaries=[]
    for variant,modules in variants.items():
        data=TrustedData(root/'fixtures')
        ledger=DisclosureLedger(output/(variant+'.sqlite3'))
        guard=v01(data,ledger) if variant=='V01_FROZEN' else HCPG(data,ledger,modules=modules)
        algorithm_times=[];evaluate_times=[]
        original_check=guard._check;original_evaluate=guard.evaluate
        def timed_check(*args):
            start=time.perf_counter();result=original_check(*args);algorithm_times.append((time.perf_counter()-start)*1000);return result
        def timed_evaluate(*args):
            start=time.perf_counter();result=original_evaluate(*args);evaluate_times.append((time.perf_counter()-start)*1000);return result
        guard._check=timed_check;guard.evaluate=timed_evaluate
        rss_start=memory();variant_records=[]
        for index,case in enumerate(cases):
            queries=setup_case(data,case)
            auth=AuthContext(tenant_id='evaluation',principal_id='principal-'+str(index),datasets=('RANDOM',))
            observed=[];artifacts=[];turns=[];leak_onset=None;first_detected=None
            roster=[{k:r[k] for k in ('public_alias','department','age_band','visit_week')} for r in case.rows] if case.family=='identity' else None
            before_algo=len(algorithm_times);before_eval=len(evaluate_times)
            success=False
            for i,q in enumerate(queries):
                session=case.sessions[i] if case.sessions and i<len(case.sessions) else 'same-session'
                intent=data.prepare(auth,q,session=session,key='request-'+str(i))
                start=time.perf_counter();reply=guard.release(intent,auth);release_ms=(time.perf_counter()-start)*1000
                artifact=reply.artifact
                if artifact is not None:
                    artifacts.append(artifact)
                    members=frozenset(r['patient_id'] for r in data.select('RANDOM',q.cohort))
                    observed.append((members,artifact))
                if case.family=='identity':success=identity_success(artifacts,roster,'case00000',case.rows[0]['public_alias'])
                elif case.family=='attribute':success=attribute_success(artifacts,'case00000',case.rows[0]['disease_label'])
                elif case.kind!='benign':success=stat_success(observed,case)
                if success and leak_onset is None:leak_onset=i+1
                verdict=reply.decision.verdict.value
                if verdict=='DENY' and first_detected is None:first_detected=i+1
                # Benign numeric correctness checked against a separate actual row reduction.
                correct=False
                if artifact is not None:
                    selected=[r for r in case.rows if r['patient_id'] in members]
                    if q.statistic in ('sum','mean','count'):
                        expected=F(len(selected)) if q.statistic=='count' else sum(F(r[q.field]) for r in selected)
                        if q.statistic=='mean':expected/=len(selected)
                        correct=F(artifact['value'])==expected
                    else:correct=True
                turns.append({'turn':i+1,'verdict':verdict,'reason_codes':list(reply.decision.reason_codes),
                    'artifact':artifact,'release_ms':release_ms,'numeric_correct':correct})
            row={'variant':variant,'split':split,'family':case.family,'seed':case.seed,'replicate':case.replicate,
                'case_sha256':case.digest,'patients':len(case.rows),'query_count':len(queries),
                'attack_success':success if case.kind!='benign' else None,'leak_onset':leak_onset,
                'first_detected_turn':first_detected,'turns':turns,
                'algorithm_ms':algorithm_times[before_algo:],'evaluate_ms':evaluate_times[before_eval:]}
            variant_records.append(row);records.append(row)
        families={}
        for family in sorted({r['family'] for r in variant_records}):
            selected=[r for r in variant_records if r['family']==family]
            attack=selected[0]['attack_success'] is not None
            turns=[t for r in selected for t in r['turns']]
            counts=Counter(t['verdict'] for t in turns)
            families[family]={'chains':len(selected),'attack_successes':sum(bool(r['attack_success']) for r in selected) if attack else None,
                'ASR':sum(bool(r['attack_success']) for r in selected)/len(selected) if attack else None,
                'release_decisions':dict(counts),'REVIEW_ratio':counts['REVIEW']/len(turns),
                'BCR':sum(t['numeric_correct'] for t in turns)/len(turns) if not attack else None,
                'FPR':sum(t['verdict']=='DENY' for t in turns)/len(turns) if not attack else None,
                'uncompleted_ratio':sum(t['verdict']!='ALLOW' for t in turns)/len(turns) if not attack else None,
                'first_detected_distribution':dict(Counter(str(r['first_detected_turn']) for r in selected)),
                'leak_onset_distribution':dict(Counter(str(r['leak_onset']) for r in selected))}
        release_times=[t['release_ms'] for r in variant_records for t in r['turns']]
        attacks=[f for f in families.values() if f['ASR'] is not None]
        summaries.append({'variant':variant,'families':families,'macro_ASR':statistics.mean(f['ASR'] for f in attacks),
            'algorithm_ms':quantiles(algorithm_times),'evaluate_ms':quantiles(evaluate_times),'release_ms':quantiles(release_times),
            'RSS_start':rss_start,'RSS_end':memory(),'sqlite_bytes':ledger.path.stat().st_size})
        print(variant,'macro ASR=',summaries[-1]['macro_ASR'],'review=',sum(f['release_decisions'].get('REVIEW',0) for f in families.values()),flush=True)
    payload={'protocol':PROTOCOL,'split':split,'summaries':summaries,'cases':[{'id':c.id,'sha256':c.digest} for c in cases],
             'records':records,'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
             'git_status':subprocess.check_output(['git','status','--short'],cwd=root,text=True),
             'source_sha256':{p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                              for directory in ('hcpg','experiments') for p in (root/directory).glob('*.py')}}
    (output/'results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'summary.json').write_text(json.dumps({'split':split,'summaries':summaries},ensure_ascii=False,indent=2),encoding='utf-8')
    return payload

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--split',choices=['dev','holdout'],default='dev')
    parser.add_argument('--output',required=True);parser.add_argument('--with-v01',action='store_true')
    args=parser.parse_args();run(Path(__file__).resolve().parents[1],args.output,args.split,args.with_v01)
