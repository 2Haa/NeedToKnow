import getpass
import json
import os
import time
import uuid
from .workflow import make_plan,log_events
from .client import TrustedClient

def main():
    token=os.environ.get('MEDSHIELD_SERVICE_TOKEN','')
    if not token:print('请在环境变量 MEDSHIELD_SERVICE_TOKEN 中设置可信服务访问令牌。');return
    client=TrustedClient(token);session=uuid.uuid4().hex;context={'verified_cases':[]}
    print('MedShield 3.0-B1 合成数据演示；输入 exit 退出。')
    while True:
        try:goal=input('任务> ').strip()
        except EOFError:break
        if goal.lower() in ('exit','quit'):break
        if not goal:continue
        plan=make_plan(goal,context=context);log_events('artifacts/agent-audit.jsonl',plan['events'])
        if plan['status']!='COMPLETE':print('未形成完整可执行方案：',plan['status'],'。请澄清任务或检查模型。');continue
        if plan['catalogs']:
            try:print('目录：',json.dumps(client.catalog(),ensure_ascii=False))
            except Exception:print('可信服务不可用。');continue
        proposals=plan['proposals']
        if not proposals:continue
        print('待确认方案：',json.dumps(proposals,ensure_ascii=False,indent=2))
        print('请核对全部指标和筛选条件；不完整时取消并重新描述。')
        if input('确认方案并执行？[y/N] ').strip().lower()!='y':print('已取消。');continue
        approval=getpass.getpass('可信服务审批令牌（不会发送给模型）：')
        try:
            tid=client.task(session);client.approve(tid,proposals,approval)
            completed=True
            for i,p in enumerate(proposals):
                start=time.perf_counter();answer=client.execute(tid,i,p,uuid.uuid4().hex)
                log_events('artifacts/agent-audit.jsonl',[{'source':'TRUSTED_SERVICE','type':'release','tool':'statistics','status':answer['status'],'elapsed_ms':round((time.perf_counter()-start)*1000,2)}])
                if answer['status']!='RELEASED':print('该步骤未获释放；任务未完成。');completed=False;break
                print('获批结果：',json.dumps(answer['artifact'],ensure_ascii=False))
                artifact=answer['artifact']
                if artifact.get('statistic') in ('fact','membership'):
                    entity=artifact.get('entity_ref')
                    if entity and entity not in context['verified_cases']:context['verified_cases'].append(entity)
            if completed:context['recent_approved_steps']=proposals
        except Exception:print('可信服务或审批不可用；任务未完成。')

if __name__=='__main__':main()
