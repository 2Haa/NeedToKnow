import httpx

class TrustedClient:
    def __init__(self,token,base='http://127.0.0.1:8765'):
        if base!='http://127.0.0.1:8765':raise ValueError('Only the configured local service is supported')
        self.token=token;self.base=base
    def _call(self,method,path,**kwargs):
        with httpx.Client(base_url=self.base,timeout=30,trust_env=False,follow_redirects=False) as c:
            r=c.request(method,path,headers={'X-Service-Token':self.token,**kwargs.pop('headers',{})},**kwargs)
            r.raise_for_status();return r.json()
    def task(self,session):return self._call('POST','/tasks',json={'session_id':session})['task_id']
    def catalog(self):return self._call('GET','/catalog')
    def approve(self,tid,proposals,approval):return self._call('POST',f'/tasks/{tid}/approve',json={'proposals':proposals},headers={'X-Approval-Token':approval})
    def execute(self,tid,index,proposal,key):
        # Retrying the same immutable request/key cannot issue a new disclosure.
        for attempt in range(2):
            try:return self._call('POST',f'/tasks/{tid}/execute',json={'index':index,'proposal':proposal,'request_id':key})
            except (httpx.TimeoutException,httpx.NetworkError):
                if attempt:raise
