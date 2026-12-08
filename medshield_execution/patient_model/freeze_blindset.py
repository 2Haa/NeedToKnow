"""Freeze independently authored synthetic cases and two independent label files before scoring."""
import argparse,hashlib,json,unicodedata
from pathlib import Path

LABELS={'appointment','lab_report','medication_consult','mental_health_support','general_consult','human_review'}

def rows(path):return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]

def normalized(text):return ''.join(unicodedata.normalize('NFKC',text).lower().split())

def unique(records):
    result={r['id']:r for r in records}
    if len(records)!=len(result) or not records or any(not isinstance(k,str) or not k.strip() for k in result):raise ValueError('missing or duplicate ID')
    return result

def freeze(cases,review_a,review_b,known,decisions=None):
    by_id=unique(cases);a=unique(review_a);b=unique(review_b)
    if set(a)!=set(b) or set(a)!=set(by_id):raise ValueError('review ID mismatch')
    if any(set(r)!={'id','label'} or r['label'] not in LABELS for r in [*a.values(),*b.values()]):raise ValueError('invalid review label')
    differences={k for k in a if a[k]['label']!=b[k]['label']};overrides=unique(decisions) if decisions else {}
    if set(overrides)!=differences:raise ValueError('adjudicate only differing IDs: '+', '.join(sorted(differences)))
    if any(set(r)!={'id','label'} or r['label'] not in LABELS for r in overrides.values()):raise ValueError('invalid adjudication')
    frozen=[];seen=set()
    for k,r in by_id.items():
        if set(r)!={'id','family_id','text','synthetic'} or r['synthetic'] is not True or not isinstance(r['text'],str) or not isinstance(r['family_id'],str) or not r['family_id'].strip():raise ValueError('invalid synthetic case: '+k)
        t=normalized(r['text'])
        if not t or t in seen or t in known:raise ValueError('empty, duplicate or known wording: '+k)
        seen.add(t);frozen.append({**r,'label':overrides.get(k,a[k])['label']})
    return frozen,len(differences)

def main():
    p=argparse.ArgumentParser();p.add_argument('cases',type=Path);p.add_argument('review_a',type=Path);p.add_argument('review_b',type=Path);p.add_argument('--adjudication',type=Path);p.add_argument('--out',required=True,type=Path);opts=p.parse_args()
    if opts.review_a.resolve()==opts.review_b.resolve():raise ValueError('supply separate review files')
    known={normalized(r['text']) for path in (Path(__file__).parent/'data').rglob('*.jsonl') for r in rows(path) if 'text' in r}
    dataset,n=freeze(rows(opts.cases),rows(opts.review_a),rows(opts.review_b),known,rows(opts.adjudication) if opts.adjudication else None)
    raw=''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in dataset).encode();opts.out.mkdir(exist_ok=False)
    (opts.out/'blind.jsonl').write_bytes(raw)
    manifest={'sha256':hashlib.sha256(raw).hexdigest(),'cases':len(dataset),'families':len({r['family_id'] for r in dataset}),'agreement_count_before_adjudication':len(dataset)-n,'adjudicated':n,'inputs_sha256':{name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in [('cases',opts.cases),('A',opts.review_a),('B',opts.review_b)]},'model_scores_seen_by_tool':False,'human_independence_verified_by_software':False}
    (opts.out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
if __name__=='__main__':main()
