from fastapi.testclient import TestClient
from orchestration.protected_input import ProtectedInputVault
from orchestration.trusted_input_http import create_trusted_input_app
from orchestration.tests.test_protected_input import binding

def test_http_identity_not_chosen_by_request(tmp_path):
 b=binding();v=ProtectedInputVault(tmp_path,lambda text:[101,102])
 identities={'patient-token':{'principal':'patient-a','role':'patient'},'party-one':{'principal':'compute-1','role':'P1'},'party-two':{'principal':'compute-2','role':'P2'}}
 app=create_trusted_input_app(v,authenticate=lambda t:identities[t],load_binding=lambda who,task:b,model_id=b.model_id,tokenizer_sha256=b.tokenizer_sha256)
 c=TestClient(app);payload={'task_id':b.task_id,'text':'合成输入，不应回显'}
 r=c.post('/v1/inputs',json=payload,headers={'Authorization':'patient-token'})
 assert r.status_code==200 and '合成输入' not in r.text and r.headers['cache-control']=='no-store'
 ref={'task_id':b.task_id,'input_handle':r.json()['input_handle']}
 assert c.post('/v1/party-input',json=ref,headers={'Authorization':'patient-token'}).status_code==403
 a=c.post('/v1/party-input',json=ref,headers={'Authorization':'party-one'});z=c.post('/v1/party-input',json=ref,headers={'Authorization':'party-two'})
 assert a.status_code==z.status_code==200 and a.json()!=z.json()
 assert c.post('/v1/inputs',json=payload,headers={'Authorization':'party-one'}).status_code==403
 assert c.post('/v1/inputs',json=payload,headers={'Authorization':'forged'}).status_code==403
 assert c.post('/v1/party-input',json={**ref,'authenticated_party':'P2'},headers={'Authorization':'party-one'}).status_code==422
 del identities['party-one']
 assert c.post('/v1/party-input',json=ref,headers={'Authorization':'party-one'}).status_code==403

 bad=c.post('/v1/inputs',json={**payload,'text':'秘密'*600},headers={'Authorization':'patient-token'})
 assert bad.status_code==422 and '秘密' not in bad.text

