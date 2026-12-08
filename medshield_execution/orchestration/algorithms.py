"""Host registry. Absent crypto backends never manufacture data or metrics."""
from typing import Protocol
from pydantic import Field
from .models import Strict,TaskPlan

class Benchmark(Strict):
    algorithm_version:str
    workload_digest:str
    evidence_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
    p95_ms:float=Field(ge=0)
    peak_memory_bytes:int=Field(ge=0)
    communication_bytes:int=Field(ge=0)

class Capability(Strict):
    algorithm_id:str
    installed:bool=False
    executable:bool=False
    verified:bool=False
    version:str|None=None
    task_types:tuple[str,...]=()
    operations:tuple[str,...]=()
    models:tuple[str,...]=()
    input_format:str='UNCONNECTED_OPAQUE_SECRET_SHARE_HANDLE'
    output_format:str='UNCONNECTED_APPROVED_RESULT_HANDLE'
    security_boundary:str='NOT_INTEGRATED'
    threat_model:str='NOT_VERIFIED'
    security_bits:int|None=None
    max_absolute_error:float|None=None
    benchmark:Benchmark|None=None
    availability:str='UNAVAILABLE'

class OpaqueJob(Strict):
    task_id:str
    plan_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
    input_handle:str
    trusted_gate_receipt:str
    model_id:str

class BackendUnavailable(Exception):pass

class AlgorithmAdapter(Protocol):
    def capability(self)->Capability:...
    def submit(self,job:OpaqueJob)->dict:...
    def status(self,run_id:str)->dict:...
    def cancel(self,run_id:str)->dict:...

class BumbleBeeBaselineAdapter:
    algorithm_id='bumblebee_baseline'
    def capability(self):return Capability(algorithm_id=self.algorithm_id)
    def submit(self,job):raise BackendUnavailable('ALGORITHM_UNAVAILABLE')
    def status(self,run_id):raise BackendUnavailable('ALGORITHM_UNAVAILABLE')
    def cancel(self,run_id):raise BackendUnavailable('ALGORITHM_UNAVAILABLE')
    def prepare(self,job):raise BackendUnavailable('ALGORITHM_UNAVAILABLE')
    def metrics(self,run_id):raise BackendUnavailable('NO_MEASURED_RUN')

class LightweightBumbleBeeAdapter(BumbleBeeBaselineAdapter):
    algorithm_id='bumblebee_lightweight'

def registry():return (BumbleBeeBaselineAdapter(),LightweightBumbleBeeAdapter())

def schedule(task:TaskPlan,*,adapters=None,workload_digest=None,gate_verified=False,input_format=None):
    # This is route eligibility, never authorization or an HCPG override.
    if task.required_security=='trusted_service' and task.operation!='inference':
        return {'status':'TRUSTED_SERVICE_REQUIRED','algorithm_id':'trusted_http_statistics','reason':'EXISTING_AUTHORIZATION_AND_HCPG_REQUIRED','security_gate':'NOT_YET_EXECUTED','crypto_execution':False}
    checks=[];qualified=[]
    for adapter in (adapters if adapters is not None else registry()):
        c=adapter.capability();reasons=[]
        if input_format is not None and c.input_format!=input_format:reasons.append("INPUT_FORMAT_NOT_VALIDATED")
        if not (c.installed and c.executable and c.verified):reasons.append('UNAVAILABLE')
        if task.task_type not in c.task_types or task.operation not in c.operations or (task.model and task.model not in c.models):reasons.append('TASK_NOT_VALIDATED')
        if c.security_boundary!='two_party_secret_sharing' or c.threat_model!='semi_honest_two_party' or (c.security_bits or 0)<128:reasons.append('SECURITY_NOT_VALIDATED')
        if c.max_absolute_error is None or c.max_absolute_error>task.accuracy_requirement.max_absolute_error:reasons.append('ACCURACY_NOT_VALIDATED')
        b=c.benchmark
        if b is None or b.algorithm_version!=c.version or b.workload_digest!=workload_digest:reasons.append('MATCHING_BENCHMARK_REQUIRED')
        checks.append({'algorithm_id':c.algorithm_id,'version':c.version,'reasons':reasons})
        if not reasons:qualified.append(c)
    if not qualified:return {'status':'ALGORITHM_UNAVAILABLE','algorithm_id':None,'checks':checks,'security_gate':'NOT_REACHED_NO_SUPPORTED_BACKEND','crypto_execution':False}
    if not gate_verified:return {'status':'WAITING_FOR_TRUSTED_GATE','algorithm_id':None,'checks':checks,'crypto_execution':False}
    policy='latency_first' if task.latency_preference=='low_latency' else 'communication_then_memory'
    cost=(lambda c:(c.benchmark.p95_ms,c.benchmark.communication_bytes,c.benchmark.peak_memory_bytes)) if policy=='latency_first' else (lambda c:(c.benchmark.communication_bytes,c.benchmark.peak_memory_bytes,c.benchmark.p95_ms))
    selected=min(qualified,key=cost)
    return {'status':'ELIGIBLE_NOT_EXECUTED','algorithm_id':selected.algorithm_id,'version':selected.version,'checks':checks,'benchmark':selected.benchmark.model_dump(),'selection_policy':policy,'crypto_execution':False}
