"""Replay an existing real synthetic native task and verify live recipient authorization."""
import argparse,hashlib,json,os,socket,sqlite3,subprocess,threading,time
from pathlib import Path
import uvicorn
from orchestration.patient_fact_bridge import FrozenPatientFactBridge
from patient_model.patient_demo import Demo,create_app

def main():
    p=argparse.ArgumentParser();p.add_argument('private',type=Path);p.add_argument('evidence',type=Path);p.add_argument('native_pilot',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    receipt=json.loads((a.private/'redacted_acceptance.json').read_bytes());assert receipt['records'][0]['word_profile']=='native_words'
    with sqlite3.connect(a.private/'tasks.sqlite') as db:
        jobs=db.execute("SELECT id FROM tasks WHERE state='COMPLETED' AND word_profile='native_words'").fetchall()
        assert len(jobs)==1 and db.execute("SELECT COUNT(*) FROM tasks WHERE state IN ('QUEUED','RUNNING','EXECUTION_UNCERTAIN')").fetchone()[0]==0
    labels=('appointment','lab_report','medication_consult','mental_health_support','general_consult')
    rows=[{'patient_id':f'synthetic-patient-{i+1:04d}','service_category':labels[i//8],'service_subcategory':f'sub-{i%2}','visit_window':f'week-{i%4}'} for i in range(40)]
    bridge=FrozenPatientFactBridge(rows,snapshot_sha256=receipt['snapshot'])
    repo=Path(__file__).resolve().parents[1];d=Demo(a.private,repo,candidate='rbt3-service-v4-d3',evidence=a.evidence,fact_bridge=bridge,native_evidence=a.native_pilot,use_native=True)
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(create_app(d,port),access_log=False,log_level='error'));thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    try:
        deadline=time.monotonic()+15
        while not server.started and time.monotonic()<deadline:time.sleep(.1)
        assert server.started;a.out.mkdir(exist_ok=False)
        env={**os.environ,'MEDSHIELD_REPLAY_JOB':jobs[0][0],'MEDSHIELD_REPLAY_TEXT':'今天不方便去了想退预约','MEDSHIELD_REPLAY_PORT':str(port)}
        subprocess.run(['node',str(repo/'patient_model/verify_browser.cjs'),str(a.private.resolve()),str(a.out.resolve())],env=env,check=True,timeout=140)
    finally:
        server.should_exit=True;thread.join(timeout=10);sock.close();d.pool.shutdown(wait=True)

if __name__=='__main__':main()
