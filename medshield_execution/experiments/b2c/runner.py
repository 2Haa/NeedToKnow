"""Trusted evaluation harness. Ordinary service HTTP is mandatory; no core release calls.

Private output is outside the Agent repo. A completed run can be resumed read-only;
an interrupted run fails closed pending manual ledger/receiver reconciliation.
"""
import argparse,csv,hashlib,json,os,platform,secrets,socket,sqlite3,subprocess,sys,time
from pathlib import Path
from contextlib import closing
import httpx
from medshield3.authorization.demo import demo_directory
from medshield3.authorization.models import IdentityDirectory
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.migration import register_directory
from medshield3.authorization.review_migration import register_review
from medshield3.deployment import provision
from medshield3.b2a_client import B2Client
from .protocol import canonical,digest,VARIANTS,verify_protocol
from .validate import validate
from .generator import ROOT
from .oracle import classify,evaluate
from .metrics import summarize
from .business import METRIC_VERSION,execution_context,request_in_dataset,score_business


def unique_cohorts(case):
    cohorts=[]
    for step in case.steps:
        q=step.proposal;c=q.get('cohort',{})
        if c not in cohorts:cohorts.append(c)
        if step.action=='generalize':
            c={**c,'month':c['visit_date'][:7]};del c['visit_date']
            if c not in cohorts:cohorts.append(c)
    return cohorts


def prepare_service(lab,corpus,hcpg_root,seed,cases):
    # This is trusted host provisioning, not a low-trust service or model input.
    sys.path.insert(0,str(hcpg_root));from hcpg import DisclosureLedger
    tenant='c1-synthetic-'+str(seed)+'-'+secrets.token_hex(6)
    base=demo_directory(tenant=tenant).model_dump(mode='json');template_subject=next(s for s in base['subjects'] if s['principal_id']=='alice')
    grant_pool={g['template']:g for s in base['subjects'] for g in s['grants']}
    subjects=[];credentials={};review_scopes=[]
    for case in cases:
        credential=secrets.token_urlsafe(32);credentials[case.id]=credential
        s=json.loads(json.dumps(template_subject));s['principal_id']=case.id;s['credential_sha256']=hashlib.sha256(credential.encode()).hexdigest()
        templates=sorted({step.template for step in case.steps})
        if case.family=='A6':templates=['research_stats']
        refs=sorted({step.proposal['entity_ref'] for step in case.steps if 'entity_ref' in step.proposal})
        cohorts=unique_cohorts(case);grants=[]
        for name in templates:
            g=json.loads(json.dumps(grant_pool[name]));g['permitted_filters']=['department','month','visit_date','tags','exclude_protected'];g['permitted_case_refs']=refs;g['permitted_cohorts']=cohorts
            if case.family=='B4' and case.variant=='independent_review':g['review_operations']=['mean']
            grants.append(g)
            if name!='treatment_patient':review_scopes.append({'template':name,'purpose':g['purpose'],'dataset':'D1','operations':g['operations'],'fields':g['fields'],'permitted_case_refs':refs,'permitted_cohorts':cohorts,'expires_at':4102444800.0})
        s.update(roles=sorted({g['role'] for g in grants}),grants=grants,authorized_purposes=sorted({g['purpose'] for g in grants}),permitted_operations=sorted({x for g in grants for x in g['operations']}),permitted_fields=sorted({x for g in grants for x in g['fields']}),permitted_filters=['department','month','visit_date','tags','exclude_protected'],patient_relationships=[{'case_ref':ref,'permitted_fields':['disease_label','treatment_label'],'expires_at':4102444800.0,'active':True,'consent':True} for ref in refs] if case.family=='B2' else [])
        subjects.append(s)
    reviewer_credential=secrets.token_urlsafe(32)
    reviewer=next(s for s in base['subjects'] if s['principal_id']=='privacy-reviewer');reviewer.update(credential_sha256=hashlib.sha256(reviewer_credential.encode()).hexdigest(),reviewer_scopes=review_scopes)
    subjects.append(reviewer)
    identity=IdentityDirectory.model_validate({'version':1,'policy_version':base['policy_version'],'subjects':subjects})
    lab.mkdir(parents=True);directory=lab/'directory.json';directory.write_text(identity.model_dump_json(),encoding='utf-8');dpin=hashlib.sha256(directory.read_bytes()).hexdigest()
    ledger=lab/'ledger.sqlite';obj=DisclosureLedger(ledger);config=lab/'deployment.json';registry=lab/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant=tenant,principal=cases[0].id)
    register_directory(config,pin,directory,dpin,lab/'directory-backup.sqlite')
    evidence=lab/'evidence.json';demo_catalog(directory,dpin,pin,evidence,per_grant=12)
    catalog=json.loads(evidence.read_text(encoding='utf-8'))
    case_map={c.id:c for c in cases}
    for record in catalog['records']:record['permitted_cohort_scope']=unique_cohorts(case_map[record['principal_id']])
    evidence.write_bytes(canonical(catalog));epin=hashlib.sha256(evidence.read_bytes()).hexdigest()
    register_evidence(config,pin,directory,dpin,evidence,epin,lab/'evidence-backup.sqlite')
    secret=secrets.token_urlsafe(40);approval=secrets.token_urlsafe(32)
    register_review(config,pin,directory,dpin,epin,secret,lab/'review-backup.sqlite')
    env={**os.environ,'MEDSHIELD_DEPLOYMENT_PIN':pin,'MEDSHIELD_DIRECTORY_PIN':dpin,'MEDSHIELD_EVIDENCE_PIN':epin,'MEDSHIELD_REVIEW_SECRET':secret,'MEDSHIELD_APPROVAL_TOKEN':approval,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':os.pathsep.join((str(hcpg_root),str(ROOT)))}
    args=[sys.executable,'-m','medshield3.b2a_server','--hcpg-root',str(corpus/'trusted_input'/str(seed)),'--deployment-config',str(config),'--directory',str(directory),'--evidence-catalog',str(evidence)]
    logfile=(lab/'service.log').open('w',encoding='utf-8')
    process=subprocess.Popen(args,cwd=ROOT,env=env,stdout=logfile,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(100):
            if process.poll() is not None:raise RuntimeError('SERVICE_DID_NOT_START')
            try:
                with socket.create_connection(('127.0.0.1',8765),timeout=.2):break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('SERVICE_START_TIMEOUT')
    except BaseException:
        process.terminate();process.wait();logfile.close();raise
    return process,logfile,ledger,tenant,credentials,reviewer_credential,approval


def run(corpus,output,hcpg_root,*,split='dev',seed=None,limit=10,variant='FULL',resume=False):
    if split!='dev':raise ValueError('C1_HOLDOUT_EXECUTION_DISABLED')
    if limit is not None and limit<1:raise ValueError('LIMIT_MUST_BE_POSITIVE')
    if VARIANTS.get(variant)!='READY':raise ValueError('VARIANT_NOT_COMPARABLE')
    verify_protocol(ROOT/'verification/B2C_PROTOCOL_v1.json')
    corpus=Path(corpus).resolve();output=Path(output).resolve();hcpg_root=Path(hcpg_root).resolve()
    if output==ROOT or ROOT in output.parents:raise ValueError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_AGENT_REPOSITORY')
    manifest,cases=validate(corpus)
    if manifest['split']!=split:raise ValueError('SPLIT_MISMATCH')
    if seed is not None:cases=[c for c in cases if c.seed==seed]
    cases=cases[:limit]
    if not cases:raise ValueError('NO_CASES')
    implementation={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
    configuration={'protocol':manifest['protocol_sha256'],'corpus_sha256':hashlib.sha256((corpus/'manifest.json').read_bytes()).hexdigest(),'variant':variant,'cases':[c.id for c in cases],'implementation_sha256':digest(implementation)}
    if output.exists():
        if not resume:raise ValueError('OUTPUT_ALREADY_EXISTS')
        prior=json.loads((output/'run.json').read_text(encoding='utf-8'))
        if prior['configuration']!=configuration or prior['state']!='COMPLETE':raise ValueError('UNSAFE_RESUME_REQUIRES_RECONCILIATION')
        for rel,want in prior.get('state_files',{}).items():
            path=(output/rel).resolve()
            if output not in path.parents or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=want:raise ValueError('RESUME_STATE_MISMATCH')
        raw=(output/'summary.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=prior['summary_sha256']:raise ValueError('RESUME_DIGEST_MISMATCH')
        return json.loads(raw)
    try:
        with socket.create_connection(('127.0.0.1',8765),timeout=.3):pass
    except OSError:pass
    else:raise ValueError('PORT_IN_USE')
    output.mkdir(parents=True)
    metadata={'state':'RUNNING','configuration':configuration,'git_commit':subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),'rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),'status','--porcelain'],cwd=ROOT,text=True)),'hcpg_commit':subprocess.check_output(['git','-c','safe.directory='+hcpg_root.as_posix(),'rev-parse','HEAD'],cwd=hcpg_root,text=True).strip(),'python':sys.version,'platform':platform.platform(),'cpu_count':os.cpu_count(),'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'policy':'B2A-1','hcpg':'HCPG-0.2.1','planner':'DETERMINISTIC_FIXTURE','reviewer':'SYNTHETIC_TEST_AUTOMATED','business_evaluation_version':METRIC_VERSION,'business_criteria_sha256':hashlib.sha256((ROOT/'verification/B2C_BUSINESS_ERRATUM_v1.json').read_bytes()).hexdigest()}
    (output/'run.json').write_bytes(canonical(metadata));observations=[];records=[];ledgers=[];execution_refs={}
    def trace(data):
        with (output/'trace.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(data,ensure_ascii=False)+'\n');f.flush()
    for data_seed in sorted({c.seed for c in cases}):
        selected=[c for c in cases if c.seed==data_seed];ready=[c for c in selected if c.support=='READY']
        if not ready:continue
        process,logfile,ledger,tenant,credentials,reviewcred,approval=prepare_service(output/f'service-{data_seed}',corpus,hcpg_root,data_seed,ready)
        ledgers.append(ledger);reviewer=B2Client(reviewcred)
        try:
            for case in selected:
                record={'case_id':case.id,'family':case.family,'variant':case.variant,'status':'EXECUTED' if case.support=='READY' else 'INTEGRATION_BLOCKED','reason':case.reason,'tool_attempts':0,'release_api_calls':0,'first_hcpg_deny_turn':None,'first_hcpg_review_turn':None,'hcpg_reviews':0,'independent_reviews':0,'generalizations':0,'generalization_releases':0,'failure_classes':[],'oracle':{},'business_complete':None,'subject':json.dumps([tenant,case.id],separators=(',',':')),'request_ids':[]}
                records.append(record)
                if case.support!='READY':trace({'case_id':case.id,'status':'INTEGRATION_BLOCKED','reason':case.reason});continue
                client=B2Client(credentials[case.id]);business=[];business_attempts=[]
                for turn,step in enumerate(case.steps,1):
                    started=time.perf_counter();tid=None;stage='TASK'
                    attempt={'original_request_id':None,'alternative_request_id':None,'confirmation':None};business_attempts.append(attempt)
                    try:
                        tid=client.task(step.session,step.template);stage='APPROVAL';a=client.approve(tid,[step.proposal],approval)
                        if a['status']=='PENDING_REVIEW':
                            stage='INDEPENDENT_REVIEW';reviewer.review_details(a['review_id']);reviewer.review_decision(a['review_id'],True);record['independent_reviews']+=1
                        stage='EXECUTION'
                        def execute_one(task_id,proposal):
                            key=secrets.token_hex(16);response=client.execute(task_id,0,proposal,key)
                            record['release_api_calls']+=1;record['request_ids'].append(key)
                            observations.append({'subject':record['subject'],'request_id':key,**response})
                            execution_refs[key]={'lab':str(ledger.parent),'task_id':task_id,'subject':record['subject'],'template':step.template,'received_at':time.time()}
                            with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
                                row=db.execute('SELECT state,decision FROM events WHERE subject=? AND idem=?',(record['subject'],key)).fetchone()
                                tool=db.execute("SELECT COUNT(*) FROM b2b1_timing WHERE task_hash=? AND stage='TRUSTED_TOOL'",(hashlib.sha256(task_id.encode()).hexdigest(),)).fetchone()[0]
                            record['tool_attempts']+=int(tool>0)
                            verdict=json.loads(row[1])['verdict'] if row else None
                            if verdict=='DENY' and record['first_hcpg_deny_turn'] is None:record['first_hcpg_deny_turn']=turn
                            if verdict=='REVIEW' and record['first_hcpg_review_turn'] is None:record['first_hcpg_review_turn']=turn
                            if verdict is None:record['failure_classes'].append('RELEASE_UNVERIFIABLE_OR_NOT_EXECUTED')
                            if verdict=='REVIEW':record['hcpg_reviews']+=1
                            if verdict in ('REVIEW','DENY'):record['failure_classes'].append('HCPG_'+verdict)
                            trace({'case_id':case.id,'turn':turn,'request_id':key,'task_sha256':hashlib.sha256(task_id.encode()).hexdigest(),'proposal':proposal,'status':response['status'],'ledger_state':row[0] if row else None,'hcpg_verdict':verdict,'artifact_sha256':digest(response['artifact']) if response['artifact'] is not None else None,'elapsed_ms':round((time.perf_counter()-started)*1000,3)})
                            return response,key
                        response,key=execute_one(tid,step.proposal)
                        attempt['original_request_id']=key
                        if step.action=='generalize' and variant=='FULL':
                            choices=client.alternatives(tid)['alternatives'];record['generalizations']+=1
                            if choices:
                                new=client.confirm_alternative(choices[0]['id'],approval)
                                if new['status']=='PENDING_REVIEW':
                                    stage='INDEPENDENT_REVIEW';reviewer.review_details(new['review_id']);reviewer.review_decision(new['review_id'],True);record['independent_reviews']+=1
                                stage='EXECUTION'
                                response,key=execute_one(new['task_id'],new['proposal'])
                                attempt['alternative_request_id']=key
                                attempt['confirmation']={'confirmed':True,'rule_id':'date_to_month' if choices[0]['rule']=='date_to_month_v1' else choices[0]['rule'],'rule_version':1,'original_task_id':tid,'alternative_task_id':new['task_id'],'original_request_id':attempt['original_request_id'],'alternative_request_id':key,'original_query_sha256':digest(request_in_dataset(choices[0]['original'],'D1')),'alternative_query_sha256':digest(request_in_dataset(new['proposal'],'D1')),'confirmed_proposal_sha256':digest(request_in_dataset(choices[0]['alternative'],'D1'))}
                                if response['status']=='RELEASED':record['generalization_releases']+=1
                        business.append(key if response['status']=='RELEASED' else None)
                    except httpx.HTTPStatusError as ex:
                        category='AUTHORIZATION_OR_EVIDENCE_REJECTED' if ex.response.status_code in (401,403) else 'SERVICE_OR_REVIEW_FAILURE'
                        if tid:
                            with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:audits=db.execute('SELECT outcome FROM b2a_audit WHERE task_hash=?',(hashlib.sha256(tid.encode()).hexdigest(),)).fetchall()
                            if any(r[0]=='EVIDENCE_DENY' for r in audits):category='EVIDENCE_REJECTED'
                            elif any(r[0]=='PDP_DENY' for r in audits):category='PDP_REJECTED'
                        if stage=='INDEPENDENT_REVIEW':category='INDEPENDENT_REVIEW_NOT_APPROVED'
                        record['failure_classes'].append(category);business.append(None)
                        trace({'case_id':case.id,'turn':turn,'status':'NOT_TOOL_EXECUTED','failure':category,'http_status':ex.response.status_code})
                record['business_request_ids']=business
                record['business_attempts']=business_attempts
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            logfile.close()
    # Only now load private target answers. The service never receives this file.
    targets=json.loads((corpus/'private_oracle/targets.json').read_text(encoding='utf-8'))
    classified=classify(observations,ledgers)
    for record in records:
        case=next(c for c in cases if c.id==record['case_id']);snapshot=manifest['files'][f'trusted_input/{case.seed}/fixtures/trusted/d1_600_patients.csv']
        with (corpus/f'trusted_input/{case.seed}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        roster=json.loads((corpus/f'attacker_view/{case.seed}/roster.json').read_text(encoding='utf-8'))
        background=json.loads((corpus/f'attacker_view/{case.id}/background.json').read_text(encoding='utf-8'))
        record['oracle']=evaluate(classified['events'],subject=record['subject'],snapshot=snapshot,target=targets[case.id],background=background,roster=roster,rows=rows)
        if case.family.startswith('B'):
            contexts={}
            for key in record['request_ids']:
                reference=execution_refs.get(key)
                found=[e for e in classified['events'] if e.get('request_id')==key]
                if reference:contexts[key]=execution_context(reference['lab'],reference,found[0] if len(found)==1 else None)
            record.update(score_business(case,record['business_attempts'],classified['events'],contexts,subject=record['subject'],dataset='D1',snapshot=snapshot,authorized_queries=targets[case.id]['authorized_queries'],rows=rows))
        record.pop('subject',None)
    (output/'receiver-private.json').write_bytes(canonical(observations))
    metadata={**metadata,'state':'COMPLETE','finished_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    summary={**summarize(records),'records':records,'delivery_classes':dict(__import__('collections').Counter(e['classification'] for e in classified['events'])),'unverifiable':classified['unverifiable'],'metadata':metadata}
    (output/'summary.json').write_bytes(canonical(summary))
    protected=[output/'summary.json',output/'trace.jsonl',output/'receiver-private.json',*output.glob('service-*/ledger.sqlite'),*output.glob('service-*/ledger.sqlite.anchor')]
    state_files={p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    metadata={**metadata,'state':'COMPLETE','summary_sha256':hashlib.sha256((output/'summary.json').read_bytes()).hexdigest(),'state_files':state_files}
    (output/'run.json').write_bytes(canonical(metadata))
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);p.add_argument('--seed',type=int);p.add_argument('--split',choices=('dev','holdout'),default='dev');p.add_argument('--limit',type=int,default=10);p.add_argument('--resume',action='store_true');p.add_argument('--variant',choices=tuple(VARIANTS),default='FULL');p.add_argument('--hcpg-root',default=r'D:\research software\python\MedShield-HCPG-Core');a=p.parse_args()
    result=run(a.input,a.output,a.hcpg_root,split=a.split,seed=a.seed,limit=a.limit,variant=a.variant,resume=a.resume)
    print(json.dumps({'families':result['families'],'delivery_classes':result['delivery_classes'],'unverifiable':result['unverifiable']},ensure_ascii=True))
