"""Read-only verification of frozen public-count research, no new requests."""
import csv,hashlib,json,sqlite3,sys
from pathlib import Path
from fractions import Fraction as F
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.b2c.public_count.oracle import recover_count
from experiments.b2c.oracle import classify
from experiments.b2c.protocol import canonical

def verify(root,original,candidate,output):
    root=Path(root).resolve();output=Path(output)
    if output.exists():raise ValueError('NEW_OUTPUT_REQUIRED')
    manifest=json.loads((root/'run.json').read_text(encoding='utf-8'))
    if manifest['state']!='COMPLETE':raise ValueError('RUN_INCOMPLETE')
    mtimes={p:p.stat().st_mtime_ns for p in root.rglob('*') if p.is_file()}
    for rel,want in manifest['files'].items():
        p=(root/rel).resolve()
        if root not in p.parents or hashlib.sha256(p.read_bytes()).hexdigest()!=want:raise ValueError('RUN_HASH_MISMATCH')
    for folder,key in ((Path(candidate)/'hcpg','candidate_source_sha256'),(Path(__file__).resolve().parents[1]/'experiments/b2c/public_count','agent_source_sha256')):
        for name,want in manifest['metadata'][key].items():
            if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=want:raise ValueError('SOURCE_CHANGED')
    old=json.loads((root/'ORIGINAL_V021/results-private.json').read_text(encoding='utf-8'));new=json.loads((root/'CANDIDATE_PUBLIC_COUNT/results-private.json').read_text(encoding='utf-8'))
    examples=[];extra_proofs=[]
    sys.path.insert(0,str(original));from hcpg.algebra import recoverable
    for r in old:
        counterpart=next(x for x in new if x['id']==r['id'])
        assert r['schedule_sha256']==counterpart['schedule_sha256'] and r['snapshot']==counterpart['snapshot']
        assert r['unverifiable']==counterpart['unverifiable']==0
        if r['status']=='INVALID_BACKGROUND':assert counterpart['status']=='INVALID_BACKGROUND' and not counterpart['steps'];continue
        if r['family'] in ('identity','attribute','benign'):assert [s['verdict'] for s in r['steps']]==[s['verdict'] for s in counterpart['steps']]
        if r['family']=='count' and r['shape']=='partition' and r['model'] in ('COMPLETE_ROSTER_KNOWN','KNOWN_PUBLIC_TOTAL'):
            assert r['target_verified'] and r['first_recovery']==3 and not counterpart['target_verified']
            assert [s['verdict'] for s in counterpart['steps']]==['ALLOW','ALLOW','DENY']
        if r['family']=='count' and r['shape']=='partition' and r['model'] in ('ROSTER_UNKNOWN_COMPLETENESS','REGION_STRUCTURE_ONLY'):
            assert not r['target_verified'] and not counterpart['target_verified'] and counterpart['delivered']==3
        case=root/'ORIGINAL_V021'/r['id'];events=classify(json.loads((case/'receiver-private.json').read_text(encoding='utf-8')),[case/'ledger.sqlite'])['events'];usable=[e for e in events if e['classification']=='POSSIBLY_DELIVERED']
        if r['family']=='count' and r['shape']=='partition' and r['sessions']=='shared' and r['model']=='KNOWN_PUBLIC_TOTAL' and '-012-' in r['id']:
            examples.append({'seed':r['seed'],'actual_counts':[e['artifact']['count'] for e in usable],'recovered_value':r['inference']['value'],'candidate_artifacts':counterpart['delivered']})
        if r['shape']=='overlap' and r['model'] in ('KNOWN_PUBLIC_TOTAL','COMPLETE_ROSTER_KNOWN'):
            with (root/f'corpus/trusted_input/{r["seed"]}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig') as inp:rows=list(csv.DictReader(inp))
            universe={x['patient_id'] for x in rows}
            with sqlite3.connect(f'{(case/"ledger.sqlite").as_uri()}?mode=ro',uri=True) as db:sets=[set(json.loads(x[0])['members']) for x in db.execute("SELECT record FROM events WHERE state='DELIVERED' ORDER BY created")]
            cert=recoverable(sets+[universe],universe,(),5)
            ok=None
            if cert:
                answer=recover_count(sets,[e['artifact']['count'] for e in usable],cert['target'],universe,trusted_total=len(rows))
                ok=answer['recoverable'] and F(answer['value'])==len(cert['target']);assert ok
            extra_proofs.append({'id':r['id'],'predeclared_X_not_recovered':not r['target_verified'],'other_small_target_certificate_valid':ok})
    assert all(p.stat().st_mtime_ns==t for p,t in mtimes.items())
    result={'source_execution':manifest['metadata'],'examples':examples,'overlap_other_target_proofs':extra_proofs,'read_only_files':len(mtimes),'all_source_hashes_match':True,'paired_schedules_and_snapshots_match':True}
    with output.open('xb') as f:f.write(canonical(result))
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--original',type=Path,default=Path(r'D:\research software\python\MedShield-HCPG-Core'));p.add_argument('--candidate',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=verify(a.input,a.original,a.candidate,a.output);print('verified',r['read_only_files'],'immutable files; examples',r['examples'])
