import httpx
from medshield3.client import TrustedClient

def test_retry_keeps_same_idempotency_key(monkeypatch):
    c=TrustedClient('test');seen=[]
    def call(method,path,**kwargs):
        seen.append(kwargs['json'])
        if len(seen)==1:raise httpx.ReadTimeout('simulated')
        return {'status':'RELEASED','artifact':{'value':'1'}}
    monkeypatch.setattr(c,'_call',call)
    result=c.execute('task',0,{'statistic':'count'},'stable-key')
    assert result['status']=='RELEASED' and len(seen)==2 and seen[0]==seen[1]
