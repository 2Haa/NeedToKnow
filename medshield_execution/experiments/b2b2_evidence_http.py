"""Actual HTTP evidence integration check, one preissued record per grant."""
import csv,json,os,sqlite3,sys,uuid
from fractions import Fraction
from pathlib import Path
import httpx
from medshield3.authorization.demo import CREDENTIALS
from medshield3.b2a_client import B2Client

def main():
    ledger,fixtures,out=map(Path,sys.argv[1:4])
    if out.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    client=B2Client(CREDENTIALS['researcher']);approval=os.environ['MEDSHIELD_APPROVAL_TOKEN'];p={'statistic':'mean','field':'age','cohort':{}}
    tid=client.task('http-evidence-first','research_stats');a=client.approve(tid,[p],approval);key=uuid.uuid4().hex
    answer=client.execute(tid,0,p,key)
    with (fixtures/'trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    correct=answer['status']=='RELEASED' and Fraction(answer['artifact']['value'])==sum(Fraction(r['age']) for r in rows)/len(rows)
    try:client.task('http-evidence-second','research_stats');second='UNEXPECTED_ACCEPT'
    except httpx.HTTPStatusError as e:second='REJECTED' if e.response.status_code==403 else 'ERROR'
    with sqlite3.connect(f'{ledger.resolve().as_uri()}?mode=ro',uri=True) as db:
        state=db.execute('SELECT state,decision FROM events WHERE idem=?',(key,)).fetchone()
        event_count=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        evidence_denials=db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='TASK_EVIDENCE' AND outcome='EVIDENCE_DENY'").fetchone()[0]
    result={'transport':'REAL_LOCAL_HTTP','approval':'SYNTHETIC_TEST_AUTOMATED','valid_task':{'approval':a['status'],'release':answer['status'],'correct':correct,'hcpg_state':state[0],'hcpg_verdict':json.loads(state[1])['verdict']},'second_task_no_unused_evidence':second,'ledger_event_count':event_count,'evidence_denials':evidence_denials}
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
