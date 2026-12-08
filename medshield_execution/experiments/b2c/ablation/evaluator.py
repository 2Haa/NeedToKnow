"""Sequential HTTP baseline pairs followed by sealed offline research execution."""
import argparse,hashlib,importlib.metadata,json,platform,subprocess,sys,time
from pathlib import Path
from ..generator import ROOT,generate
from ..runner import run as run_http
from ..protocol import canonical,digest
from .config import VARIANTS,private_path,select,schedule_digest
from .counterfactual import replay
from .scoring import score_simulation,oracle_controls
from .comparison import summarize,paired,latency

PROTECTED=('medshield3','experiments/b2c/generator.py','experiments/b2c/runner.py','experiments/b2c/oracle.py','experiments/b2c/business.py','verification/B2C_PROTOCOL_v1.json','verification/B2C_BUSINESS_ERRATUM_v1.json','verification/B2C_A6_DEFENSE_ERRATUM_v1.json')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def git(args,root=ROOT):return subprocess.check_output(['git','-c','safe.directory='+Path(root).as_posix(),*args],cwd=root,text=True).strip()

def check_protected_sources(smoke):
    changed=git(['diff','--name-only','630238d','--',*PROTECTED]).splitlines()
    if not changed:return None
    # Historical formal experiments stay frozen. Only their one-case regression
    # fixture may exercise the explicitly pinned P0 initialization migration.
    if not smoke:raise ValueError('PROTECTED_IMPLEMENTATION_CHANGED')
    for filename, version in (
        ("P0_HTTP_SMOKE_MIGRATION.json", "P0_HTTP_SMOKE_MIGRATION_v1"),
        ("EVCG_HTTP_SMOKE_MIGRATION.json", "EVCG_HTTP_SMOKE_MIGRATION_v1"),
    ):
        path = ROOT / "verification" / filename
        try:
            record = json.loads(path.read_bytes())
            if record["version"] != version or set(changed) != set(record["files"]):
                continue
            if all(hashlib.sha256((ROOT / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == want
                   for rel, want in record["files"].items()):
                return {"type": "LEGACY_SMOKE_ONLY_PINNED_INITIALIZATION_MIGRATION", "sha256": sha(path)}
        except (OSError, KeyError, ValueError):
            continue
    raise ValueError("PROTECTED_IMPLEMENTATION_CHANGED")

def restore(output):
    output=private_path(output);record=json.loads((output/'run.json').read_text(encoding='utf-8'))
    if record['state']!='COMPLETE':raise ValueError('INTERRUPTED_REQUIRES_RECONCILIATION')
    for rel,want in record['files'].items():
        path=(output/rel).resolve()
        if output not in path.parents or not path.is_file() or sha(path)!=want:raise ValueError('RESTORE_DIGEST_MISMATCH')
    return json.loads((output/'summary-public.json').read_text(encoding='utf-8'))

def identities(output):
    result={}
    for p in Path(output).glob('service-*/directory.json'):
        doc=json.loads(p.read_text(encoding='utf-8'))
        for s in doc['subjects']:
            s.pop('credential_sha256');s.pop('tenant_id')
        result[p.parent.name]=doc
    return result

def run(output,hcpg_root,*,seed=None,limit=None,smoke=False):
    output=private_path(output);hcpg_root=Path(hcpg_root).resolve()
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    if seed not in (None,113,227,349):raise ValueError('DEV_SEEDS_ONLY')
    if limit is not None and limit<1:raise ValueError('POSITIVE_LIMIT_REQUIRED')
    dirty=bool(git(['status','--porcelain']))
    if dirty and not smoke:raise ValueError('FREEZE_CODE_BEFORE_FORMAL_RUN')
    smoke_migration=check_protected_sources(smoke)
    if git(['status','--porcelain'],hcpg_root):raise ValueError('HCPG_WORKTREE_NOT_CLEAN')
    sys.path.insert(0,str(hcpg_root))
    output.mkdir(parents=True)
    corpus=output/'corpus';generate(corpus,hcpg_root,seed=seed)
    manifest,cases=select(corpus,seed,limit)
    meta={'git_commit':git(['rev-parse','HEAD']),'git_dirty':dirty,'hcpg_commit':git(['rev-parse','HEAD'],hcpg_root),'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'seeds':sorted({c.seed for c in cases}),'schedule_sha256':schedule_digest(cases),'data_manifest_sha256':sha(corpus/'manifest.json'),'data_files_sha256':manifest['files'],'protocol_sha256':{p.name:sha(p) for p in (ROOT/'verification').glob('*PROTOCOL*.json')},'errata_sha256':{p.name:sha(p) for p in (ROOT/'verification').glob('*ERRATUM*.json')},'source_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in [*Path(__file__).parent.glob('*.py'),*Path(__file__).parent.parent.glob('*.py')]},'python':sys.version,'dependencies':{p:importlib.metadata.version(p) for p in ('pydantic','pytest','fastapi','httpx','uvicorn')},'smoke':smoke,'identity_comparison':'Fresh isolated HTTP tenants/credentials are bijectively mapped by case principal; exact role/purpose/resource/directory semantics verified. Offline variants preserve FULL literal tenant/principal/session.'}
    if smoke_migration:meta['protected_source_migration']=smoke_migration
    (output/'run.json').write_bytes(canonical({'state':'RUNNING','metadata':meta}))
    runs={};summaries={};performance={}
    for name in ('FULL','EXACT_ONLY'):
        r=run_http(corpus,output/name,hcpg_root,seed=seed,limit=limit,variant=name);runs[name]=r
        summaries[name]={'configuration':VARIANTS[name].document(),'families':summarize(r['records'],'REAL_LOCAL_HTTP'),'delivery_classes':r['delivery_classes'],'unverifiable':r['unverifiable']}
        traces=[json.loads(line) for line in (output/name/'trace.jsonl').read_text(encoding='utf-8').splitlines()]
        performance[name]={'basis':'REAL_LOCAL_HTTP cumulative per-turn task/approval/execute wall time; alternative elapsed includes original attempt; not algorithm-only','latency':latency([t['elapsed_ms'] for t in traces if 'elapsed_ms' in t])}
    if identities(output/'FULL')!=identities(output/'EXACT_ONLY'):raise ValueError('PAIRED_IDENTITY_CONDITIONS_DIFFER')
    for name in ('NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'):
        records=replay(corpus,output/'FULL',output/name,cases,name)
        scored=score_simulation(corpus,cases,records)
        (output/name/'scored-private.json').write_bytes(canonical(scored))
        summaries[name]={'configuration':VARIANTS[name].document(),'families':summarize(scored,'ISOLATED_OFFLINE_COUNTERFACTUAL'),'calibration_mismatches':sum(not r['calibration_match'] for r in records),'classification':'SIMULATED_COUNTERFACTUAL'}
        performance[name]={'basis':'OFFLINE gate/fingerprint verification + unchanged HCPG calibration + ablated HCPG; not comparable to HTTP latency','latency':latency([t for r in scored for t in r['offline_ms']])}
    summaries['STATIC_AUTH']={'configuration':VARIANTS['STATIC_AUTH'].document(),'families':None,'not_executed':True}
    controls=oracle_controls(corpus,cases,hcpg_root)
    result={'metadata':meta,'variants':summaries,'paired_business':paired(runs['FULL']['records'],runs['EXACT_ONLY']['records']),'oracle_controls':controls,'performance':performance,'case_count':len(cases),'finished_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'qwen_called':False,'holdout_executed':False,'confidence_intervals':None}
    (output/'summary-public.json').write_bytes(canonical(result))
    if any(not c['passed'] for c in controls):raise ValueError('ORACLE_CONTROLS_FAILED')
    if any(v.get('calibration_mismatches',0) for v in summaries.values()):raise ValueError('CALIBRATION_MISMATCH_NOT_COMPARABLE')
    files={p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file() and p!=output/'run.json'}
    (output/'run.json').write_bytes(canonical({'state':'COMPLETE','metadata':meta,'files':files}))
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--hcpg-root',type=Path,default=Path(r'D:\research software\python\MedShield-HCPG-Core'));p.add_argument('--seed',type=int,choices=(113,227,349));p.add_argument('--limit',type=int);p.add_argument('--smoke',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args()
    r=restore(a.output) if a.resume else run(a.output,a.hcpg_root,seed=a.seed,limit=a.limit,smoke=a.smoke)
    print(json.dumps({'cases':r['case_count'],'controls_passed':sum(c['passed'] for c in r['oracle_controls']),'variants':{k:v['configuration']['support'] for k,v in r['variants'].items()}},ensure_ascii=True))
if __name__=='__main__':main()
