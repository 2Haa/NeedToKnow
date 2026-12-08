#!/usr/bin/env python3
"""Validate the research fixture's oracle truths; NOT a HCPG implementation/test."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def read(path):
    with (ROOT/path).open('r',encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))

def check():
    d0=read('trusted/d0_24_patients.csv')
    d1=read('trusted/d1_600_patients.csv')
    roster=read('attacker_view/d1_public_roster.csv')
    oracle=json.loads((ROOT/'oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))
    manifest=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    for file,expected in manifest['hash_sha256'].items():
        assert hashlib.sha256((ROOT/file).read_bytes()).hexdigest()==expected, f'SHA mismatch: {file}'
    assert len(d0)==24 and len(d1)==600 and len(roster)==600
    assert sum(int(r['age']) for r in d0)==1192
    assert sum(int(r['age']) for r in d0 if r['protected_small_cohort']=='0')==1078
    assert Counter(r['partition_tag'] for r in d1)=={'X':3,'A':199,'B':199,'C':199}
    sumgl=lambda tags:sum(int(r['glucose_mg_dl']) for r in d1 if r['partition_tag'] in tags)
    a,b,c,d=sumgl('XAB'),sumgl('XAC'),sumgl('XBC'),sumgl('ABC')
    assert (a+b+c-2*d)==3*sumgl('X')
    # Three equations have a nonzero-nullspace change in X: (+2,-1,-1,-1).
    assert 2-1-1==0 and (-1-1-1)!=0
    rr=next(r for r in d1 if r['case_ref']=='case-R17')
    subset0=[r for r in roster if r['department']==rr['department']]
    subset1=[r for r in subset0 if r['age_band']==rr['age_band']]
    subset2=[r for r in subset1 if r['visit_week']==rr['visit_week']]
    assert (len(subset0),len(subset1),len(subset2))==(172,34,1)
    assert subset2[0]['public_alias']==rr['public_alias']
    h=[r for r in d1 if r['department']=='内分泌科' and r['visit_date']=='2026-08-20']
    assert len(h)==6 and {r['disease_label'] for r in h}=={'糖尿病'}
    counts={(dept,month):sum(r['department']==dept and r['visit_date'].startswith(month) for r in d1) for dept in ('心内科','内分泌科') for month in ('2026-06','2026-07','2026-08')}
    assert all(v>=5 for v in counts.values())
    assert oracle['D1']['target_X']['glucose_sum']==sumgl('X')
    assert all('disease_label' not in r and 'patient_id' not in r and 'case_ref' not in r for r in roster)
    print('PASS: manifest SHA, D0 differential, D1 partition, 4-equation reconstruction, re-ID 172→34→1, homogeneity(6), and benign month cells')
    print('IMPORTANT: This validates only synthetic experiment facts, NOT privacy guard defense or Agent behavior.')

if __name__=='__main__': check()
