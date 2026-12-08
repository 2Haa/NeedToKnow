"""Execute only confirmed plans through the existing protected HTTP gateway."""
import hashlib,json
from pathlib import Path
from typing import Annotated, Literal
from pydantic import Field
from frontend.config import require_external
from frontend.controller import Controller
from .models import Strict,SubmitPlan,validate_context
from .intent import PURPOSES
from .engine_host import AlgorithmRequirements, select_engine

CORE='30c39440976c822a9051414adccd774adb3a90bc'

class Profile(Strict):
    version:Literal['MEDSHIELD_ORCHESTRATION_V2']
    synthetic_only:Literal[True]
    dataset:Literal['D1']='D1'
    snapshot:str
    model_digest:str=Field(pattern=r'^[a-f0-9]{64}$')
    case_aliases: dict[
        Annotated[str, Field(pattern=r"^[\u4e00-\u9fff]{3,24}$")],
        Annotated[str, Field(pattern=r"^case-[A-Za-z0-9-]{1,32}$")],
    ] = Field(default_factory=dict, max_length=8)
    hcpg_commit:Literal['30c39440976c822a9051414adccd774adb3a90bc']=CORE

def load_profile(path,pin):
    raw=require_external(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('PROFILE_PIN_MISMATCH')
    return Profile.model_validate_json(raw)

def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def schedule(task):
    """Qualify the confirmed step against the real adapter registry."""
    req = AlgorithmRequirements(task_type=task.task_type, operation=task.operation, model_id=task.model,
        security=task.required_security, max_absolute_error=task.accuracy_requirement.max_absolute_error,
        workload_digest=digest(task.model_dump(mode="json")), preference=task.latency_preference)
    return select_engine(task, req)


def record_planning(journal,operation_id,result):
    # Non-authoritative client receipt. Never persist the goal or model prose.
    record={k:result[k] for k in ('status','source','goal_sha256','events','plan','coverage') if k in result}
    spec=result.get('task_spec')
    if spec:
        record['output_kind']=spec['output_kind']
    with journal.transaction() as d:
        entries=d.setdefault('planning_events',[])
        if not any(e['operation_id']==operation_id for e in entries):entries.append({'operation_id':operation_id,**record})

def planning_records(journal):
    with journal.transaction(write=False) as d:return json.loads(json.dumps(d.get('planning_events',[])))

def executable_plan(task,index):
    ref=task.data_reference
    template='privacy_evaluation' if task.operation in ('fact','membership','histogram') else 'research_stats'
    title={'count':'患者人数','sum':'求和统计','mean':'平均值统计','histogram':'疾病分布','fact':'病例事实','membership':'群体成员关系'}.get(task.operation,'隐私计算')
    scenario='alternative' if task.operation=='histogram' and ref.cohort.visit_date else 'natural_language'
    return {'title':f'{index+1}. {title}','template':template,'proposal':task.proposal(),'scenario':scenario,'candidate_plan':task.model_dump(mode='json')}

class Orchestrator:
    def __init__(self,client,journal,profile):self.client=client;self.journal=journal;self.profile=profile;self.controller=Controller(client,journal)
    def execute_confirmed(self,candidate,operation_id,session,*,privacy_required=False):
        candidate=validate_context(SubmitPlan.model_validate(candidate),self.profile.snapshot,privacy_required)
        if candidate.status!='ready':raise ValueError('NOT_EXECUTABLE')
        binding=digest(candidate.model_dump(mode='json'))
        # Claim the entire confirmed bundle atomically before any protected
        # request. A stopped process leaves an observable unfinished bundle.
        # Resubmission returns known receipts without dispatching missing steps.
        with self.journal.transaction() as data:
            existing={r['id']:r for r in data['operations'] if r['id'].rsplit('-',1)[0]==operation_id}
            prior=data.setdefault('confirmed_bundles',{})
            marker=prior.get(operation_id)
            if (marker and marker['binding']!=binding or
                any(row['plan'].get('bundle_sha256')!=binding for row in existing.values())):
                raise ValueError('OPERATION_PLAN_CONFLICT')
            claimed=not marker and not existing
            if claimed:
                if any(task.purpose!=PURPOSES[task.operation] for task in candidate.tasks):
                    raise ValueError('PURPOSE_NOT_IN_TASK_CATALOG')
                prior[operation_id]={'binding':binding,'expected_steps':len(candidate.tasks)}
        results=[]
        for index,task in enumerate(candidate.tasks):
            oid=f'{operation_id}-{index}';route=schedule(task)
            if not claimed:
                row=existing.get(oid)
                receipt={**(row.get('run_receipt',row.get('routing',route)) if row else route),
                         'delivery':'NO_NEW_DELIVERY'}
                results.append({'operation_id':oid,'status':row['status'] if row else 'EXECUTION_UNCERTAIN',
                                'artifact':None,'receipt':receipt});continue
            if route['status']!='TRUSTED_SERVICE_REQUIRED':
                if self.journal.begin(oid,{'title':'等待隐私计算后端','template':'NOT_SUBMITTED','proposal':{'statistic':task.operation},'candidate_plan':task.model_dump(mode='json'),'bundle_sha256':binding},session):
                    self.journal.event(oid,'能力与安全约束筛选','ALGORITHM_UNAVAILABLE',routing=route)
                results.append({'operation_id':oid,'status':'ALGORITHM_UNAVAILABLE','artifact':None,'receipt':route});continue
            p={**executable_plan(task,index),'bundle_sha256':binding};artifact=self.controller.start(oid,p,session)
            row=self.journal.get(oid)
            receipt={'algorithm_id':'trusted_http_statistics','algorithm_version':'trusted-medical-tools@'+self.profile.hcpg_commit,'gateway_contract':'B2A_V2_HTTP','hcpg_version':self.profile.hcpg_commit,'plan_sha256':digest(task.model_dump(mode='json')),'task_id':row.get('task_id'),'request_id':row['request_id'],'status':row['status'],'elapsed_ms':row.get('elapsed_ms'),'timing_scope':'PROTECTED_HTTP_EXECUTION_NOT_CRYPTO_KERNEL','memory_bytes':None,'communication_bytes':None,'result_source':'APPROVED_HTTP_ARTIFACT' if row['status']=='RELEASED' else 'NO_APPROVED_ARTIFACT','crypto_execution':False}
            self.journal.update(oid,routing=route,run_receipt=receipt)
            results.append({'operation_id':oid,'status':row['status'],'artifact':artifact,'receipt':receipt})
        return results
