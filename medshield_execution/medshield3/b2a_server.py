"""B2-A trusted PDP/PEP service. No low-trust caller can choose identity grants."""
from contextlib import asynccontextmanager
import argparse,hashlib,hmac,json,os,secrets,sys,threading,time
from pathlib import Path
from fastapi import FastAPI,Header,HTTPException,Request
from pydantic import TypeAdapter
from .authorization.contracts import ApprovalRequest,ExecutionRequest,TaskCreate,ReviewDecisionRequest,Proposal,GeneralizationConfirmation
from .authorization.directory import PinnedDirectory
from .authorization.migration import check_registered,subject_key
from .authorization.models import AuthorizationRequest,ResourceAttributes,TaskContext,Verdict
from .authorization.policy import decide,decide_task
from .deployment import open_deployment
from .authorization.audit import AuditSummaryGateway
from .authorization.evidence import EvidenceAuthority,EvidenceError
from .authorization.evidence_migration import verify_evidence_registration
from .authorization.review import ReviewStore,Binding,Reviewer,ReviewError
from .authorization.review_migration import verify_review_registration
from .generalization.planner import propose as propose_generalization,validate as validate_generalization


ALTERNATIVE_LIST_LIMIT=20
ALTERNATIVE_LIST_WINDOW=60
ALTERNATIVE_SUBJECT_LIMIT=32

def canonical(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')


def create_b2a_app(hcpg_root,config,deployment_pin,directory_path,directory_pin,approval_token,*,evidence_path=None,evidence_pin=None,review_secret=None,p0_config=None,p0_pin=None,semantic_review=None):
    if not approval_token or len(approval_token)<24:raise ValueError('APPROVAL_TOKEN_REQUIRED')
    if not evidence_path or not evidence_pin:raise ValueError('EVIDENCE_CONFIGURATION_REQUIRED')
    p0=None
    if p0_config is not None or p0_pin is not None:
        if not p0_config or not p0_pin:raise ValueError('P0_CONFIGURATION_REQUIRED')
        from .p0_config import P0Deployment
        p0=P0Deployment(p0_config,p0_pin,hcpg_root)
        for path in (config,directory_path,evidence_path):p0.require_external(path)
    guard=open_deployment(config,deployment_pin)
    try:
        directory=PinnedDirectory(directory_path,directory_pin);identity_data=check_registered(guard,directory)
        verify_evidence_registration(guard,evidence_pin,directory_pin)
        evidence=EvidenceAuthority(evidence_path,evidence_pin,deployment_pin,directory_pin,guard.data['registry'])
        review_key=verify_review_registration(guard,review_secret)
        if review_secret==approval_token or any(hmac.compare_digest(hashlib.sha256(review_secret.encode()).hexdigest(),s.credential_sha256) for s in identity_data.subjects):raise ValueError('REVIEW_SECRET_MUST_BE_DISTINCT')
        reviews=ReviewStore(guard.data['registry'],review_key,require_existing=True)
        approval_hash=hashlib.sha256(approval_token.encode()).hexdigest()
        if any(hmac.compare_digest(approval_hash,s.credential_sha256) for s in identity_data.subjects):raise ValueError('APPROVAL_MUST_BE_DISTINCT')
        if p0 is None:sys.path.insert(0,str(Path(hcpg_root)))
        from hcpg import AuthContext,DisclosureLedger,HCPG,TrustedData
        from hcpg.agent_api import AgentService
        from hcpg.models import Query
        from hcpg.facts import HostAuthority,FactGateway,ProposedFact
        if p0 is None:
            data=TrustedData(Path(hcpg_root)/'fixtures')
            ledger=DisclosureLedger(guard.data['ledger'],expected_id=guard.data['ledger_id'])
            core=HCPG(data,ledger)
        else:data,ledger,core=p0.initialize(guard)
        from orchestration.release_receipts import BoundReceipts, activated, task_evidence
        receipts = None
        if semantic_review is not None:
            if p0 is None:
                raise ValueError("EVCG_REQUIRES_PINNED_P0")
            from orchestration.evcg import protect
            receipts = BoundReceipts(ledger, approval_token, semantic_review.descriptor)
            core = protect(core, semantic_review, bound_receipts=receipts)
        elif activated(ledger):
            raise ValueError("EVCG_REQUIRED_FOR_ACTIVE_LEDGER")
        boundary=AgentService(core,limit=200)
        authority=HostAuthority();facts=FactGateway(core,authority)
        with ledger.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS b2a_audit(at REAL, subject_hash TEXT, task_hash TEXT, stage TEXT, outcome TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS b2b1_timing(at REAL, subject_hash TEXT, task_hash TEXT, stage TEXT, elapsed_ms REAL)')
        audit_key=hmac.new(approval_token.encode(),b'b2b2-audit-key-v1',hashlib.sha256).digest()
        audit_key_id=hashlib.sha256(audit_key).hexdigest()
        with ledger.tx() as db:
            old=db.execute("SELECT value FROM meta WHERE key='b2b2_audit_key_id'").fetchone()
            if old and old[0]!=audit_key_id:raise ValueError('AUDIT_KEY_MISMATCH')
            db.execute("INSERT OR IGNORE INTO meta VALUES('b2b2_audit_key_id',?)",(audit_key_id,))
        tasks={};review_tasks={};alternatives={};alternative_requests={};lock=threading.RLock()
        app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
        app.state.deployment_guard=guard
        app.state.evidence_authority=evidence
        if p0 is not None:
            @app.middleware('http')
            async def check_p0_continuity(request,call_next):
                try:
                    p0.assert_current()
                    with ledger.tx():pass
                except Exception:
                    from fastapi.responses import JSONResponse
                    return JSONResponse({'detail':'SERVICE_UNAVAILABLE'},status_code=503)
                return await call_next(request)
        @asynccontextmanager
        async def lifespan(_app):
            try:yield
            finally:guard.close()
        app.router.lifespan_context=lifespan

        def audit(subject,task_id,stage,outcome):
            with ledger.tx() as db:
                db.execute('INSERT INTO b2a_audit VALUES(?,?,?,?,?)',(time.time(),hashlib.sha256(subject_key(subject).encode()).hexdigest(),hashlib.sha256(task_id.encode()).hexdigest(),stage,outcome))
        def timing(subject,task_id,stage,elapsed_ms):
            with ledger.tx() as db:
                db.execute('INSERT INTO b2b1_timing VALUES(?,?,?,?,?)',(time.time(),hashlib.sha256(subject_key(subject).encode()).hexdigest(),hashlib.sha256(task_id.encode()).hexdigest(),stage,round(elapsed_ms,3)))
        def authenticate(credential):
            try:
                check_registered(guard,directory)
                subject=directory.authenticate(credential)
            except Exception:raise HTTPException(503,'SERVICE_UNAVAILABLE')
            if subject is None:raise HTTPException(401,'NOT_AUTHORIZED')
            return subject
        def task_for(tid,subject):
            t=tasks.get(tid)
            if not t or (t['context'].tenant_id,t['context'].principal_id)!=(subject.tenant_id,subject.principal_id):raise HTTPException(403,'NOT_AUTHORIZED')
            return t
        def resource(task,p):
            sens={'patient':'patient_sensitive','audit':'audit_redacted','fact':'case_qid','membership':'cohort_membership','histogram':'sensitive_distribution'}.get(p.statistic,'aggregate')
            cohort=getattr(p,'cohort',None)
            filters=tuple(sorted(cohort.model_dump(exclude_none=True))) if cohort is not None else ()
            return ResourceAttributes(dataset=task.dataset,snapshot=task.snapshot,operation=p.statistic,field=p.field,sensitivity=sens,entity_ref=getattr(p,'entity_ref',None),filter_fields=filters,cohort=cohort or {})
        def inspect_authorization(subject,task,p,stage,*,review_approved=False):
            tick=time.perf_counter();evidence_ok=True
            if task.template!='audit_review':
                try:
                    verify_evidence_registration(guard,evidence_pin,directory_pin)
                    record=tasks[task.task_id]
                    grant=next(g for g in subject.grants if g.template==task.template)
                    evidence.check(record['evidence_id'],subject,task,grant,resource(task,p))
                except Exception:
                    evidence_ok=False
            elif p.statistic!='audit' or p.field!='audit_status':
                evidence_ok=False
            verdict=decide(AuthorizationRequest(subject=subject,task=task,resource=resource(task,p),now=time.time()),review_approved=review_approved)
            timing(subject,task.task_id,'PDP',(time.perf_counter()-tick)*1000)
            audit(subject,task.task_id,stage,'PDP_'+verdict.verdict.value)
            if not evidence_ok:audit(subject,task.task_id,stage,'EVIDENCE_DENY')
            return verdict if evidence_ok else None
        def authorize_proposal(subject,task,p,stage,*,review_approved=False):
            decision=inspect_authorization(subject,task,p,stage,review_approved=review_approved)
            return decision is not None and decision.verdict==Verdict.ALLOW
        def auth_for(subject,task):
            grant=next((g for g in subject.grants if g.template==task.template),None)
            if grant is None:raise ValueError('GRANT_MISSING')
            now=time.time();case_refs={r.case_ref for r in subject.patient_relationships if r.active and r.consent and r.expires_at>now}
            scopes=tuple(row['patient_id'] for row in data.rows[task.dataset] if row.get('case_ref') in case_refs)
            return AuthContext(tenant_id=subject.tenant_id,principal_id=subject.principal_id,purposes=(task.purpose,),datasets=(task.dataset,),fields=grant.fields,patient_scopes=scopes)
        def approval_digest(task,proposals,evidence_digest):
            value={'task':task.model_dump(mode='json'),'proposals':proposals,'evidence_digest':evidence_digest}
            return hmac.new(approval_token.encode(),canonical(value),hashlib.sha256).hexdigest()
        def discard_unapproved_task(tid,subject):
            # Remove live capability state. Evidence bindings remain immutable.
            t=tasks.pop(tid,None)
            if t is None:return
            try:boundary.revoke(t['token'])
            except Exception:pass
            try:authority.revoke(t['fact_token'])
            except Exception:pass
            if t['review_id']:
                review_tasks.pop(t['review_id'],None)
                try:reviews.cancel(t['review_id'],t['review_binding'])
                except Exception:pass  # An orphan review cannot restore a removed task.
            try:audit(subject,tid,'TASK','ABORTED')
            except Exception:pass
        def alternative_list_budget(subject):
            # Tasks/candidates never survive restart, so this budget has the same
            # lifetime; no restart can make old IDs valid again.
            key=subject_key(subject);now=time.monotonic()
            recent=[t for t in alternative_requests.get(key,()) if t>now-ALTERNATIVE_LIST_WINDOW]
            alternative_requests[key]=recent
            if len(recent)>=ALTERNATIVE_LIST_LIMIT:raise HTTPException(429,'TASK_UNAVAILABLE')
            recent.append(now)
        @app.get('/v2/catalog')
        def catalog(x_demo_credential: str|None=Header(default=None)):
            authenticate(x_demo_credential)
            result = {'operations':['count','sum','mean','patient','fact','membership','histogram'],'datasets':['D0','D1'],'release_gate':'HCPG'}
            if receipts is not None:
                try:
                    with ledger.tx() as db:
                        receipts._policy(db)
                except Exception:
                    raise HTTPException(503, "SERVICE_UNAVAILABLE") from None
                result["semantic_gate"] = "EVCG_FORMAL_v1"
            return result
        @app.post('/v2/tasks')
        def create_task(body:TaskCreate,x_demo_credential: str|None=Header(default=None)):
            with lock:
                subject=authenticate(x_demo_credential)
                now=time.time()
                for old_tid in [key for key,value in tasks.items() if value['context'].expires_at<=now]:
                    boundary.revoke(tasks[old_tid]['token']);authority.revoke(tasks[old_tid]['fact_token']);del tasks[old_tid]
                if len(tasks)>=1024 or sum((v['context'].tenant_id,v['context'].principal_id)==(subject.tenant_id,subject.principal_id) for v in tasks.values())>=64:
                    raise HTTPException(429,'TASK_UNAVAILABLE')
                grants=[g for g in subject.grants if g.template==body.template]
                if len(grants)!=1:raise HTTPException(403,'NOT_AUTHORIZED')
                g=grants[0];now=time.time()
                if now>=g.expires_at or g.role not in subject.roles or g.purpose not in subject.authorized_purposes or g.dataset not in subject.permitted_datasets:raise HTTPException(403,'NOT_AUTHORIZED')
                tid=secrets.token_urlsafe(24)
                task=TaskContext(task_id=tid,session_id=body.session_id,tenant_id=subject.tenant_id,principal_id=subject.principal_id,template=g.template,role=g.role,purpose=g.purpose,dataset=g.dataset,snapshot=data.snapshots[g.dataset],required_fields=g.fields,necessity_ref=g.necessity_ref,expires_at=min(g.expires_at,now+300),policy_version=subject.policy_version)
                task_verdict=decide_task(subject,task,now)
                audit(subject,tid,'TASK_PDP','PDP_'+task_verdict.verdict.value)
                if task_verdict.verdict!=Verdict.ALLOW:raise HTTPException(403,'NOT_AUTHORIZED')
                auth=auth_for(subject,task)
                token=boundary.issue_session(auth,purpose=task.purpose,dataset=task.dataset,task_id=tid)
                if boundary._authorize(token,'task') is None:
                    boundary.revoke(token);raise HTTPException(403,'NOT_AUTHORIZED')
                evidence_id=None;evidence_digest=''
                if task.template!='audit_review':
                    try:
                        verify_evidence_registration(guard,evidence_pin,directory_pin)
                        selected,task=evidence.bind_first_bounded(subject,task,g,now=now)
                        evidence_id=selected.evidence_id
                        evidence_digest=hashlib.sha256(canonical({'record':selected.model_dump(mode='json'),'catalog_pin':evidence_pin})).hexdigest()
                    except Exception:
                        boundary.revoke(token)
                        audit(subject,tid,'TASK_EVIDENCE','EVIDENCE_DENY')
                        raise HTTPException(403,'NOT_AUTHORIZED')
                fact_token=None
                try:
                    fact_token=authority.issue(auth,task_id=tid)
                    tasks[tid]={'context':task,'token':token,'fact_token':fact_token,'evidence_id':evidence_id,'evidence_digest':evidence_digest,'proposals':None,'signature':None,'results':{},'next':0,'review_id':None,'review_binding':None,'review_consumed':False}
                    audit(subject,tid,'TASK','CREATED')
                    return {'task_id':tid}
                except Exception:
                    # A binding already committed here cannot safely be reclaimed.
                    tasks.pop(tid,None);boundary.revoke(token)
                    if fact_token is not None:authority.revoke(fact_token)
                    raise HTTPException(503,'SERVICE_UNAVAILABLE')
        @app.post('/v2/tasks/{tid}/approve')
        def approve(tid:str,body:ApprovalRequest,x_demo_credential: str|None=Header(default=None),x_approval_token: str|None=Header(default=None)):
            with lock:
                subject=authenticate(x_demo_credential);t=task_for(tid,subject);task=t['context']
                if not x_approval_token or not hmac.compare_digest(x_approval_token,approval_token):raise HTTPException(403,'NOT_AUTHORIZED')
                if t['proposals'] is not None:raise HTTPException(409,'TASK_UNAVAILABLE')
                if boundary._authorize(t['token'],'approval') is None:raise HTTPException(403,'NOT_AUTHORIZED')
                decisions=[inspect_authorization(subject,task,p,'APPROVAL') for p in body.proposals]
                if any(d is None or d.verdict not in (Verdict.ALLOW,Verdict.REVIEW) or (d.verdict==Verdict.REVIEW and d.reason!='EXTRA_INDEPENDENT_APPROVAL') for d in decisions):raise HTTPException(403,'NOT_AUTHORIZED')
                proposals=[p.model_dump(mode='json') for p in body.proposals]
                requires_review=any(d.verdict==Verdict.REVIEW for d in decisions)
                if requires_review:
                    if len(proposals)!=1 or task.template=='audit_review':raise HTTPException(403,'NOT_AUTHORIZED')
                    try:
                        verify_review_registration(guard,review_secret)
                        binding=Binding(tenant_id=task.tenant_id,principal_id=task.principal_id,task_id=tid,template=task.template,purpose=task.purpose,
                            plan_digest=hashlib.sha256(canonical(proposals)).hexdigest(),evidence_digest=t['evidence_digest'],policy_version=task.policy_version.value,
                            revocation_version=task.policy_version.revocation_version,expires_at=task.expires_at)
                        rid=reviews.create(binding,pdp_decision='REVIEW',review_reason='EXTRA_INDEPENDENT_APPROVAL')
                    except Exception:raise HTTPException(503,'SERVICE_UNAVAILABLE')
                    t['review_id']=rid;t['review_binding']=binding;review_tasks[rid]=tid
                t['proposals']=proposals;t['signature']=approval_digest(task,proposals,t['evidence_digest'])
                audit(subject,tid,'APPROVAL','PENDING_REVIEW' if requires_review else 'APPROVED')
                if requires_review:return {'status':'PENDING_REVIEW','review_id':rid,'steps':1}
                return {'status':'APPROVED','steps':len(proposals)}
        @app.post('/v2/tasks/{tid}/alternatives')
        def list_alternatives(tid:str,x_demo_credential: str|None=Header(default=None)):
            # The list is a function of the already-approved public plan only.
            # It is intentionally independent of the result or HCPG decision.
            with lock:
                subject=authenticate(x_demo_credential);t=task_for(tid,subject);task=t['context']
                if time.time()>=task.expires_at or not t['proposals'] or len(t['proposals'])!=1:raise HTTPException(403,'NOT_AUTHORIZED')
                if not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')
                alternative_list_budget(subject)
                # Recheck evidence and ordinary PDP without depending on result state.
                source=TypeAdapter(Proposal).validate_python(t['proposals'][0])
                d=inspect_authorization(subject,task,source,'ALTERNATIVE_SOURCE')
                if d is None or d.verdict not in (Verdict.ALLOW,Verdict.REVIEW):raise HTTPException(403,'NOT_AUTHORIZED')
                now=time.time()
                for k in [k for k,v in alternatives.items() if v['plan'].expires_at<=now]:del alternatives[k]
                existing=next((k for k,v in alternatives.items() if v['plan'].original_task_id==tid),None)
                if existing is None and (len(alternatives)>=1024 or sum((v['plan'].tenant_id,v['plan'].principal_id)==(subject.tenant_id,subject.principal_id) for v in alternatives.values())>=ALTERNATIVE_SUBJECT_LIMIT):raise HTTPException(429,'TASK_UNAVAILABLE')
                plan=propose_generalization(source.model_dump(mode='json'),task_id=tid,tenant_id=task.tenant_id,
                    principal_id=task.principal_id,purpose=task.purpose,dataset=task.dataset,snapshot=task.snapshot,
                    expires_at=task.expires_at,now=now)
                if plan is None:return {'alternatives':[]}
                aid=existing or secrets.token_urlsafe(32)
                if existing is None:alternatives[aid]={'plan':plan,'state':'PENDING','result':None,'failure_status':None}
                return {'alternatives':[{'id':aid,'rule':'date_to_month_v1',
                    'original':plan.original.model_dump(mode='json',exclude_none=True),
                    'alternative':plan.alternative.model_dump(mode='json',exclude_none=True),
                    'notice':'原请求为精确日期统计；替代请求为整月统计，两者语义不同。替代请求尚未执行和安全检查。'}]}
        @app.post('/v2/alternatives/{aid}/confirm')
        def confirm_alternative(aid:str,body:GeneralizationConfirmation,x_demo_credential: str|None=Header(default=None),x_approval_token: str|None=Header(default=None)):
            with lock:
                subject=authenticate(x_demo_credential);entry=alternatives.get(aid)
                if not entry or not x_approval_token or not hmac.compare_digest(x_approval_token,approval_token):raise HTTPException(403,'NOT_AUTHORIZED')
                plan=entry['plan'];t=task_for(plan.original_task_id,subject);task=t['context']
                if (plan.tenant_id,plan.principal_id,plan.dataset,plan.snapshot,plan.purpose)!=(subject.tenant_id,subject.principal_id,task.dataset,task.snapshot,task.purpose):raise HTTPException(403,'NOT_AUTHORIZED')
                if not validate_generalization(plan,now=time.time()) or not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')
                if entry['state']=='FAILED':
                    status=entry['failure_status']
                    raise HTTPException(status,'SERVICE_UNAVAILABLE' if status==503 else 'NOT_AUTHORIZED' if status==403 else 'TASK_UNAVAILABLE')
                if entry['state'] not in ('PENDING','SUCCEEDED'):raise HTTPException(503,'SERVICE_UNAVAILABLE')
                new_id=None
                try:
                    source=TypeAdapter(Proposal).validate_python(t['proposals'][0])
                    decision=inspect_authorization(subject,task,source,'ALTERNATIVE_CONFIRM')
                    if decision is None or decision.verdict not in (Verdict.ALLOW,Verdict.REVIEW):raise HTTPException(403,'NOT_AUTHORIZED')
                    # Pure policy preflight: no tools, ledger writes, evidence binding
                    # or task creation. This is neither a grant nor a release check.
                    preflight=decide(AuthorizationRequest(subject=subject,task=task,resource=resource(task,plan.alternative),now=time.time()))
                    if preflight.verdict!=Verdict.ALLOW and not (preflight.verdict==Verdict.REVIEW and preflight.reason=='EXTRA_INDEPENDENT_APPROVAL'):raise HTTPException(403,'NOT_AUTHORIZED')
                    if entry['state']=='SUCCEEDED':
                        task_for(entry['result']['task_id'],subject)
                        return entry['result']
                    entry['state']='CONFIRMING'
                    # Final evidence/approval/PDP/REVIEW are still authoritative.
                    created=create_task(TaskCreate(session_id=task.session_id,template=task.template),x_demo_credential)
                    new_id=created['task_id']
                    confirmation=approve(new_id,ApprovalRequest(proposals=[plan.alternative]),x_demo_credential,x_approval_token)
                    result={'task_id':new_id,'status':confirmation['status'],'proposal':plan.alternative.model_dump(mode='json')}
                    if 'review_id' in confirmation:result['review_id']=confirmation['review_id']
                    entry['result']=result;entry['state']='SUCCEEDED'
                    return result
                except Exception as ex:
                    # Terminal failures are sticky for this owner/ID. A timeout
                    # cannot lead to a second task or restore a used evidence ID.
                    entry['state']='FAILED'
                    entry['failure_status']=ex.status_code if isinstance(ex,HTTPException) and ex.status_code in (403,429,503) else 503
                    if new_id is not None:discard_unapproved_task(new_id,subject)
                    status=entry['failure_status']
                    raise HTTPException(status,'SERVICE_UNAVAILABLE' if status==503 else 'NOT_AUTHORIZED' if status==403 else 'TASK_UNAVAILABLE')
        def review_access(rid,reviewer):
            tid=review_tasks.get(rid);t=tasks.get(tid) if tid else None
            if not t or not t['proposals'] or t['review_id']!=rid:raise HTTPException(403,'NOT_AUTHORIZED')
            task=t['context']
            if time.time()>=task.expires_at:
                try:verify_review_registration(guard,review_secret);reviews.get(rid)
                except Exception:pass
                raise HTTPException(403,'NOT_AUTHORIZED')
            if reviewer.tenant_id!=task.tenant_id or reviewer.principal_id==task.principal_id or 'privacy_reviewer' not in reviewer.roles:raise HTTPException(403,'NOT_AUTHORIZED')
            proposal=TypeAdapter(Proposal).validate_python(t['proposals'][0]);now=time.time()
            cohort=getattr(proposal,'cohort',None)
            allowed=any(scope.template==task.template and scope.purpose==task.purpose and scope.dataset==task.dataset and now<scope.expires_at
                and proposal.statistic in scope.operations and proposal.field in scope.fields
                and (not getattr(proposal,'entity_ref',None) or proposal.entity_ref in scope.permitted_case_refs)
                and (proposal.statistic not in ('count','sum','mean','membership','histogram') or cohort in scope.permitted_cohorts)
                for scope in reviewer.reviewer_scopes)
            if not allowed:raise HTTPException(403,'NOT_AUTHORIZED')
            if not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')
            try:
                verify_review_registration(guard,review_secret)
                current=directory.read()
                applicant=next(s for s in current.subjects if (s.tenant_id,s.principal_id)==(task.tenant_id,task.principal_id))
                decision=inspect_authorization(applicant,task,proposal,'REVIEW_RECHECK')
                if decision is None or decision.verdict!=Verdict.REVIEW or decision.reason!='EXTRA_INDEPENDENT_APPROVAL':raise ValueError('REVIEW_NO_LONGER_VALID')
            except Exception:raise HTTPException(403,'NOT_AUTHORIZED')
            return tid,t,task,proposal
        @app.get('/v2/reviews/{rid}')
        def review_details(rid:str,x_demo_credential: str|None=Header(default=None)):
            with lock:
                reviewer=authenticate(x_demo_credential);tid,t,task,proposal=review_access(rid,reviewer)
                try:status=reviews.get(rid)['state']
                except Exception:raise HTTPException(503,'SERVICE_UNAVAILABLE')
                return {'status':status,'request':{'template':task.template,'purpose':task.purpose,'dataset':task.dataset,
                    'proposal':proposal.model_dump(mode='json'),'plan_digest':t['review_binding'].plan_digest,'expires_at':task.expires_at}}
        @app.post('/v2/reviews/{rid}/decision')
        def review_decision(rid:str,body:ReviewDecisionRequest,x_demo_credential: str|None=Header(default=None)):
            with lock:
                reviewer=authenticate(x_demo_credential);tid,t,task,proposal=review_access(rid,reviewer)
                identity=Reviewer(reviewer.tenant_id,reviewer.principal_id,(task.template,),(task.purpose,),True)
                try:state=reviews.decide(rid,identity,approve=body.approve)
                except ReviewError:raise HTTPException(409,'REVIEW_UNAVAILABLE')
                audit(reviewer,tid,'INDEPENDENT_REVIEW',state)
                return {'status':state}
        @app.post('/v2/tasks/{tid}/cancel-review')
        def cancel_review(tid:str,x_demo_credential: str|None=Header(default=None)):
            with lock:
                subject=authenticate(x_demo_credential);t=task_for(tid,subject)
                if not t['review_id'] or t['review_consumed']:raise HTTPException(409,'REVIEW_UNAVAILABLE')
                try:
                    verify_review_registration(guard,review_secret)
                    reviews.cancel(t['review_id'],t['review_binding'])
                except Exception:raise HTTPException(409,'REVIEW_UNAVAILABLE')
                audit(subject,tid,'INDEPENDENT_REVIEW','CANCELLED')
                return {'status':'CANCELLED'}
        @app.get('/v2/tasks/{tid}/audit-summary')
        def audit_summary(tid:str,request:Request,x_demo_credential: str|None=Header(default=None)):
            with lock:
                subject=authenticate(x_demo_credential);t=task_for(tid,subject);task=t['context']
                if request.query_params:return {'status':'NOT_RELEASED','artifact':None}
                if t['proposals'] is None or not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')
                if len(t['proposals'])!=1 or t['proposals'][0]!={'statistic':'audit','field':'audit_status'}:raise HTTPException(403,'NOT_AUTHORIZED')
                if boundary._authorize(t['token'],'audit_summary') is None:return {'status':'NOT_RELEASED','artifact':None}
                def resolve(_opaque):
                    fresh=authenticate(x_demo_credential)
                    return fresh,task_for(tid,fresh)['context']
                gateway=AuditSummaryGateway(ledger,resolve,lambda:check_registered(guard,directory),audit_key=audit_key)
                artifact=gateway.release(tid)
                audit(subject,tid,'AUDIT_SUMMARY','RELEASED' if artifact else 'NOT_RELEASED')
                return {'status':'RELEASED','artifact':artifact.model_dump(mode='json')} if artifact else {'status':'NOT_RELEASED','artifact':None}
        def delivery_verified(subject, task, body, task_record, artifact):
            if receipts is None or artifact is None:
                return True
            try:
                return receipts.check_delivery(subject_key(subject), task.task_id, body.request_id,
                                               task_record["evidence_digest"], artifact)
            except Exception:
                return False

        @app.post('/v2/tasks/{tid}/execute')
        def execute(tid:str,body:ExecutionRequest,x_demo_credential: str|None=Header(default=None)):
            started=time.perf_counter()
            with lock:
                subject=authenticate(x_demo_credential);t=task_for(tid,subject);task=t['context']
                proposal=body.proposal.model_dump(mode='json')
                if t['proposals'] is None or not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')
                if body.index>=len(t['proposals']) or proposal!=t['proposals'][body.index]:raise HTTPException(403,'NOT_AUTHORIZED')
                if boundary._authorize(t['token'],'submit') is None:return {'status':'NOT_RELEASED','artifact':None}
                if t['review_id']:
                    try:
                        verify_review_registration(guard,review_secret)
                        state=reviews.get(t['review_id'])['state']
                        expected='CONSUMED' if t['review_consumed'] else 'APPROVED'
                        if state!=expected:return {'status':'NOT_RELEASED','artifact':None}
                    except Exception:return {'status':'NOT_RELEASED','artifact':None}
                decision=inspect_authorization(subject,task,body.proposal,'PRE_TOOL',review_approved=t['review_consumed'])
                if decision is None:return {'status':'NOT_RELEASED','artifact':None}
                if decision.verdict==Verdict.REVIEW and decision.reason=='EXTRA_INDEPENDENT_APPROVAL' and t['review_id'] and not t['review_consumed']:
                    try:
                        verify_review_registration(guard,review_secret)
                        def recheck(_binding):
                            fresh=authenticate(x_demo_credential)
                            checked=inspect_authorization(fresh,task,body.proposal,'POST_REVIEW',review_approved=True)
                            return checked.verdict.value if checked is not None else 'DENY'
                        reviews.consume(t['review_id'],t['review_binding'],pdp_recheck=recheck)
                        t['review_consumed']=True;audit(subject,tid,'INDEPENDENT_REVIEW','CONSUMED')
                        decision=inspect_authorization(subject,task,body.proposal,'PRE_TOOL_RECHECK',review_approved=True)
                    except Exception:return {'status':'NOT_RELEASED','artifact':None}
                if decision is None or decision.verdict!=Verdict.ALLOW:return {'status':'NOT_RELEASED','artifact':None}
                if body.index in t['results']:
                    old=t['results'][body.index]
                    if old['request_id']!=body.request_id:raise HTTPException(409,'REQUEST_CONFLICT')
                    # Revalidate immediately before delivering an idempotent cached artifact.
                    fresh=authenticate(x_demo_credential)
                    if not authorize_proposal(fresh,task,body.proposal,'PRE_CACHE',review_approved=t['review_consumed']):return {'status':'NOT_RELEASED','artifact':None}
                    if not delivery_verified(fresh, task, body, t, old['response']['artifact']):
                        audit(subject,tid,'EVCG_RECEIPT','NOT_VERIFIED')
                        return {'status':'NOT_RELEASED','artifact':None}
                    return old['response']
                if body.index!=t['next']:raise HTTPException(403,'NOT_AUTHORIZED')
                # Audit-status output has not yet been modeled as a HCPG disclosure.
                # Review it rather than releasing an unchecked nonclinical artifact.
                if body.proposal.statistic=='audit':
                    audit(subject,tid,'COVERAGE','REVIEW')
                    return {'status':'NOT_RELEASED','artifact':None}
                response={'status':'NOT_RELEASED','artifact':None};hcpg_outcome='HCPG_UNAVAILABLE'
                try:
                    auth=auth_for(subject,task)
                    query=Query.model_validate({'dataset_id':task.dataset,**body.proposal.request()})
                    tick=time.perf_counter()
                    if query.statistic=='fact':
                        # FactGateway currently supports only research purpose.
                        if task.purpose!='research':raise ValueError('FACT_PURPOSE_UNSUPPORTED')
                        receipt=facts.run_fact_tool(t['fact_token'],query)
                        proposed=ProposedFact(proposal_id=body.request_id,dataset_id=task.dataset,entity_ref=query.entity_ref,field=query.field,tool_receipt=receipt)
                        trusted=facts.verify(t['fact_token'],proposed)
                        if trusted.snapshot_id!=task.snapshot:raise ValueError('SNAPSHOT_MISMATCH')
                        intent=facts.intent(t['fact_token'],trusted,key=body.request_id,task_id=tid,purpose=task.purpose,session_id=task.session_id)
                    else:
                        intent=data.prepare(auth,query,purpose=task.purpose,session=task.session_id,key=body.request_id,task_id=tid)
                    timing(subject,tid,'TRUSTED_TOOL',(time.perf_counter()-tick)*1000)
                    # Recheck after candidate preparation and before HCPG release.
                    fresh=authenticate(x_demo_credential)
                    if not authorize_proposal(fresh,task,body.proposal,'PRE_RELEASE',review_approved=t['review_consumed']):raise ValueError('AUTH_CHANGED')
                    tick=time.perf_counter()
                    evidence_scope = task_evidence.set(t['evidence_digest'])
                    try:
                        if query.statistic=='fact':
                            result=facts.release(t['fact_token'],intent)
                            artifact=result.artifact.payload if result.artifact is not None else None
                        else:
                            result=core.release(intent,auth)
                            artifact=result.artifact
                    finally:
                        task_evidence.reset(evidence_scope)
                    if not delivery_verified(fresh, task, body, t, artifact):
                        audit(subject,tid,'EVCG_RECEIPT','NOT_VERIFIED')
                        artifact = None
                    timing(subject,tid,'HCPG',(time.perf_counter()-tick)*1000)
                    hcpg_outcome='HCPG_'+result.decision.verdict.value
                    if artifact is not None:response={'status':'RELEASED','artifact':artifact}
                except HTTPException:raise
                except Exception:pass
                try:guard.advance()
                except Exception:raise HTTPException(503,'SERVICE_UNAVAILABLE')
                fresh=authenticate(x_demo_credential)
                if not authorize_proposal(fresh,task,body.proposal,'POST_RELEASE',review_approved=t['review_consumed']):response={'status':'NOT_RELEASED','artifact':None}
                audit(subject,tid,'HCPG',hcpg_outcome)
                if receipts is not None:
                    try:
                        privacy = receipts.public_status(subject_key(fresh), tid, body.request_id,
                            t["evidence_digest"], response["status"] == "RELEASED")
                    except Exception:
                        privacy = None
                    if privacy is not None:
                        response["privacy"] = privacy
                t['results'][body.index]={'request_id':body.request_id,'response':response};t['next']+=1
                timing(subject,tid,'END_TO_END',(time.perf_counter()-started)*1000)
                return response
        return app
    except BaseException:
        guard.close();raise


def main(*, semantic_review=None):
    p=argparse.ArgumentParser()
    p.add_argument('--hcpg-root',required=True);p.add_argument('--deployment-config',required=True);p.add_argument('--directory',required=True);p.add_argument('--evidence-catalog',required=True);p.add_argument('--port',type=int,default=8765)
    p.add_argument('--p0-config')
    args=p.parse_args()
    p0_pin=os.environ.get('MEDSHIELD_P0_PIN')
    if os.environ.get('MEDSHIELD_P0_REQUIRED')=='1' and not args.p0_config:raise ValueError('P0_CONFIGURATION_REQUIRED')
    listener=None
    import uvicorn
    try:
        if args.p0_config or p0_pin:
            if args.port!=8765:raise ValueError('P0_PORT_MUST_BE_8765')
            import socket
            listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            listener.bind(('127.0.0.1',args.port));listener.listen(128)
        app=create_b2a_app(args.hcpg_root,args.deployment_config,os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),args.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),os.environ.get('MEDSHIELD_APPROVAL_TOKEN',''),evidence_path=args.evidence_catalog,evidence_pin=os.environ.get('MEDSHIELD_EVIDENCE_PIN',''),review_secret=os.environ.get('MEDSHIELD_REVIEW_SECRET',''),p0_config=args.p0_config,p0_pin=p0_pin,semantic_review=semantic_review)
        if listener is None:uvicorn.run(app,host='127.0.0.1',port=args.port,workers=1,access_log=False,log_level='warning')
        else:uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=args.port,workers=1,access_log=False,log_level='warning')).run(sockets=[listener])
    finally:
        if listener is not None:listener.close()

if __name__=='__main__':main()
