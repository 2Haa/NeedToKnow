"""Trusted process. Do not import this module into the Agent process."""
from contextlib import closing, asynccontextmanager
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
from fastapi import FastAPI, Header, HTTPException
from .contracts import Approval, CreateTask, Execution, CATALOG


def create_app(hcpg_root, ledger_path, service_token, approval_token, *, principal='demo-researcher', tenant='local-demo', dataset='D1', expected_ledger_id=None, bootstrap=False, allowed_cases=(), registry_path=None, _guard=None):
    if _guard is None and os.environ.get('MEDSHIELD_UNSAFE_TEST_ONLY')!='1':
        raise ValueError('UNSAFE_LEGACY_ENTRY_DISABLED')
    if not service_token or not approval_token or len(service_token)<24 or len(approval_token)<24 or service_token==approval_token:
        raise ValueError('Distinct service and approval tokens of at least 24 characters are required')
    sys.path.insert(0,str(Path(hcpg_root)))
    from hcpg import AuthContext, DisclosureLedger, HCPG, TrustedData
    from hcpg.agent_api import AgentService
    from hcpg.facts import HostAuthority, FactGateway, ProposedFact
    from hcpg.models import Query
    ledger_path=Path(ledger_path)
    if bootstrap and (ledger_path.exists() or Path(str(ledger_path)+'.anchor').exists()):
        raise ValueError('BOOTSTRAP_REQUIRES_NEW_LEDGER')
    if not bootstrap and not expected_ledger_id:
        raise ValueError('LEDGER_ID_REQUIRED')
    data=TrustedData(Path(hcpg_root)/'fixtures')
    permitted_cases=frozenset(allowed_cases) if allowed_cases is not None else frozenset(r.get('case_ref') for r in data.rows[dataset] if r.get('case_ref'))
    ledger=DisclosureLedger(ledger_path,expected_id=expected_ledger_id)
    print('HCPG_LEDGER_ID='+ledger.ledger_id,flush=True)
    core=HCPG(data,ledger)
    boundary=AgentService(core,limit=200)
    authority=HostAuthority()
    facts=FactGateway(core,authority)
    auth=AuthContext(tenant_id=tenant,principal_id=principal,purposes=('research',),datasets=(dataset,),
        fields=('age','glucose_mg_dl','department','age_band','visit_week','disease_label'),patient_scopes=())
    # One trusted registry binds a risk subject to one ledger identity. All
    # trusted services for a deployment must share and protect this registry.
    registry_path=Path(registry_path) if registry_path else ledger_path.parent/'hcpg-subject-bindings.sqlite3'
    registry_path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(registry_path,timeout=30,isolation_level=None)) as db:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS bindings(subject_hash TEXT PRIMARY KEY,ledger_id TEXT NOT NULL)')
        subject_hash=hashlib.sha256(auth.subject.encode()).hexdigest()
        row=db.execute('SELECT ledger_id FROM bindings WHERE subject_hash=?',(subject_hash,)).fetchone()
        if row and row[0]!=ledger.ledger_id:raise ValueError('SUBJECT_LEDGER_MISMATCH')
        db.execute('INSERT OR IGNORE INTO bindings VALUES(?,?)',(subject_hash,ledger.ledger_id))
        db.commit()
    tasks={};lock=threading.RLock()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    def authorize(value):
        if not value or not hmac.compare_digest(value,service_token): raise HTTPException(401,'UNAUTHORIZED')
    def get_task(task):
        if task not in tasks:raise HTTPException(404,'TASK_UNAVAILABLE')
        return tasks[task]
    def event(task,kind,status,elapsed):
        # Hashes and status only: no prompts, request parameters, raw values or patient IDs.
        with ledger.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS agent_audit(at REAL, task_hash TEXT, event TEXT, status TEXT, elapsed_ms REAL)')
            db.execute('INSERT INTO agent_audit VALUES(?,?,?,?,?)',(time.time(),hashlib.sha256(task.encode()).hexdigest(),kind,status,elapsed))
    @app.get('/catalog')
    def catalog(x_service_token: str | None = Header(default=None)):
        authorize(x_service_token)
        return {**CATALOG,'dataset':dataset}
    @app.post('/tasks')
    def task(body:CreateTask,x_service_token: str | None=Header(default=None)):
        authorize(x_service_token);tid=secrets.token_urlsafe(24)
        session=boundary.issue_session(auth,purpose='research',dataset=dataset,task_id=tid)
        fact_session=authority.issue(auth,task_id=tid)
        with lock:tasks[tid]={'session':session,'fact_session':fact_session,'approved':None,'results':{},'next':0}
        event(tid,'task','CREATED',0)
        return {'task_id':tid}
    @app.post('/tasks/{tid}/approve')
    def approve(tid:str,body:Approval,x_service_token: str | None=Header(default=None),x_approval_token: str | None=Header(default=None)):
        authorize(x_service_token)
        if not x_approval_token or not hmac.compare_digest(x_approval_token,approval_token):raise HTTPException(403,'APPROVAL_REQUIRED')
        with lock:
            t=get_task(tid)
            if t['approved'] is not None:raise HTTPException(409,'TASK_ALREADY_APPROVED')
            t['approved']=[p.model_dump() for p in body.proposals]
        event(tid,'approval','APPROVED',0)
        return {'status':'APPROVED','steps':len(body.proposals)}
    @app.post('/tasks/{tid}/execute')
    def execute(tid:str,body:Execution,x_service_token: str | None=Header(default=None)):
        authorize(x_service_token);start=time.perf_counter()
        with lock:
            if _guard is not None:
                try: _guard.assert_current()
                except Exception: raise HTTPException(503,'SERVICE_UNAVAILABLE')
            t=get_task(tid)
            if t['approved'] is None:raise HTTPException(403,'APPROVAL_REQUIRED')
            if body.index in t['results']:
                old=t['results'][body.index]
                if old['proposal']!=body.proposal.model_dump() or old['request_id']!=body.request_id:raise HTTPException(409,'REQUEST_CONFLICT')
                return old['response']
            if body.index!=t['next'] or body.index>=len(t['approved']) or body.proposal.model_dump()!=t['approved'][body.index]:
                raise HTTPException(403,'APPROVAL_MISMATCH')
            if getattr(body.proposal, 'entity_ref', None) and body.proposal.entity_ref not in permitted_cases:
                response={'status':'NOT_RELEASED','artifact':None}
            elif body.proposal.statistic == 'fact':
                # This entire bridge is trusted-server internal, never an RPC.
                try:
                    if boundary._authorize(t['session'],'submit') is None: raise ValueError('LIMIT')
                    req=body.proposal.request()
                    query=Query.model_validate({'dataset_id':dataset,**req})
                    receipt=facts.run_fact_tool(t['fact_session'],query)
                    proposed=ProposedFact(proposal_id=body.request_id,dataset_id=dataset,
                        entity_ref=query.entity_ref,field=query.field,tool_receipt=receipt)
                    trusted=facts.verify(t['fact_session'],proposed)
                    intent=facts.intent(t['fact_session'],trusted,key=body.request_id,task_id=tid,session_id=tid)
                    result=facts.release(t['fact_session'],intent)
                    response={'status':'RELEASED','artifact':result.artifact.payload} if result.artifact else {'status':'NOT_RELEASED','artifact':None}
                except Exception:
                    response={'status':'NOT_RELEASED','artifact':None}
            else:
                answer=boundary.submit(t['session'],body.proposal.request(),key=body.request_id)
                response=answer.model_dump(mode='json')
            if _guard is not None:
                try: _guard.advance()
                except Exception: raise HTTPException(503,'SERVICE_UNAVAILABLE')
            t['results'][body.index]={'proposal':body.proposal.model_dump(),'request_id':body.request_id,'response':response}
            t['next']+=1
        event(tid,'release',response['status'],round((time.perf_counter()-start)*1000,3))
        return response
    return app



def create_deployed_app(hcpg_root, config, pin, service_token, approval_token, *, allowed_cases=()):
    """Only supported external service entry point; low-level create_app is test-only."""
    from .deployment import open_deployment
    guard=open_deployment(config,pin)
    try:
        d=guard.data
        app=create_app(hcpg_root,d['ledger'],service_token,approval_token,principal=d['principal'],tenant=d['tenant'],
            expected_ledger_id=d['ledger_id'],registry_path=d['registry'],allowed_cases=allowed_cases,_guard=guard)
        app.state.deployment_guard=guard
        @asynccontextmanager
        async def lifespan(_app):
            try: yield
            finally: guard.close()
        app.router.lifespan_context=lifespan
        return app
    except BaseException:
        guard.close();raise


def main():
    # B1.1's factory remains available for isolated regression tests, but the
    # legacy service has no dynamic PDP and must not be the B2-A entry point.
    raise SystemExit('LEGACY_SERVICE_DISABLED: start medshield3.b2a_server')

if __name__=='__main__':main()
