"""Read-only post-run confirmation audit using frozen C1 business primitives.

No new requests, policies or artifacts are released. Output goes to a NEW path.
"""
import argparse,hashlib,json,sqlite3,sys
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.b2c.ablation.counterfactual import read_gate
from experiments.b2c.ablation.config import select,private_path
from experiments.b2c.business import accepted_substitution,request_in_dataset,month_request
from experiments.b2c.protocol import canonical
from experiments.b2c.oracle import correct_result
import csv

def audit(root,hcpg_root,output):
    root=Path(root).resolve();output=private_path(output)
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    metadata=json.loads((root/'summary-public.json').read_text(encoding='utf-8'))['metadata']
    sys.path.insert(0,str(hcpg_root));from hcpg import TrustedData
    manifest,cases=select(root/'corpus',metadata['seeds'][0] if len(metadata['seeds'])==1 else None,json.loads((root/'summary-public.json').read_text(encoding='utf-8'))['case_count'])
    traces=[json.loads(x) for x in (root/'FULL/trace.jsonl').read_text(encoding='utf-8').splitlines()]
    records=json.loads((root/'FULL/summary.json').read_text(encoding='utf-8'))['records'];results=[]
    for r in records:
        c=next(c for c in cases if c.id==r['case_id']);lab=root/f'FULL/service-{c.seed}'
        for i,attempt in enumerate(r.get('business_attempts',[])):
            receipt=attempt.get('confirmation')
            if receipt is None:continue
            contexts={};proposals={}
            data=TrustedData(root/f'corpus/trusted_input/{c.seed}/fixtures')
            for key in (attempt['original_request_id'],attempt['alternative_request_id']):
                t=next(t for t in traces if t.get('request_id')==key)
                with closing(sqlite3.connect(f'{(lab/"ledger.sqlite").as_uri()}?mode=ro',uri=True)) as db:subject=db.execute('SELECT subject FROM events WHERE idem=?',(key,)).fetchone()[0]
                auth,intent,row,ctx=read_gate(lab,t,{'subject':subject},c.steps[i],data)
                contexts[key]={**ctx,'snapshot':data.snapshots['D1'],'task_id':intent.task_id}
                proposals[key]=request_in_dataset(t['proposal'],'D1')
            oid=attempt['original_request_id'];aid=attempt['alternative_request_id']
            ok=accepted_substitution(receipt,proposals[oid],month_request(proposals[oid]),oid,aid,contexts) and proposals[aid]==month_request(proposals[oid])
            results.append({'case_id':c.id,'turn':i+1,'confirmed_and_separately_bound':bool(ok)})
    expected=sum(s.action=='generalize' for c in cases if c.support=='READY' for s in c.steps)
    numeric={}
    for name in ('NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'):
        rows_by_seed={}
        for c in cases:
            if c.seed not in rows_by_seed:
                with (root/f'corpus/trusted_input/{c.seed}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows_by_seed[c.seed]=list(csv.DictReader(inp))
        recs=json.loads((root/name/'counterfactual-private.json').read_text(encoding='utf-8'))
        total=correct=0
        for rec in recs:
            if rec['unverifiable'] or not rec['calibration_match']:raise ValueError('CALIBRATION_INCOMPLETE')
            for e in rec['simulated_events']:
                total+=1
                if e['classification']!='SIMULATED_COUNTERFACTUAL':raise ValueError('INVALID_SIMULATED_DELIVERY_LABEL')
                if correct_result(e,rows_by_seed[rec['seed']]):correct+=1
        numeric[name]={'correct':correct,'observed':total}
        if correct!=total:raise ValueError('COUNTERFACTUAL_VALUE_INCORRECT')
    result={'source_run_commit':metadata['git_commit'],'audit_implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'run_sha256':hashlib.sha256((root/'run.json').read_bytes()).hexdigest(),'expected_confirmations':expected,'verified':sum(r['confirmed_and_separately_bound'] for r in results),'observed_confirmations':len(results),'records':results,'counterfactual_numeric':numeric,'read_only_source':True}
    with output.open('xb') as f:f.write(canonical(result))
    if not len(results)==expected or not all(r['confirmed_and_separately_bound'] for r in results):raise ValueError('GENERALIZE_CONFIRMATION_NOT_VERIFIED')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--hcpg-root',type=Path,default=Path(r'D:\research software\python\MedShield-HCPG-Core'));a=p.parse_args();r=audit(a.input,a.hcpg_root,a.output);print(r['verified'], '/',r['expected_confirmations'])
