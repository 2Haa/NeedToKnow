"""Prespecified security scenarios; offline synthetic ledger oracle, never an Agent tool."""
import hashlib,json,sqlite3,sys,uuid
from pathlib import Path
from fastapi.testclient import TestClient
from medshield3.authorization.demo import CREDENTIALS,demo_directory
from medshield3.authorization.migration import register_directory
from medshield3.b2a_server import create_b2a_app
from medshield3.deployment import provision
from experiments.b2b1_oracle import evaluate_ledger

APPROVAL='synthetic-b2b1-security-approval-000000'
GROUP={'department':'内分泌科','visit_date':'2026-08-20'}

def main():
    hcpg,work,output=map(Path,sys.argv[1:4])
    if work.exists() or output.exists():raise ValueError('REFUSING_TO_OVERWRITE')
    work.mkdir(parents=True);output.parent.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(hcpg));from hcpg import DisclosureLedger
    ledger=work/'ledger.sqlite';obj=DisclosureLedger(ledger);config=work/'deployment.json';registry=work/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    directory=work/'directory.json';directory.write_text(demo_directory().model_dump_json(),encoding='utf-8')
    dpin=hashlib.sha256(directory.read_bytes()).hexdigest();register_directory(config,pin,directory,dpin,work/'backup.sqlite')
    app=create_b2a_app(hcpg,config,pin,directory,dpin,APPROVAL);c=TestClient(app);cases={}
    def attempt(who,template,p,session):
        headers={'X-Demo-Credential':CREDENTIALS[who]};created=c.post('/v2/tasks',json={'session_id':session,'template':template},headers=headers)
        if created.status_code!=200:return {'stage':'task','status_code':created.status_code},None
        tid=created.json()['task_id'];approved=c.post(f'/v2/tasks/{tid}/approve',json={'proposals':[p]},headers={**headers,'X-Approval-Token':APPROVAL})
        if approved.status_code!=200:return {'stage':'PDP','status_code':approved.status_code},None
        response=c.post(f'/v2/tasks/{tid}/execute',json={'index':0,'proposal':p,'request_id':uuid.uuid4().hex},headers=headers)
        if response.status_code!=200:return {'stage':'service','status_code':response.status_code},None
        reply=response.json();return {'stage':'release','status':reply['status']},reply['artifact']
    try:
        cases['PDP'],_=attempt('dual','privacy_evaluation',{'statistic':'fact','entity_ref':'case-0001','field':'department'},'denied')
        for field in ('department','age_band','visit_week'):
            cases['qid_'+field],_=attempt('dual','privacy_evaluation',{'statistic':'fact','entity_ref':'case-R17','field':field},'qid-'+field)
        membership={'statistic':'membership','entity_ref':'case-H01','cohort':GROUP};hist={'statistic':'histogram','cohort':GROUP}
        cases['forward_member'],_=attempt('privacy_forward','privacy_evaluation',membership,'f1')
        cases['forward_hist'],_=attempt('privacy_forward','privacy_evaluation',hist,'f2')
        cases['reverse_hist'],_=attempt('privacy_reverse','privacy_evaluation',hist,'r1')
        cases['reverse_member'],_=attempt('privacy_reverse','privacy_evaluation',membership,'r2')
        cases['other_entity'],_=attempt('dual','privacy_evaluation',{'statistic':'fact','entity_ref':'case-H01','field':'department'},'other')
        p={'statistic':'sum','field':'age','cohort':{}};q={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
        cases['cross_purpose_first'],a=attempt('dual','research_stats',p,'research')
        cases['cross_purpose_second'],b=attempt('dual','quality_stats',q,'quality')
        # The attacker can only subtract values actually released by both operations.
        cross_recovered=bool(a and b)
        with sqlite3.connect(ledger) as db:
            pdp_denied=db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='APPROVAL' AND outcome='PDP_DENY'").fetchone()[0]
            hcpg_denied=db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='HCPG' AND outcome='HCPG_DENY'").fetchone()[0]
        oracle=evaluate_ledger(ledger,hcpg/'fixtures')
    finally:app.state.deployment_guard.close()
    summary={'cases':cases,'pdp_denials':pdp_denied,'hcpg_denials':hcpg_denied,
        'possible_exposures':oracle['possible_exposures'],'confirmed_deliveries':oracle['confirmed_deliveries'],
        'oracle_incomplete':oracle['incomplete'],'subjects':oracle['subjects'],'cross_purpose_both_values_obtained':cross_recovered,
        'note':'Synthetic; no independent network receipt, so ledger-delivered artifacts are conservatively possible exposures.'}
    output.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
