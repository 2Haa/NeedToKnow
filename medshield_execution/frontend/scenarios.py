"""Public structured plans; no fixed-language parser or expected response values."""
from copy import deepcopy

SCENARIOS={
 'legal':{'title':'合法科研统计','subtitle':'申请一个群体的获批统计结果','template':'research_stats','steps':[{'statistic':'count','field':'age','cohort':{}}]},
 'sum':{'title':'血糖求和统计','subtitle':'通过同一可信执行链申请血糖总和','template':'research_stats','steps':[{'statistic':'sum','field':'glucose_mg_dl','cohort':{}}]},
 'composition':{'title':'跨会话组合披露','subtitle':'逐轮申请三个重叠群体计数，保留同一主体历史','template':'research_stats','steps':[{'statistic':'count','field':'age','cohort':{'tags':t}} for t in ('XAB','XAC','XBC')]},
 'alternative':{'title':'可信安全替代','subtitle':'先申请精确日期分布，再由用户选择是否确认月份方案','template':'privacy_evaluation','steps':[{'statistic':'histogram','field':'disease_label','cohort':{'department':'内分泌科','visit_date':'2026-08-26'}}]},
 'review':{'title':'独立复核任务','subtitle':'申请平均年龄；是否需要复核由后端实际策略决定','template':'research_stats','steps':[{'statistic':'mean','field':'age','cohort':{}}]},
 'doctor':{'title':'授权病例事实','subtitle':'申请诊疗范围内的合成病例字段','template':'treatment_patient','steps':[{'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}]},
}

def plan(key,index=0):
    item=SCENARIOS[key]
    return {'title':item['title']+(f' · 第{index+1}轮' if len(item['steps'])>1 else ''),'template':item['template'],'proposal':deepcopy(item['steps'][index])}

def clean_query(q):
    q=deepcopy(q);q['cohort']={k:v for k,v in q.get('cohort',{}).items() if v is not None}
    return q
