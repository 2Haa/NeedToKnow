"""Explicit actions only. Rerun/read never dispatches a protected HTTP request."""
import hashlib,json,secrets,time
from .client import ClientError

class Controller:
    def __init__(self,client,journal):self.client=client;self.journal=journal
    def fail(self,oid,stage,error):
        # A bad response can arrive after the service has applied a request.
        uncertain = error.code in ('TIMEOUT','OFFLINE','REQUEST_ERROR','PROTOCOL') or error.code.startswith('HTTP_5')
        self.journal.event(oid,stage,'UNCERTAIN' if uncertain else 'ERROR',error_code=error.code)
    def start(self,oid,plan,session):
        if not self.journal.begin(oid,plan,session):return None
        try:
            self.journal.event(oid,'创建任务 / 证据绑定','CREATING')
            tid=self.client.task(session,plan['template']);self.journal.event(oid,'任务已创建','CREATED',task_id=tid)
            self.journal.event(oid,'审批与授权入口','APPROVING')
            d=self.client.approve(tid,plan['proposal']);self.journal.event(oid,'审批与授权入口',d['status'],review_id=d.get('review_id'))
        except ClientError as error:self.fail(oid,'申请未完成',error);return None
        return self.execute(oid) if d['status']=='APPROVED' else None
    def execute(self,oid):
        row=self.journal.claim_execution(oid)
        if row is None:return None
        tick=time.perf_counter()
        try:
            if row['plan']['proposal']['statistic']=='audit':reply=self.client.audit_summary(row['task_id'])
            else:reply=self.client.execute(row['task_id'],row['plan']['proposal'],row['request_id'])
            artifact=reply['artifact']
            fields={'elapsed_ms':round((time.perf_counter()-tick)*1000,1),'pending_stage':None}
            if 'privacy' in reply: fields['privacy']=reply['privacy']
            if artifact is not None:fields['artifact_sha256']=hashlib.sha256(json.dumps(artifact,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            self.journal.event(oid,'可信执行与 HCPG 释放',reply['status'],**fields)
            return artifact
        except ClientError as error:self.fail(oid,'执行未完成',error);return None
    def alternatives(self,oid):
        row=self.journal.get(oid)
        if row.get('alternatives_loaded'):return row.get('alternatives',[])
        options=self.client.alternatives(row['task_id']);self.journal.update(oid,alternatives_loaded=True,alternatives=options);return options
    def confirm(self,oid,option):
        new_id='alternative-'+option['id']
        row=self.journal.get(oid);p={'title':row['plan']['title']+' · 已确认替代','template':row['plan']['template'],'proposal':option['alternative']}
        if not self.journal.begin(new_id,p,row['session']):return new_id,None
        self.journal.event(new_id,'用户明确确认替代方案','CONFIRMING')
        try:
            d=self.client.confirm(option['id'])
            self.journal.update(new_id,plan={**p,'proposal':d['proposal']})
            self.journal.event(new_id,'新任务 / 新审批',d['status'],task_id=d['task_id'],review_id=d.get('review_id'))
            return new_id,self.execute(new_id) if d['status']=='APPROVED' else None
        except ClientError as error:self.fail(new_id,'替代确认未完成',error);return new_id,None
