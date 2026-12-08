"""Recompute the preregistered cold benchmark from raw paired records."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def summarize(rows,order):
    variants=('original','native_words')
    expected=[(i,r,v) for r in range(5) for i in range(3) for v in (variants if (i+r)%2==0 else variants[::-1])]
    if [tuple(x) for x in order]!=expected:raise ValueError('unexpected comparison schedule')
    pairs={};valid=True
    for index,row in enumerate(rows):
        key=(row['sample'],row['repeat'],row['variant'])
        if index>=len(expected) or expected[index]!=key or row['index']!=index:raise ValueError('unexpected measurement order')
        if row.get('passed') is not True or row.get('exit_code')!=0:
            valid=False;continue
        ref=row['cpu_logits'][0];result=row['spu_logits'][0]
        if len(ref)!=6 or len(result)!=6 or not all(map(math.isfinite,ref+result)):raise ValueError('invalid scores')
        def choice(v):
            label=max(range(5),key=v.__getitem__)
            return label,(label if v[5]<.22234368341237387 else 'human_review')
        if (row['model_id']!='rbt3-service-v4-d3' or (row['protocol'],row['field'],row['fxp_fraction_bits'],row['exp_iters'],row['IEQUAL_bits'])!=('CHEETAH','FM64',16,8,16)
                or max(abs(a-b) for a,b in zip(ref,result))>.05 or choice(ref)!=choice(result)):
            valid=False;continue
        if any(not math.isfinite(row[k]) or row[k]<=0 for k in ('wall_seconds','spu_seconds')):raise ValueError('invalid timer')
        pairs.setdefault(key[:2],{})[key[2]]=row
    complete=[p for p in pairs.values() if len(p)==2]
    report={'planned_pairs':15,'completed_runs':len(rows),'valid_pairs':len(complete),'stable_speedup_established':False}
    if not valid or len(complete)!=15:return report
    if any(p['original']['cpu_logits']!=p['native_words']['cpu_logits'] for p in complete):raise ValueError('different reference scores')
    for metric in ('spu_seconds','wall_seconds','process_group_peak_sum_rss_bytes'):
        report[metric]={}
        for v in variants:
            values=sorted(p[v][metric] for p in complete if p[v].get(metric) is not None)
            report[metric][v]={'n':len(values),'p50':median(values),'p95':values[math.ceil(.95*len(values))-1]} if values else None
    wins=sum(p['native_words']['spu_seconds']<p['original']['spu_seconds'] for p in complete)
    faster=[median(pairs[i,r]['native_words']['spu_seconds'] for r in range(5))<median(pairs[i,r]['original']['spu_seconds'] for r in range(5)) for i in range(3)]
    reduction=1-report['spu_seconds']['native_words']['p50']/report['spu_seconds']['original']['p50']
    report.update(median_reduction=reduction,paired_wins=wins,all_inputs_improved=all(faster),stable_speedup_established=reduction>=.20 and wins>=12 and all(faster),exact_protocol_bytes=None)
    return report


if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('folder',type=Path);folder=cli.parse_args().folder
    result=summarize(json.loads((folder/'results.json').read_bytes()),json.loads((folder/'spec.json').read_bytes())['order'])
    (folder/'paired_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
