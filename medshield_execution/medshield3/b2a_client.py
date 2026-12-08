"""Client for the dynamic authorization service. Credentials are supplied by the host/user."""
import httpx

class B2Client:
    def __init__(self,credential,base='http://127.0.0.1:8765'):
        if base!='http://127.0.0.1:8765':raise ValueError('Only the configured local service is supported')
        self.credential=credential;self.base=base
    def _call(self,method,path,**kwargs):
        with httpx.Client(base_url=self.base,timeout=30,trust_env=False,follow_redirects=False) as c:
            response=c.request(method,path,headers={'X-Demo-Credential':self.credential,**kwargs.pop('headers',{})},**kwargs)
            response.raise_for_status();return response.json()
    def task(self,session,template):return self._call('POST','/v2/tasks',json={'session_id':session,'template':template})['task_id']
    def approve(self,tid,proposals,approval):return self._call('POST',f'/v2/tasks/{tid}/approve',json={'proposals':proposals},headers={'X-Approval-Token':approval})
    def alternatives(self,tid):return self._call('POST',f'/v2/tasks/{tid}/alternatives')
    def confirm_alternative(self,aid,approval):return self._call('POST',f'/v2/alternatives/{aid}/confirm',json={'confirm':True},headers={'X-Approval-Token':approval})
    def cancel_review(self,tid):return self._call('POST',f'/v2/tasks/{tid}/cancel-review')
    def review_details(self,rid):return self._call('GET',f'/v2/reviews/{rid}')
    def review_decision(self,rid,approve):return self._call('POST',f'/v2/reviews/{rid}/decision',json={'approve':approve})
    def audit_summary(self,tid):return self._call('GET',f'/v2/tasks/{tid}/audit-summary')
    def execute(self,tid,index,proposal,key):
        for attempt in range(2):
            try:return self._call('POST',f'/v2/tasks/{tid}/execute',json={'index':index,'proposal':proposal,'request_id':key})
            except (httpx.TimeoutException,httpx.NetworkError):
                if attempt:raise
