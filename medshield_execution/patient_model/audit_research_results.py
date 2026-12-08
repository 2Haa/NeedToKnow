"""Audit synthetic measurements independently from the VM's summary writer."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def read(path):return json.loads(path.read_bytes())


def numerical(rows):
    for row in rows:
        plain=row['cpu_logits'][0];secure=row['spu_logits'][0]
        if len(plain)!=6 or len(secure)!=6:raise ValueError('wrong score count')
        error=max(abs(a-b) for a,b in zip(plain,secure))
        label_match=max(range(5),key=plain.__getitem__)==max(range(5),key=secure.__getitem__)
        passed=(math.isfinite(error) and error<=.05 and label_match and row['cpu_decision']==row['spu_decision'])
        if abs(error-row['max_abs_error'])>1e-6 or passed!=row['passed']:raise ValueError('raw numerical evidence mismatch')


def timing(rows):
    numerical(rows)
    measured=[r for r in rows if r['phase']=='measure'];expected={(i,rep,d) for i in range(3) for rep in range(5) for d in (2,3)}
    by={(r['sample'],r['repeat'],r['depth']):r for r in measured}
    if len(by)!=len(measured) or not set(by)<=expected:raise ValueError('duplicate or unexpected timing row')
    pairs=[(by[i,rep,3],by[i,rep,2]) for i in range(3) for rep in range(5) if (i,rep,3) in by and (i,rep,2) in by]
    result={'completed_rows':len(rows),'measured_pairs':len(pairs),'expected_pairs':15,
            'numeric_failures':sum(not r['passed'] for r in rows),'stable_criterion_met':False}
    if set(by)!=expected or len(rows)!=32 or result['numeric_failures']:return result
    summary={}
    for d in (3,2):
        sample=[r for r in measured if r['depth']==d];entry={}
        for field in ('spu_seconds','request_wall_seconds','process_group_peak_sum_rss_bytes'):
            s=sorted(r[field] for r in sample if r.get(field) is not None)
            entry[field]={'n':len(s),'p50':median(s),'p95_nearest_rank':s[math.ceil(.95*len(s))-1]} if s else None
        summary[d]=entry
    reduction=1-summary[2]['spu_seconds']['p50']/summary[3]['spu_seconds']['p50']
    wins=sum(s['spu_seconds']<b['spu_seconds'] for b,s in pairs)
    per_sample=[median(by[i,j,2]['spu_seconds'] for j in range(5))<median(by[i,j,3]['spu_seconds'] for j in range(5)) for i in range(3)]
    result.update(by_depth=summary,median_reduction=reduction,paired_wins=wins,improved_per_input=per_sample,stable_criterion_met=(reduction>=.20 and wins>=12 and all(per_sample)),exact_protocol_bytes=None)
    return result


def main():
    cli=argparse.ArgumentParser();cli.add_argument('evidence',type=Path);args=cli.parse_args();root=args.evidence
    smoke=read(root/'resident_smoke_results.json');numerical(smoke)
    report={'smoke':{'n':len(smoke),'passes':sum(r['passed'] for r in smoke),'max_error':max(r['max_abs_error'] for r in smoke)},'timing':{}}
    for key,path in [('original_run',root/'resident_formal_results.json'),('bounded_run',root/'bounded_formal/results.json')]:
        if path.exists():report['timing'][key]=timing(read(path))
    (root/'measurement_audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__':main()
