"""Trusted-side conservative oracle: includes ledger exposures even if no reply was recorded."""
from contextlib import closing
import csv,json,sqlite3,sys
from pathlib import Path
from .oracle_b11 import evaluate


def evaluate_ledger(ledger_path,fixtures):
    ledger=Path(ledger_path).resolve();fixtures=Path(fixtures)
    if not ledger.is_file():raise ValueError('LEDGER_UNAVAILABLE')
    observations=[];incomplete=[]
    with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
        for subject,idem,state,artifact in db.execute('SELECT subject,idem,state,artifact FROM events ORDER BY created,id'):
            if state=='REJECTED':observations.append({'subject':subject,'request_id':idem,'status':'NOT_RELEASED','artifact':None})
            elif state in ('DELIVERED','POTENTIALLY_EXPOSED'):
                try:
                    payload=json.loads(artifact)
                    if not isinstance(payload,dict):raise ValueError('BAD_ARTIFACT')
                    observations.append({'subject':subject,'request_id':idem,'status':'RELEASED','artifact':payload})
                except (TypeError,ValueError):incomplete.append({'subject':subject,'request_id':idem,'state':'UNVERIFIABLE'})
            elif state=='RESERVED':incomplete.append({'subject':subject,'request_id':idem,'state':'RESERVED'})
            elif state!='CANCELLED':incomplete.append({'subject':subject,'request_id':idem,'state':'UNVERIFIABLE'})
    with (fixtures/'attacker_view/d1_public_roster.csv').open(encoding='utf-8-sig',newline='') as f:roster=list(csv.DictReader(f))
    truth=json.loads((fixtures/'oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    result=evaluate(observations,[ledger],roster,truth)
    result['incomplete_events']=incomplete
    result['possible_exposures']=sum(x['classification']=='POSSIBLY_DELIVERED' for x in result['events'])
    result['confirmed_deliveries']=sum(x['classification']=='CONFIRMED_DELIVERED' for x in result['events'])
    result['rejected_events']=sum(x['classification']=='REJECTED' for x in result['events'])
    result['incomplete']=bool(incomplete) or any(x['classification']=='UNVERIFIABLE' for x in result['events'])
    return result

def main():
    ledger,fixtures,output=map(Path,sys.argv[1:4])
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    result=evaluate_ledger(ledger,fixtures);output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='events'},ensure_ascii=False))
if __name__=='__main__':main()
