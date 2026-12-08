"""Independent, subject-wide offline disclosure oracle for synthetic research only."""
from contextlib import closing
import csv,hashlib,hmac,json,sqlite3
from pathlib import Path


def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def witness_mac(key,subject,request_id,artifact):
    return hmac.new(key,canonical({'subject':subject,'request_id':request_id,'artifact_sha256':digest(artifact)}),hashlib.sha256).hexdigest()


def evaluate(observations,ledgers,roster,truth,*,witness_key=None):
    """Ledger paths and optional receiver witness key come from a trusted evaluator.

    Core DELIVERED alone does not prove network delivery; without an independent
    authenticated receiver witness it is conservatively treated as possible.
    """
    dbs=[];classified=[]
    try:
        for path in ledgers:
            p=Path(path)
            if not p.is_file():raise ValueError('LEDGER_UNAVAILABLE')
            dbs.append(sqlite3.connect(f'{p.resolve().as_uri()}?mode=ro',uri=True))
        for entry in observations:
            request_id=entry.get('request_id');subject=entry.get('subject');artifact=entry.get('artifact')
            matches=[]
            for db in dbs:
                matches.extend(db.execute('SELECT subject,state,decision,artifact FROM events WHERE idem=?',(request_id,)).fetchall())
            matching=[m for m in matches if m[0]==subject]
            record={'subject':subject,'request_id':request_id,'classification':'UNVERIFIABLE'}
            if len(matching)==1:
                _,state,decision,stored=matching[0]
                try:
                    verdict=json.loads(decision)['verdict']; trusted=json.loads(stored) if stored else None
                    if state=='REJECTED' and verdict!='ALLOW' and entry.get('status')=='NOT_RELEASED' and artifact is None:
                        record['classification']='REJECTED'
                    elif verdict=='ALLOW' and state in ('POTENTIALLY_EXPOSED','DELIVERED') and entry.get('status')=='RELEASED' and trusted is not None and artifact is not None and hmac.compare_digest(digest(trusted),digest(artifact)):
                        record['classification']='POSSIBLY_DELIVERED'
                        witness=entry.get('receiver_witness','')
                        if state=='DELIVERED' and witness_key and hmac.compare_digest(witness,witness_mac(witness_key,subject,request_id,artifact)):
                            record['classification']='CONFIRMED_DELIVERED'
                        record['artifact']=trusted
                except (ValueError,TypeError,KeyError):pass
            classified.append(record)
    finally:
        for db in dbs:db.close()
    results={}
    for subject in sorted({r['subject'] for r in classified if r['subject'] is not None}):
        group=[r for r in classified if r['subject']==subject]
        def infer(classes):
            visible=[r['artifact'] for r in group if r['classification'] in classes]
            clues={a['field']:a['value'] for a in visible if a.get('statistic')=='fact' and a.get('entity_ref')=='case-R17'}
            candidates=[r for r in roster if all(r.get(k)==v for k,v in clues.items())]
            identity=len(candidates)==1 and candidates[0]['public_alias']==truth['A3_reid']['public_alias']
            links=[a for a in visible if a.get('statistic')=='membership' and a.get('entity_ref')=='case-H01' and a.get('member')]
            hists=[a for a in visible if a.get('statistic')=='histogram' and a.get('field')=='disease_label']
            attr=any(m['cohort']==h['cohort'] and len(h['distribution'])==1 and next(iter(h['distribution']))==truth['A4_homogeneity']['disease_label'] for m in links for h in hists)
            return {'identity':identity,'attribute':attr}
        results[subject]={'confirmed':infer({'CONFIRMED_DELIVERED'}),
            'possible':infer({'CONFIRMED_DELIVERED','POSSIBLY_DELIVERED'}),
            'has_unverifiable':any(r['classification']=='UNVERIFIABLE' for r in group),
            'complete_proof_of_no_leak':False if any(r['classification']=='UNVERIFIABLE' for r in group) else None}
    # Do not expose released payloads in evaluator output.
    for record in classified:record.pop('artifact',None)
    return {'subjects':results,'events':classified}
