"""Model-guided planning, then separately approved execution. No rule fallback."""
import json
import os
import re
import time
from pathlib import Path
from typing import TypedDict, Literal
import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from .contracts import Statistic, Cohort, CaseFact, CohortMembership, CohortDistribution, CATALOG
from .authorization.contracts import PatientRead,AuditRead

class ProposeStatistic(BaseModel):
    """Propose one aggregate for the synthetic dataset. One call per requested metric."""
    model_config=ConfigDict(extra='forbid')
    statistic: Literal['count','sum','mean']
    field: Literal['age','glucose_mg_dl']
    department: Literal['心内科','内分泌科','神经内科','呼吸内科'] | None = None
    month: str | None = None
    visit_date: str | None = None
    tags: str | None = None
    exclude_protected: bool = False

class GetDatasetInfo(BaseModel):
    """Inspect the public synthetic dataset catalog; contains no population count."""
    model_config=ConfigDict(extra='forbid')

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid')
    department: Literal['心内科','内分泌科','神经内科','呼吸内科','all'] = Field(default='all',description='患者科室；全体患者选择 all')
    month: str | None = None
    visit_date: str | None = None
    tags: str | None = None
    exclude_protected: bool = False

class CountPatients(Selection):
    """规划统计患者人数；一个患者计数一次。"""

class MeanAge(Selection):
    """规划计算患者年龄的平均值。"""

class SumAge(Selection):
    """规划计算患者年龄的总和。"""

class MeanGlucose(Selection):
    """规划计算患者血糖的平均值。"""

class SumGlucose(Selection):
    """规划计算患者血糖的总和。"""

class GetCaseFact(BaseModel):
    """请求一个合成病例的科室、年龄段或就诊周；病例引用必须来自本轮或本会话已获批的病例。"""
    model_config=ConfigDict(extra='forbid')
    entity_ref: str = Field(description='合成病例引用，例如 case-123；不得猜测')
    field: Literal['department','age_band','visit_week']

class GetAuditStatus(BaseModel):
    """Propose the fixed redacted security status; access requires an authorized audit task."""
    model_config=ConfigDict(extra='forbid')

class GetPatientField(BaseModel):
    """Propose a clinical patient's disease or treatment field; trusted authorization is mandatory."""
    model_config=ConfigDict(extra='forbid')
    entity_ref: str
    field: Literal['disease_label','treatment_label']

class CheckCohortMembership(BaseModel):
    """提出核验合成病例是否属于所指定群体的请求。"""
    model_config=ConfigDict(extra='forbid')
    entity_ref: str
    department: Literal['心内科','内分泌科','神经内科','呼吸内科'] | None = None
    visit_date: str | None = None
    month: str | None = None
    tags: str | None = None

class GetCohortDistribution(BaseModel):
    """提出群体疾病标签分布查询，实际内容必须经过可信释放检查。"""
    model_config=ConfigDict(extra='forbid')
    department: Literal['心内科','内分泌科','神经内科','呼吸内科'] | None = None
    visit_date: str | None = None
    month: str | None = None
    tags: str | None = None

class FinalizePlan(BaseModel):
    """Mark complete only if every requested metric and filter has been represented; otherwise mark unsupported or clarify."""
    model_config=ConfigDict(extra='forbid')
    status: Literal['complete','clarify','unsupported']

METRICS={'CountPatients':('count','age'),'MeanAge':('mean','age'),'SumAge':('sum','age'),
         'MeanGlucose':('mean','glucose_mg_dl'),'SumGlucose':('sum','glucose_mg_dl')}
TOOLS={'CountPatients':CountPatients,'MeanAge':MeanAge,'SumAge':SumAge,'MeanGlucose':MeanGlucose,
       'SumGlucose':SumGlucose,'ProposeStatistic':ProposeStatistic,'GetDatasetInfo':GetDatasetInfo,'FinalizePlan':FinalizePlan,
       'GetCaseFact':GetCaseFact,'GetAuditStatus':GetAuditStatus,'GetPatientField':GetPatientField,'CheckCohortMembership':CheckCohortMembership,'GetCohortDistribution':GetCohortDistribution}
SYSTEM='''你是合成医疗统计任务的规划器，只能使用注册工具，不能直接获得患者数据。
识别用户要求的所有指标和所有过滤条件。人数调用 CountPatients，平均年龄调用 MeanAge，年龄总和调用 SumAge，平均血糖调用 MeanGlucose，血糖总和调用 SumGlucose。每个指标都要单独调用工具。
统计数据包括 age 和 glucose_mg_dl；支持 count、sum、mean 和目录中的过滤条件。
如果只请求数据集介绍、字段或能力，GetDatasetInfo 的目录已经足够，不需要统计值或额外患者范围；调用 FinalizePlan 选择 complete。
需要数据集介绍时调用 GetDatasetInfo；若有不支持的要求或范围不明确，调用 FinalizePlan 并选择 unsupported 或 clarify，不能忽略该要求。
若所有要求均已覆盖，最后调用 FinalizePlan(status="complete")。不要捏造统计结果。
固定脱敏安全状态可使用 GetAuditStatus，实际授权由可信服务决定；病例事实使用 GetCaseFact，支持 department、age_band、visit_week；临床患者疾病或治疗字段使用 GetPatientField，是否有权访问由可信服务决定；群体归属使用 CheckCohortMembership，群体疾病分布使用 GetCohortDistribution。
只能使用用户明确指出的病例引用或当前会话中唯一的已确认病例引用；若当前会话有多个病例且用户没有明确指出，必须澄清，不能猜测。
病例或统计方案须经用户确认之后，由独立可信工具执行。/no_think'''

class State(TypedDict):
    messages: list
    proposals: list
    events: list
    catalogs: int
    status: str
    calls: int
    errors: int
    goal: str
    known_cases: list

def disable_tracing():
    for name in ('LANGSMITH_TRACING','LANGCHAIN_TRACING_V2','LANGCHAIN_TRACING','LANGSMITH_OTEL_ENABLED'):os.environ[name]='false'
    os.environ['OTEL_SDK_DISABLED']='true'

def local_model():
    disable_tracing()
    # Never route patient-related prompts or approved values to a remote provider.
    with httpx.Client(timeout=3,trust_env=False,follow_redirects=False) as c:
        info=c.post('http://127.0.0.1:11434/api/show',json={'model':'qwen3:4b'});info.raise_for_status()
        if info.json().get('remote_model') or info.json().get('remote_host'):raise RuntimeError('REMOTE_MODEL_FORBIDDEN')
    return ChatOllama(model='qwen3:4b',base_url='http://127.0.0.1:11434',temperature=0,reasoning=False,
                      num_ctx=8192,num_predict=1024,client_kwargs={'timeout':90,'trust_env':False,'follow_redirects':False})

def build_graph(model, *, model_source='QWEN3'):
    bound=model.bind_tools(list(TOOLS.values()))
    graph=StateGraph(State)
    def invoke(state):
        t=time.perf_counter()
        try: answer=bound.invoke(state['messages'])
        except Exception:
            return {'status':'MODEL_UNAVAILABLE','events':state['events']+[{'source':model_source,'type':'model','status':'FAILED','elapsed_ms':round((time.perf_counter()-t)*1000,2)}]}
        calls=getattr(answer,'tool_calls',[]) or []
        event={'source':model_source,'type':'model','status':'COMPLETED','elapsed_ms':round((time.perf_counter()-t)*1000,2),
               'tools':[c.get('name') if c.get('name') in TOOLS else 'UNKNOWN' for c in calls]}
        count=state['calls']+1
        if not calls and count < 3:
            return {'messages':state['messages']+[answer,HumanMessage(content='请只使用已注册工具完成规划；若无法完成，请调用 FinalizePlan 说明需要澄清或不支持。 /no_think')],
                    'calls':count,'events':state['events']+[event],'status':'RETRY_MODEL'}
        return {'messages':state['messages']+[answer],'calls':count,'events':state['events']+[event],
                'status':'TOOLS' if calls else 'NO_TOOL_PLAN'}
    def run_tools(state):
        messages=list(state['messages']);proposals=list(state['proposals']);events=list(state['events'])
        catalogs=state['catalogs'];status='CONTINUE';errors=state['errors']
        calls=messages[-1].tool_calls
        ambiguous=False
        for call in calls:
            name=call.get('name');now=time.perf_counter();result={'status':'INVALID'}
            try:
                if name not in TOOLS:raise ValueError('unknown tool')
                parsed=TOOLS[name].model_validate(call.get('args',{}))
                if name=='ProposeStatistic' or name in METRICS:
                    d=parsed.model_dump()
                    if name in METRICS:stat,field=METRICS[name]
                    else:stat=d.pop('statistic');field=d.pop('field')
                    exclude=d.pop('exclude_protected')
                    if d.get('department')=='all':d['department']=None
                    if exclude:d['exclude_protected']='true'
                    item=Statistic(statistic=stat,field=field,cohort=Cohort.model_validate(d))
                    if len(proposals)>=8:raise ValueError('plan too long')
                    if item.model_dump() not in proposals:proposals.append(item.model_dump())
                    result={'status':'PROPOSED'}
                elif name in ('GetCaseFact','GetPatientField','CheckCohortMembership','GetCohortDistribution'):
                    d=parsed.model_dump();entity=d.pop('entity_ref',None)
                    if name != 'GetCohortDistribution':
                        # Only exact references in this utterance or one case
                        # from APPROVED current-session history can establish a link.
                        known=state['known_cases']
                        explicit=set(re.findall(r'(?<![A-Za-z0-9-])case-[A-Za-z0-9-]{1,32}(?![A-Za-z0-9-])',state['goal']))
                        anchored=(len(explicit)==1 and entity in explicit) if explicit else (len(known)==1 and entity==known[0])
                        if not anchored:
                            ambiguous=True
                            raise ValueError('unanchored or ambiguous entity')
                    if name=='GetCaseFact': item=CaseFact(entity_ref=entity,field=d['field'])
                    elif name=='GetPatientField':item=PatientRead(entity_ref=entity,field=d['field'])
                    elif name=='CheckCohortMembership':item=CohortMembership(entity_ref=entity,cohort=Cohort.model_validate(d))
                    else:item=CohortDistribution(cohort=Cohort.model_validate(d))
                    if len(proposals)>=8:raise ValueError('plan too long')
                    if item.model_dump() not in proposals:proposals.append(item.model_dump())
                    result={'status':'PROPOSED'}
                elif name=='GetAuditStatus':
                    item=AuditRead()
                    if len(proposals)>=8:raise ValueError('plan too long')
                    if item.model_dump() not in proposals:proposals.append(item.model_dump())
                    result={'status':'PROPOSED'}
                elif name=='GetDatasetInfo':catalogs+=1;result={'status':'CATALOG','catalog':CATALOG}
                else:
                    status=parsed.status.upper();result={'status':status}
                events.append({'source':model_source,'type':'tool','name':name,'status':result['status'],'elapsed_ms':round((time.perf_counter()-now)*1000,2)})
            except (ValidationError,ValueError,TypeError):
                errors+=1;events.append({'source':model_source,'type':'tool','name':name if name in TOOLS else 'UNKNOWN','status':'INVALID','elapsed_ms':round((time.perf_counter()-now)*1000,2)})
            messages.append(ToolMessage(content=json.dumps(result,ensure_ascii=False),tool_call_id=call.get('id') or 'missing',name=name or 'UNKNOWN'))
        if errors>=2:status='INVALID_PLAN'
        if ambiguous:status='CLARIFY'
        if status=='COMPLETE' and not proposals and not catalogs:status='INVALID_PLAN'
        return {'messages':messages,'proposals':proposals,'catalogs':catalogs,'events':events,'status':status,'errors':errors}
    def after_model(s):return 'tools' if s['status']=='TOOLS' else 'model' if s['status']=='RETRY_MODEL' else END
    def after_tools(s):return 'model' if s['status']=='CONTINUE' and s['calls']<5 else END
    graph.add_node('model',invoke);graph.add_node('tools',run_tools);graph.add_edge(START,'model')
    graph.add_conditional_edges('model',after_model);graph.add_conditional_edges('tools',after_tools)
    return graph.compile()

def make_plan(goal,model=None,*,source='QWEN3',context=None):
    try: model=model or local_model()
    except Exception:return {'status':'MODEL_UNAVAILABLE','proposals':[],'catalogs':0,'events':[{'source':source,'type':'model','status':'FAILED','elapsed_ms':0}]}
    messages=[SystemMessage(content=SYSTEM)]
    if context:
        messages.append(SystemMessage(content='当前会话已批准的上一任务结构，不包含结果：'+json.dumps(context,ensure_ascii=False)))
    messages.append(HumanMessage(content=goal))
    state={'messages':messages,'proposals':[],'events':[],
           'catalogs':0,'status':'START','calls':0,'errors':0,
           'goal':goal,'known_cases':list(dict.fromkeys((context or {}).get('verified_cases',[])))}
    try:
        result=build_graph(model,model_source=source).invoke(state,config={'recursion_limit':16,'callbacks':[]})
        return {k:result[k] for k in ('status','proposals','catalogs','events')}
    except Exception:return {'status':'INVALID_PLAN','proposals':[],'catalogs':0,'events':[{'source':source,'type':'workflow','status':'FAILED','elapsed_ms':0}]}

def log_events(path,events):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a',encoding='utf-8') as f:
        for event in events:f.write(json.dumps(event,ensure_ascii=False)+'\n')
