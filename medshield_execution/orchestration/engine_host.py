"""Trusted algorithm qualification and durable jobs. No output release or plaintext fallback."""
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pydantic import Field
from .models import Strict
from .algorithms import schedule, registry
from .adapter_contract import AuthorizedBinding, EngineReceipt

class AlgorithmRequirements(Strict):
    task_type: str
    operation: str
    model_id: str | None
    security: str
    max_absolute_error: float = Field(ge=0)
    input_format: str = "opaque_two_party_share_reference"
    workload_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    preference: str

def requirements(spec, step, workload_digest):
    if spec.status!="ready" or spec.unresolved_constraints or spec.population_constraints or spec.set_operations or spec.excluded_entity_refs:
        raise ValueError("UNRESOLVED_TASK")
    task=spec.tasks[step].as_plan(spec.snapshot_ref)
    if spec.privacy_minimum=="two_party_mpc" and task.required_security!="two_party_mpc":
        raise ValueError("NO_SECURITY_DOWNGRADE")
    return AlgorithmRequirements(task_type=task.task_type,operation=task.operation,model_id=task.model,
        security=task.required_security,max_absolute_error=task.accuracy_requirement.max_absolute_error,
        workload_digest=workload_digest,preference=task.latency_preference)

def select_engine(task, req, *, adapters=None, gate_verified=False):
    if (task.task_type,task.operation,task.model,task.required_security,task.accuracy_requirement.max_absolute_error,task.latency_preference)!=(
        req.task_type,req.operation,req.model_id,req.security,req.max_absolute_error,req.preference):
        raise ValueError("REQUIREMENTS_BINDING_MISMATCH")
    adapters=tuple(adapters if adapters is not None else registry())
    result=schedule(task,adapters=adapters,workload_digest=req.workload_digest,
                    gate_verified=gate_verified,input_format=req.input_format)
    result["input_checks"]=[{"algorithm_id":a.capability().algorithm_id,
                             "compatible":a.capability().input_format==req.input_format} for a in adapters]
    return result

class AdapterHost:
    """Private host only. verify_binding authenticates the full grant on every call.
    Timed-out work may continue; its slot and idempotency key remain charged.
    This is not a hard wall-clock interrupt and must not run in the Agent process.
    """
    def __init__(self,path,adapters,verify_binding,*,timeout=10.0):
        from frontend.config import require_external
        self.path=require_external(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.adapters={a.capability().algorithm_id:a for a in adapters}
        self.verify=verify_binding;self.timeout=timeout
        self.pool=ThreadPoolExecutor(max_workers=2)
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,binding TEXT NOT NULL,state TEXT NOT NULL,receipt TEXT)")

    def db(self):
        db=sqlite3.connect(self.path,timeout=5)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _binding(self,binding):
        binding=AuthorizedBinding.model_validate(binding)
        if not self.verify(binding):raise PermissionError("CURRENT_AUTHORIZATION_REQUIRED")
        adapter=self.adapters.get(binding.algorithm_id)
        if adapter is None:raise ValueError("ALGORITHM_UNAVAILABLE")
        capability=adapter.capability()
        if not(capability.installed and capability.executable and capability.verified):raise ValueError("ALGORITHM_UNAVAILABLE")
        if (capability.security_boundary!='two_party_secret_sharing' or
            capability.threat_model!='semi_honest_two_party' or (capability.security_bits or 0)<128 or
            capability.input_format!='opaque_two_party_share_reference' or
            binding.job.model_id not in capability.models or not capability.version or
            capability.benchmark is None or capability.benchmark.algorithm_version!=capability.version or
            capability.benchmark.workload_digest!=binding.workload_digest):
            raise ValueError('ENGINE_QUALIFICATION_REQUIRED')
        fingerprint=hashlib.sha256(binding.model_dump_json().encode()).hexdigest()
        return binding,adapter,fingerprint

    def submit(self,binding):
        binding,adapter,fp=self._binding(binding)
        bound_submit = getattr(adapter, "submit_bound", None)
        if binding.job_id != binding.job.task_id and not callable(bound_submit):
            raise ValueError("EXPLICIT_JOB_BINDING_REQUIRED")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT binding,state,receipt FROM jobs WHERE id=?",(binding.job_id,)).fetchone()
            if row:
                if row[0]!=fp:raise ValueError("IDEMPOTENCY_CONFLICT")
                return {"state":row[1],"receipt":json.loads(row[2]) if row[2] else None}
            if db.execute("SELECT count(*) FROM jobs WHERE state IN ('RUNNING','EXECUTION_UNCERTAIN')").fetchone()[0]>=2:
                raise ValueError("HOST_RESOURCE_BUDGET")
            db.execute("INSERT INTO jobs VALUES(?,?,?,NULL)",(binding.job_id,fp,"EXECUTION_UNCERTAIN"))
        # Durable uncertain marker precedes dispatch. No automatic retry after crash.
        if callable(bound_submit):
            future=self.pool.submit(bound_submit,binding.job_id,binding.job)
        else:
            future=self.pool.submit(adapter.submit,binding.job)
        try:
            receipt=EngineReceipt.model_validate(future.result(timeout=self.timeout))
            if receipt.job_id!=binding.job_id or receipt.algorithm_id!=binding.algorithm_id or receipt.algorithm_version!=adapter.capability().version:
                raise ValueError("INVALID_ENGINE_RECEIPT")
            return self._save(binding.job_id,receipt)
        except Exception:
            return {"state":"EXECUTION_UNCERTAIN","receipt":None}

    def _save(self,job_id,receipt):
        with self.db() as db:
            db.execute(
                "UPDATE jobs SET state=?,receipt=? WHERE id=? "
                "AND state NOT IN ('COMPLETED','CANCELLED','FAILED')",
                (receipt.state, receipt.model_dump_json(), job_id),
            )
            state, stored = db.execute("SELECT state,receipt FROM jobs WHERE id=?", (job_id,)).fetchone()
        return {"state": state, "receipt": json.loads(stored) if stored else None}

    def status(self,binding):
        binding,adapter,fp=self._binding(binding)
        with self.db() as db:
            row=db.execute("SELECT binding,state,receipt FROM jobs WHERE id=?",(binding.job_id,)).fetchone()
        if row is None or row[0]!=fp:raise ValueError("JOB_BINDING_MISMATCH")
        previous = {"state":row[1],"receipt":json.loads(row[2]) if row[2] else None}
        # Reconcile only the original durable job; never resubmit uncertain work.
        poll = getattr(adapter, "status", None)
        if row[1] not in ("RUNNING", "EXECUTION_UNCERTAIN") or not callable(poll):
            return previous
        try:
            receipt = EngineReceipt.model_validate(poll(binding.job_id))
            if (receipt.job_id != binding.job_id or receipt.algorithm_id != binding.algorithm_id
                    or receipt.algorithm_version != adapter.capability().version
                    or receipt.state not in ("RUNNING", "EXECUTION_UNCERTAIN", "COMPLETED", "FAILED", "CANCELLED")):
                raise ValueError("INVALID_STATUS_RECEIPT")
            # Authorization may have been revoked while polling the engine.
            self._binding(binding)
            return self._save(binding.job_id, receipt)
        except PermissionError:
            raise
        except Exception:
            return previous

    def cancel(self,binding):
        binding,adapter,fp=self._binding(binding)
        previous=self.status(binding)
        if previous["state"] in ("COMPLETED","CANCELLED","FAILED"):return previous
        try:
            receipt=EngineReceipt.model_validate(adapter.cancel(binding.job_id))
            if receipt.job_id!=binding.job_id or receipt.algorithm_id!=binding.algorithm_id or receipt.algorithm_version!=adapter.capability().version or receipt.state!="CANCELLED":
                raise ValueError("INVALID_CANCEL_RECEIPT")
            return self._save(binding.job_id,receipt)
        except Exception:return {"state":"EXECUTION_UNCERTAIN","receipt":None}
