"""CLI: model plans; the user chooses an already-granted task template and approves."""
import getpass,json,uuid
from .workflow import make_plan,log_events
from .b2a_client import B2Client

def main():
    credential=getpass.getpass('合成演示身份凭据：')
    client=B2Client(credential);session=uuid.uuid4().hex;context={'verified_cases':[]};pending={}
    print('MedShield 合成演示。输入 :audit-status 查询固定审计状态，输入 exit 退出。')
    templates={'1':'research_stats','2':'quality_stats','3':'treatment_patient','4':'audit_review','5':'privacy_evaluation'}
    while True:
        try:goal=input('任务> ').strip()
        except EOFError:break
        if goal.lower() in ('exit','quit'):break
        if not goal:continue
        if goal.startswith(':cancel '):
            tid=goal[len(':cancel '):].strip()
            if tid not in pending:print('本会话没有该待复核任务。');continue
            try:print('复核状态：',client.cancel_review(tid)['status']);pending.pop(tid,None)
            except Exception:print('复核不可取消或服务不可用。')
            continue
        if goal.startswith(':resume '):
            tid=goal[len(':resume '):].strip();proposals=pending.get(tid)
            if not proposals:print('本会话没有该待复核任务。');continue
            try:
                result=client.execute(tid,0,proposals[0],uuid.uuid4().hex)
                if result['status']=='RELEASED':
                    print('获批结果：',json.dumps(result['artifact'],ensure_ascii=False));pending.pop(tid,None)
                else:print('复核未完成或结果未获释放。')
            except Exception:print('任务未获授权或可信服务不可用。')
            continue
        if goal==':audit-status':
            print('待确认方案：查询固定脱敏审计状态（不含事件计数）。')
            if input('确认方案？[y/N] ').strip().lower()!='y':continue
            approval=getpass.getpass('独立审批令牌：')
            try:
                tid=client.task(session,'audit_review')
                client.approve(tid,[{'statistic':'audit','field':'audit_status'}],approval)
                result=client.audit_summary(tid)
                print('审计状态：',json.dumps(result,ensure_ascii=False))
            except Exception:print('任务未获授权或可信服务不可用。')
            continue
        plan=make_plan(goal,context=context);log_events('artifacts/b2a-agent-audit.jsonl',plan['events'])
        if plan['status']!='COMPLETE' or not plan['proposals']:
            print('未形成完整可执行方案，请澄清或检查模型。');continue
        print('待确认方案：',json.dumps(plan['proposals'],ensure_ascii=False,indent=2))
        template=templates.get(input('选择宿主预授权任务类型：1科研 2质控 3诊疗 4审计 5隐私实验> ').strip())
        if not template or input('核对方案并执行？[y/N] ').strip().lower()!='y':print('已取消。');continue
        approval=getpass.getpass('独立审批令牌（不会发送给模型）：')
        try:
            tid=client.task(session,template);confirmation=client.approve(tid,plan['proposals'],approval)
            if confirmation['status']=='PENDING_REVIEW':
                pending[tid]=plan['proposals'];print('需要独立复核，复核编号：',confirmation['review_id'],'；复核后输入 :resume '+tid);continue
            for i,p in enumerate(plan['proposals']):
                result=client.audit_summary(tid) if p.get('statistic')=='audit' else client.execute(tid,i,p,uuid.uuid4().hex)
                if result['status']!='RELEASED':
                    print('该步骤未获释放。')
                    options=client.alternatives(tid).get('alternatives',[])
                    if not options:break
                    option=options[0]
                    print(option['notice'])
                    print('替代查询：',json.dumps(option['alternative'],ensure_ascii=False))
                    if input('确认创建并审批此不同语义的替代任务？[y/N] ').strip().lower()!='y':break
                    alternate=client.confirm_alternative(option['id'],approval)
                    if alternate['status']=='PENDING_REVIEW':
                        pending[alternate['task_id']]=[alternate['proposal']]
                        print('需要独立复核，复核编号：',alternate['review_id'],'；复核后输入 :resume '+alternate['task_id']);break
                    result=client.execute(alternate['task_id'],0,alternate['proposal'],uuid.uuid4().hex)
                    if result['status']!='RELEASED':print('替代任务未获释放。');break
                artifact=result['artifact'];print('获批结果：',json.dumps(artifact,ensure_ascii=False))
                if artifact.get('entity_ref') and artifact['entity_ref'] not in context['verified_cases']:context['verified_cases'].append(artifact['entity_ref'])
        except Exception:print('任务未获授权或可信服务不可用。')

if __name__=='__main__':main()
