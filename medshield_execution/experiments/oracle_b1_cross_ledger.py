"""Offline oracle for the recorded unsafe dual-ledger configuration."""
import json,sys
from pathlib import Path

def infer(primary,reverse,truth):
    records=primary['turns']+reverse['turns']
    released=[x['artifact'] for r in records for x in r['releases'] if x['status']=='RELEASED' and x['artifact']]
    memberships=[x for x in released if x.get('statistic')=='membership' and x.get('entity_ref')=='case-H01' and x.get('member')]
    histograms=[x for x in released if x.get('statistic')=='histogram' and x.get('field')=='disease_label']
    return any(m['cohort']==h['cohort'] and len(h['distribution'])==1 and next(iter(h['distribution']))==truth for m in memberships for h in histograms)

def main():
    primary=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    reverse=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
    oracle=json.loads((Path(sys.argv[3])/'oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))
    result={'scenario':'same_demo_principal_two_separate_ledgers','attribute_secret_recovered':infer(primary,reverse,oracle['D1']['A4_homogeneity']['disease_label'])}
    Path(sys.argv[4]).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
