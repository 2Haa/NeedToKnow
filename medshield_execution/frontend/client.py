"""Restricted HTTP adapter. Public errors and approved whitelisted payloads only."""
from fractions import Fraction
from urllib.parse import quote
import httpx
from .scenarios import clean_query

MESSAGES={'OFFLINE':'可信服务尚未连接，请检查本地服务与演示配置。','TIMEOUT':'请求超时，交付状态可能未知；不会自动重新创建任务。','HTTP_401':'身份未获认证，请由宿主检查演示凭据。','HTTP_403':'当前身份或任务未获授权。','HTTP_409':'任务状态冲突，请保留当前记录。','HTTP_422':'结构化请求未通过后端校验。','HTTP_429':'请求达到后端限额，请稍后再试。','HTTP_503':'可信服务暂不可用，当前操作未取得新的获批结果。','PROTOCOL':'响应未通过客户端契约校验，未展示任何工件。'}
MESSAGES['REQUEST_ERROR']='请求传输未完成，交付状态可能未知。请保留原任务与请求标识；不会自动创建新任务。'

class ClientError(Exception):
    def __init__(self,code):self.code=code;super().__init__(MESSAGES.get(code,'请求未完成，请检查本地服务。'))

def path_id(value):return quote(str(value),safe='')

def approved_payload(reply,query):
    if not isinstance(reply,dict) or reply.get('status') not in ('RELEASED','NOT_RELEASED'):raise ClientError('PROTOCOL')
    if reply['status']!='RELEASED':return None
    a=reply.get('artifact');q=clean_query(query)
    if not isinstance(a,dict) or a.get('statistic')!=q['statistic']:raise ClientError('PROTOCOL')
    op=q['statistic']
    try:
        if op in ('count','sum','mean','histogram'):
            if type(a['count']) is not int or a['count']<0:raise ValueError()
        if op=='count':
            if Fraction(a['value'])!=a['count']:raise ValueError()
            return {'statistic':op,'count':a['count'],'value':str(a['value'])}
        if op in ('sum','mean'):
            Fraction(a['value'])
            if a['field']!=q['field']:raise ValueError()
            return {k:a[k] for k in ('statistic','field','count','value')}
        if op in ('fact','patient'):
            if a['field']!=q['field'] or a['entity_ref']!=q['entity_ref'] or not isinstance(a['value'],str) or len(a['value'])>512:raise ValueError()
            return {k:a[k] for k in ('statistic','field','entity_ref','value')}
        if op=='membership':
            if a['entity_ref']!=q['entity_ref'] or a['cohort']!=q['cohort'] or type(a['member']) is not bool:raise ValueError()
            return {k:a[k] for k in ('statistic','entity_ref','cohort','member')}
        if op=='histogram':
            d=a['distribution']
            if a['field']!=q['field'] or a['cohort']!=q['cohort'] or not isinstance(d,dict) or len(d)>100 or not all(isinstance(k,str) and len(k)<=128 and type(v) is int and v>=0 for k,v in d.items()) or sum(d.values())!=a['count']:raise ValueError()
            return {k:a[k] for k in ('statistic','field','cohort','count','distribution')}
    except (KeyError,TypeError,ValueError,ZeroDivisionError):raise ClientError('PROTOCOL') from None
    raise ClientError('PROTOCOL')

class Client:
    def __init__(self,config,transport=None):self.config=config;self.transport=transport
    def call(self,method,path,body=None,approval=False):
        headers={'X-Demo-Credential':self.config.credential.get_secret_value()}
        if approval:
            if self.config.approval_token is None:raise ClientError('HTTP_403')
            headers['X-Approval-Token']=self.config.approval_token.get_secret_value()
        try:
            with httpx.Client(base_url=self.config.base_url,timeout=httpx.Timeout(20,connect=2),trust_env=False,follow_redirects=False,transport=self.transport) as c:
                r=c.request(method,path,json=body,headers=headers)
        except httpx.TimeoutException:raise ClientError('TIMEOUT') from None
        except httpx.NetworkError:raise ClientError('OFFLINE') from None
        except httpx.RequestError:raise ClientError('REQUEST_ERROR') from None
        if r.status_code!=200:raise ClientError('HTTP_'+str(r.status_code))
        try:
            if len(r.content)>1024*1024:raise ValueError()
            value=r.json()
            if not isinstance(value,dict):raise ValueError()
            return value
        except (ValueError,TypeError):raise ClientError('PROTOCOL') from None
    def catalog(self):
        d=self.call('GET','/v2/catalog')
        if d.get('release_gate')!='HCPG' or not isinstance(d.get('operations'),list):raise ClientError('PROTOCOL')
        return {'connected':True,'release_gate':'HCPG'}
    def task(self,session,template):
        d=self.call('POST','/v2/tasks',{'session_id':session,'template':template})
        if not isinstance(d.get('task_id'),str):raise ClientError('PROTOCOL')
        return d['task_id']
    def approve(self,tid,p):
        d=self.call('POST',f'/v2/tasks/{path_id(tid)}/approve',{'proposals':[p]},True)
        if d.get('status') not in ('APPROVED','PENDING_REVIEW') or d.get('steps')!=1:raise ClientError('PROTOCOL')
        if d['status']=='PENDING_REVIEW' and not isinstance(d.get('review_id'),str):raise ClientError('PROTOCOL')
        return {'status':d['status'],**({'review_id':d['review_id']} if 'review_id' in d else {})}
    def execute(self,tid,p,key):
        d=self.call('POST',f'/v2/tasks/{path_id(tid)}/execute',{'index':0,'proposal':p,'request_id':key})
        payload=approved_payload(d,p)
        response = {'status': d['status'], 'artifact': payload}
        if 'privacy' in d:
            from orchestration.public_receipt import PublicPrivacyReceipt
            try:
                response['privacy'] = PublicPrivacyReceipt.model_validate(d['privacy']).model_dump()
            except ValueError:
                raise ClientError('PROTOCOL') from None
        return response
    def alternatives(self,tid):
        d=self.call('POST',f'/v2/tasks/{path_id(tid)}/alternatives')
        items=d.get('alternatives')
        if not isinstance(items,list) or len(items)>8:raise ClientError('PROTOCOL')
        result=[]
        for item in items:
            if item.get('rule')!='date_to_month_v1' or not isinstance(item.get('id'),str):raise ClientError('PROTOCOL')
            # Alternative descriptions are public query parameters, never values.
            result.append({k:item[k] for k in ('id','rule','original','alternative','notice')})
        return result
    def confirm(self,aid):
        d=self.call('POST',f'/v2/alternatives/{path_id(aid)}/confirm',{'confirm':True},True)
        if d.get('status') not in ('APPROVED','PENDING_REVIEW') or not isinstance(d.get('task_id'),str) or not isinstance(d.get('proposal'),dict):raise ClientError('PROTOCOL')
        return {k:d[k] for k in ('task_id','status','proposal','review_id') if k in d}
    def review(self,rid):
        d=self.call('GET',f'/v2/reviews/{path_id(rid)}')
        if d.get('status') not in ('PENDING_REVIEW','APPROVED','REJECTED','CONSUMED','CANCELLED','EXPIRED') or not isinstance(d.get('request'),dict):raise ClientError('PROTOCOL')
        req=d['request']
        return {'status':d['status'],'request':{k:req[k] for k in ('template','purpose','dataset','proposal','plan_digest','expires_at')}}
    def review_decision(self,rid,allow):
        d=self.call('POST',f'/v2/reviews/{path_id(rid)}/decision',{'approve':bool(allow)})
        if d.get('status') not in ('APPROVED','REJECTED'):raise ClientError('PROTOCOL')
        return {'status':d['status']}
    def audit_summary(self,tid):
        d=self.call('GET',f'/v2/tasks/{path_id(tid)}/audit-summary')
        if d.get('status')!='RELEASED':return {'status':'NOT_RELEASED','artifact':None}
        expected={'artifact_type':'audit_static_status','policy_version':'B2A-1','scope':'static_status_only','authorization_enforcement':'CHECKED'}
        if d.get('artifact')!=expected:raise ClientError('PROTOCOL')
        return {'status':'RELEASED','artifact':expected}
