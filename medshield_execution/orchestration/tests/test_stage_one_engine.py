import time
import pytest
from orchestration.engine_host import AdapterHost,select_engine,AlgorithmRequirements
from orchestration.algorithms import Capability,Benchmark,OpaqueJob
from orchestration.adapter_contract import AuthorizedBinding
from orchestration.models import TaskPlan,DataReference

class TestAdapter:
    __test__=False
    source="TEST_ONLY"
    def __init__(self,name="bumblebee_baseline",cost=3,delay=0):
        self.name=name;self.cost=cost;self.delay=delay;self.calls=0
    def capability(self):
        return Capability(algorithm_id=self.name,installed=True,executable=True,verified=True,version="TEST_ONLY-v1",
            task_types=("privacy_inference",),operations=("inference",),models=("bert",),
            input_format="opaque_two_party_share_reference",security_boundary="two_party_secret_sharing",
            threat_model="semi_honest_two_party",security_bits=128,max_absolute_error=0,
            benchmark=Benchmark(algorithm_version="TEST_ONLY-v1",workload_digest="a"*64,evidence_sha256="b"*64,
                p95_ms=self.cost,peak_memory_bytes=10,communication_bytes=self.cost))
    def submit(self,job):
        self.calls+=1;time.sleep(self.delay)
        return {"job_id":job.task_id,"algorithm_id":self.name,"algorithm_version":"TEST_ONLY-v1",
                "state":"COMPLETED","result_reference":"TEST_ONLY-reference"}
    def cancel(self,key):
        return {"job_id":key,"algorithm_id":self.name,"algorithm_version":"TEST_ONLY-v1","state":"CANCELLED"}

def binding():
    return AuthorizedBinding(job_id="job-1234567890123456",authorized_principal="host-subject",task_purpose="research",
        algorithm_id="bumblebee_baseline",snapshot="snapshot-1",workload_digest="a"*64,required_security="two_party_mpc",
        job=OpaqueJob(task_id="job-1234567890123456",plan_sha256="c"*64,input_handle="opaque-input",trusted_gate_receipt="host-grant",model_id="bert"))

def test_qualification_and_cost():
    task=TaskPlan(task_type="privacy_inference",operation="inference",sensitivity="encrypted_inference",
        required_security="two_party_mpc",purpose="research",model="bert",data_reference=DataReference(snapshot="snapshot-1"))
    req=AlgorithmRequirements(task_type=task.task_type,operation=task.operation,model_id="bert",security="two_party_mpc",
        max_absolute_error=0,workload_digest="a"*64,preference="balanced")
    assert select_engine(task,req)["status"]=="ALGORITHM_UNAVAILABLE"
    adapters=[TestAdapter(cost=5),TestAdapter("bumblebee_lightweight",cost=2)]
    assert select_engine(task,req,adapters=adapters)["status"]=="WAITING_FOR_TRUSTED_GATE"
    assert select_engine(task,req,adapters=adapters,gate_verified=True)["algorithm_id"]=="bumblebee_lightweight"
    assert select_engine(task,req.model_copy(update={"workload_digest":"d"*64}),adapters=adapters,gate_verified=True)["status"]=="ALGORITHM_UNAVAILABLE"

def test_retry_and_revocation(tmp_path):
    adapter=TestAdapter();active=[True]
    host=AdapterHost(tmp_path/"jobs.sqlite",[adapter],lambda b:active[0])
    assert host.submit(binding())["state"]=="COMPLETED"
    assert host.submit(binding())["state"]=="COMPLETED" and adapter.calls==1
    active[0]=False
    with pytest.raises(PermissionError):host.status(binding())
    host.pool.shutdown()

def test_timeout_keeps_key(tmp_path):
    adapter=TestAdapter(delay=.05)
    host=AdapterHost(tmp_path/"jobs.sqlite",[adapter],lambda b:True,timeout=.001)
    assert host.submit(binding())["state"]=="EXECUTION_UNCERTAIN"
    assert host.submit(binding())["state"]=="EXECUTION_UNCERTAIN" and adapter.calls==1
    host.pool.shutdown()
