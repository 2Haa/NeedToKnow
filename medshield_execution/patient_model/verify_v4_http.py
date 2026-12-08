"""Real loopback HTTP, sequential VM jobs. All data are synthetic acceptance fixtures."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import threading
import time

import httpx
import uvicorn
from orchestration.patient_fact_bridge import FrozenPatientFactBridge
from patient_model.patient_demo import Demo, create_app


def save(path, value):
    pending=path.with_suffix('.pending');pending.write_text(json.dumps(value,indent=2),encoding='utf-8');pending.replace(path)


def run_one(root, evidence, model, bridge, progress, native_evidence=None):
    repo=Path(__file__).resolve().parents[1]
    demo=Demo(root,repo,candidate=model,evidence=evidence,fact_bridge=bridge,native_evidence=native_evidence,use_native=native_evidence is not None)
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(create_app(demo,port),access_log=False,log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=60,trust_env=False) as client:
            def request(method,path,role,**kw):
                return client.request(method,path,headers={'Authorization':'Bearer '+demo.tokens[role]},**kw)
            deadline=time.monotonic()+30
            while not server.started and time.monotonic()<deadline:time.sleep(.1)
            assert client.get('/health').json()['model_id']==model
            # Predeclared, previously scored regression input, not an unseen quality sample.
            body={'synthetic':True,'text':'今天不方便去了想退预约'}
            response=request('POST','/tasks/prepare','patient',json=body);response.raise_for_status();prepared=response.json()
            key=prepared['job_id'];assert prepared['state']=='AUTHORIZED'
            control='/control/tasks/'+key
            assert request('POST',control+'/dispatch','doctor').status_code==403
            receipt=request('POST',control+'/dispatch','agent');receipt.raise_for_status()
            assert request('GET','/tasks/'+key,'agent').status_code==403
            save(progress,{'pid':os.getpid(),'state':'RUNNING','model':model,'job_id':key,'port':port})
            deadline=time.monotonic()+1900
            while time.monotonic()<deadline:
                meta=request('GET',control,'agent').json()
                assert set(meta)=={'job_id','state','model_id','algorithm_id','input_shape','production_registry'} and meta['model_id']==model
                if meta['state'] in ('COMPLETED','FAILED','CANCELLED'):break
                time.sleep(4)
            assert meta['state']=='COMPLETED',meta['state']
            patient=request('GET','/tasks/'+key,'patient').json()['result']
            assert patient['service_category']=='appointment' and not patient['external_release_authorized']
            ref=request('POST','/tasks/'+key+'/consent','patient',json={'recipient':'registration','confirmed':True}).json()['consent_reference']
            assert request('POST','/shares/'+ref,'doctor').status_code==403
            delivered=request('POST','/shares/'+ref,'registration').json()
            assert delivered['payload']=={'service_category':'appointment'}
            assert request('POST','/shares/'+ref,'registration').json()['event_id']==delivered['event_id']
            assert request('DELETE','/consents/'+ref,'patient').status_code==200
            assert request('POST','/shares/'+ref,'registration').status_code==403
            local,_=demo.transport._paths(key);raw=json.loads((local/'private_result.json').read_bytes())
            assert raw['passed'] and raw['model_id']==model
            if native_evidence:assert raw['word_profile']=='native_words' and raw['algorithm_version']==demo.adapter.profile.version
            return {'model_id':model,'engine':raw['engine'],'spu_seconds':raw['spu_seconds'],
                    'max_abs_error':raw['max_abs_error'],'decision_equal':raw['decision_equal'],
                    'word_profile':raw.get('word_profile','token_ids'),'algorithm_version':demo.adapter.profile.version,'real_http':True,'agent_dispatch_by_job_id':True,'agent_denied_patient_result':True,
                    'frozen_fact_gate_category_delivered':True,'wrong_recipient_and_revocation_blocked':True,
                    'same_event_on_replay':True,'case':'v4-appointment-5 previous regression','cold_worker':True}
    finally:
        server.should_exit=True;thread.join(timeout=10);sock.close();demo.pool.shutdown(wait=True)


def main():
    cli=argparse.ArgumentParser();cli.add_argument('--private-root',type=Path,required=True);cli.add_argument('--evidence',type=Path,required=True);cli.add_argument('--native-evidence',type=Path);args=cli.parse_args()
    root=args.private_root.resolve();root.mkdir(parents=True,exist_ok=False)
    # Fixed synthetic catalogue before inference. Eight persons share each service category.
    labels=('appointment','lab_report','medication_consult','mental_health_support','general_consult')
    rows=[{'patient_id':f'synthetic-patient-{i+1:04d}','service_category':labels[i//8],
           'service_subcategory':f'sub-{i%2}','visit_window':f'week-{i%4}'} for i in range(40)]
    pin=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    bridge=FrozenPatientFactBridge(rows,snapshot_sha256=pin);records=[]
    progress=root/'verification_progress.json';save(progress,{'pid':os.getpid(),'state':'STARTING'})
    try:
        # D2 was withdrawn after its actual acceptance case crossed the rejection cutoff.
        for model in ('rbt3-service-v4-d3',):
            records.append(run_one(root,args.evidence,model,bridge,progress,args.native_evidence))
            save(root/'redacted_acceptance.json',{'scope':'COLOCATED_SYNTHETIC','snapshot':pin,'records':records,'production_registry':'UNAVAILABLE'})
        save(progress,{'pid':os.getpid(),'state':'COMPLETED','count':len(records)})
    except Exception as exc:
        last=json.loads(progress.read_bytes());save(progress,{**last,'state':'FAILED','completed':len(records),'error_type':type(exc).__name__});raise

if __name__=='__main__':main()
