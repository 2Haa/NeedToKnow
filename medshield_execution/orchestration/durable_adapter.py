"""Durable Adapter transport binding. Transport executes only on a trusted host.
This wrapper does not certify a transport or authorize release. Default registry
remains UNAVAILABLE until deployment evidence is supplied.
"""
import hashlib,json,sqlite3
from pathlib import Path
from .algorithms import OpaqueJob,BackendUnavailable
from .adapter_contract import EngineReceipt

class DurableBumbleBeeAdapter:
    def __init__(self,path,capability,transport):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.profile=capability;self.transport=transport
        if capability.algorithm_id not in ('bumblebee_baseline','bumblebee_lightweight'):raise ValueError('UNKNOWN_ALGORITHM')
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS adapter_jobs(job_id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,receipt TEXT NOT NULL)')
    def db(self):
        db=sqlite3.connect(self.path,timeout=30);db.execute('PRAGMA synchronous=FULL');return db
    def capability(self):return self.profile
    def _ready(self):
        if not (self.profile.installed and self.profile.executable and self.profile.verified):raise BackendUnavailable('ALGORITHM_UNAVAILABLE')
    def _validate(self,job_id,value):
        r=EngineReceipt.model_validate(value)
        if (r.job_id,r.algorithm_id,r.algorithm_version)!=(job_id,self.profile.algorithm_id,self.profile.version):raise ValueError('TRANSPORT_RECEIPT_MISMATCH')
        if r.state not in ('RUNNING','EXECUTION_UNCERTAIN','COMPLETED','FAILED','CANCELLED'):raise ValueError('INVALID_JOB_STATE')
        return r
    def _uncertain(self,job_id):
        return EngineReceipt(job_id=job_id,algorithm_id=self.profile.algorithm_id,algorithm_version=self.profile.version,state='EXECUTION_UNCERTAIN')
    def submit(self,job):
        # A task ID is never silently repurposed as a job ID.
        raise ValueError('USE_EXPLICIT_SUBMIT_BOUND')
    def submit_bound(self,job_id,job):
        self._ready();job=OpaqueJob.model_validate(job)
        fingerprint=hashlib.sha256(job.model_dump_json().encode()).hexdigest();initial=self._uncertain(job_id)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT fingerprint,receipt FROM adapter_jobs WHERE job_id=?',(job_id,)).fetchone()
            if old:
                if old[0]!=fingerprint:raise ValueError('IDEMPOTENCY_CONFLICT')
                return json.loads(old[1])
            db.execute('INSERT INTO adapter_jobs VALUES(?,?,?)',(job_id,fingerprint,initial.model_dump_json()))
        # Crash before/after dispatch stays uncertain. Never launch again on retry.
        try:r=self._validate(job_id,self.transport.start(job_id,job))
        except Exception:return initial.model_dump(mode='json')
        return self._save(job_id,r)
    def _read(self,job_id):
        with self.db() as db:row=db.execute('SELECT receipt FROM adapter_jobs WHERE job_id=?',(job_id,)).fetchone()
        if row is None:raise ValueError('UNKNOWN_JOB')
        return self._validate(job_id,json.loads(row[0]))
    def _save(self,job_id,r):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');old=self._validate(job_id,json.loads(db.execute('SELECT receipt FROM adapter_jobs WHERE job_id=?',(job_id,)).fetchone()[0]))
            if old.state in ('COMPLETED','FAILED','CANCELLED'):return old.model_dump(mode='json')
            db.execute('UPDATE adapter_jobs SET receipt=? WHERE job_id=?',(r.model_dump_json(),job_id))
        return r.model_dump(mode='json')
    def status(self,run_id):
        self._ready();old=self._read(run_id)
        if old.state in ('COMPLETED','FAILED','CANCELLED'):return old.model_dump(mode='json')
        try:r=self._validate(run_id,self.transport.status(run_id))
        except Exception:return old.model_dump(mode='json')
        return self._save(run_id,r)
    def cancel(self,run_id):
        self._ready();old=self._read(run_id)
        if old.state in ('COMPLETED','FAILED','CANCELLED'):return old.model_dump(mode='json')
        try:
            r=self._validate(run_id,self.transport.cancel(run_id))
            if r.state!='CANCELLED':raise ValueError('CANCELLATION_NOT_CONFIRMED')
        except Exception:return self._save(run_id,self._uncertain(run_id))
        return self._save(run_id,r)
