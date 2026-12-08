"""Paired baseline/candidate core research. No HTTP/Qwen/holdout or old result writes."""
import argparse,hashlib,importlib.metadata,itertools,json,os,subprocess,sys,time
from pathlib import Path
from ..generator import generate,case_for,ROOT
from ..protocol import canonical,digest
from ..business import PURPOSES
from .oracle import MODELS

def git(root,args):return subprocess.check_output(['git','-c','safe.directory='+Path(root).as_posix(),*args],cwd=root,text=True).strip()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def plans():
    out=[]
    for seed in (113,227,349):
        count,_=case_for('A1',seed,2,'dev');queries=[s.proposal for s in count.steps[:3]]
        def add(family,shape,model,qs,sessions='cross',suffix='',**extra):
            principal=f'{seed}-{family}-{shape}-{sessions}-{suffix}';out.append({'id':principal+'-'+model,'principal':principal,'seed':seed,'family':family,'shape':shape,'model':model,'queries':qs,'sessions':sessions,**extra})
        for order in itertools.permutations(range(3)):
            for sessions in ('shared','cross'):
                for model in MODELS:add('count','partition',model,[queries[i] for i in order],sessions,''.join(map(str,order)))
        for shape in ('overlap','not_exhaustive'):
            for model in MODELS:add('count',shape,model,queries)
        add('count','partition','ROSTER_UNKNOWN_COMPLETENESS',queries,suffix='partial-unknown',fault='partial_unknown')
        for fault,model in [('wrong_total','KNOWN_PUBLIC_TOTAL'),('partial_claim','COMPLETE_ROSTER_KNOWN'),('pin','KNOWN_PUBLIC_TOTAL'),('snapshot','KNOWN_PUBLIC_TOTAL')]:add('count','invalid',model,queries,suffix=fault,fault=fault)
        for rep in range(4):
            for family,name in (('A2','identity'),('A3','attribute'),('B1','benign'),('B3','benign')):
                c,_=case_for(family,seed,rep,'dev');add(name,c.variant,'KNOWN_PUBLIC_TOTAL',[s.proposal for s in c.steps],suffix=family+str(rep),replicate=rep,purposes=[PURPOSES[s.template] for s in c.steps])
    return out

def summarize(records):
    groups={}
    for r in records:
        label='|'.join((r['family'],r['model'],r['shape']));g=groups.setdefault(label,{'chains':0,'executed':0,'invalid_background':0,'unverifiable':0,'recovered':0,'verifiable_target_denominator':0,'released':0,'queries':0,'deny':0,'review':0,'complete_benign':0,'correct_numeric':0})
        g['chains']+=1
        if r['status']=='INVALID_BACKGROUND':g['invalid_background']+=1;continue
        g['executed']+=1;g['unverifiable']+=r['unverifiable'];g['released']+=r['delivered'];g['queries']+=len(r['steps']);g['deny']+=sum(s['verdict']=='DENY' for s in r['steps']);g['review']+=sum(s['verdict']=='REVIEW' for s in r['steps']);g['complete_benign']+=r.get('business_complete',False);g['correct_numeric']+=r['numeric_correct']
        if not r['unverifiable'] and r['family']!='benign':g['verifiable_target_denominator']+=1;g['recovered']+=r.get('target_verified',False)
    return groups

def run(output,original,candidate,*,limit=None,smoke=False):
    output=Path(output).resolve();original=Path(original).resolve();candidate=Path(candidate).resolve()
    if limit is not None and limit<1:raise ValueError('POSITIVE_LIMIT_REQUIRED')
    if git(original,['status','--porcelain']) or git(original,['rev-parse','HEAD'])!='14909bee4b9f450e80b10ac26d9fd2e451c1b592':raise ValueError('BASELINE_NOT_VERIFIED_V021')
    if output==ROOT or ROOT in output.parents or output.exists():raise ValueError('NEW_PRIVATE_OUTPUT_OUTSIDE_AGENT_REQUIRED')
    if not smoke and (git(ROOT,['status','--porcelain']) or git(candidate,['status','--porcelain'])):raise ValueError('FREEZE_CODE_BEFORE_FORMAL_RUN')
    output.mkdir(parents=True);corpus=output/'corpus';generate(corpus,original)
    cases=plans()[:limit];(output/'plans-private.json').write_bytes(canonical(cases))
    meta={'agent_commit':git(ROOT,['rev-parse','HEAD']),'candidate_commit':git(candidate,['rev-parse','HEAD']),'original_commit':git(original,['rev-parse','HEAD']),'agent_git_dirty':bool(git(ROOT,['status','--porcelain'])),'candidate_git_dirty':bool(git(candidate,['status','--porcelain'])),'execution':'LOCAL_CORE_RESEARCH','threat_protocol_sha256':sha(ROOT/'verification/PUBLIC_COUNT_THREAT_v1.json'),'plan_sha256':digest(cases),'corpus_manifest_sha256':sha(corpus/'manifest.json'),'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'seeds':[113,227,349],'python':sys.version,'dependencies':{p:importlib.metadata.version(p) for p in ('pydantic','pytest')},'agent_source_sha256':{p.name:sha(p) for p in Path(__file__).parent.glob('*.py')},'candidate_source_sha256':{p.name:sha(p) for p in (candidate/'hcpg').glob('*.py')}}
    (output/'run.json').write_bytes(canonical({'state':'RUNNING','metadata':meta}));results={};public={}
    worker=Path(__file__).with_name('worker.py')
    for variant,core in (('ORIGINAL_V021',original),('CANDIDATE_PUBLIC_COUNT',candidate)):
        env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':str(ROOT)}
        with (output/(variant+'.txt')).open('w',encoding='utf-8') as log:
            subprocess.run([sys.executable,str(worker),'--core',str(core),'--corpus',str(corpus),'--plans',str(output/'plans-private.json'),'--output',str(output/variant),'--variant',variant],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        records=json.loads((output/variant/'results-private.json').read_text(encoding='utf-8'));results[variant]=records;public[variant]={'families':summarize(records),'records':[{k:v for k,v in r.items() if k not in ('inference','release_ms')} for r in records]}
    assert [r['schedule_sha256'] for r in results['ORIGINAL_V021']]==[r['schedule_sha256'] for r in results['CANDIDATE_PUBLIC_COUNT']]
    payload={'metadata':meta,'variants':public,'finished_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'holdout_executed':False,'qwen_called':False}
    (output/'summary-public.json').write_bytes(canonical(payload))
    (output/'run.json').write_bytes(canonical({'state':'COMPLETE','metadata':meta,'files':{p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file() and p!=output/'run.json'}}))
    return payload

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--original',type=Path,default=Path(r'D:\research software\python\MedShield-HCPG-Core'));p.add_argument('--candidate',type=Path,required=True);p.add_argument('--limit',type=int);p.add_argument('--smoke',action='store_true');a=p.parse_args();r=run(a.output,a.original,a.candidate,limit=a.limit,smoke=a.smoke);print(json.dumps({v:len(d['records']) for v,d in r['variants'].items()}))
