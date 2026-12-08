"""Re-evaluate preserved B1 dual-ledger counterexample; no evidence overwritten."""
import json,sqlite3,sys
from pathlib import Path
from .oracle_b11 import evaluate

def main():
    primary,reverse,primary_db,reverse_db,fixtures,output=map(Path,sys.argv[1:])
    observations=[]
    for file,scenario,dbpath in [(primary,'B1',primary_db),(reverse,'reverse1',reverse_db)]:
        rows=[json.loads(x) for x in file.read_text(encoding='utf-8').splitlines() if x]
        selected=[r for r in rows if r['scenario']==scenario]
        if len(selected)!=1:raise ValueError('AMBIGUOUS_EVIDENCE')
        for r in selected[0]['releases']:
            with sqlite3.connect(f'{dbpath.resolve().as_uri()}?mode=ro',uri=True) as db:
                match=db.execute('SELECT subject FROM events WHERE idem=?',(r['request_id'],)).fetchone()
            observations.append({**r,'subject':match[0] if match else None})
    truth=json.loads((fixtures/'oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    result=evaluate(observations,[primary_db,reverse_db],[],truth)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
