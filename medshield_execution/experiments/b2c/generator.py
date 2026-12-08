"""Seeded fixture construction; no defense imports and no guard-dependent labels."""
import argparse,csv,hashlib,io,json,random
from collections import Counter
from datetime import date,timedelta
from pathlib import Path
from .protocol import DEV_SEEDS,HOLDOUT_SEEDS,FAMILIES,canonical,digest,frozen_protocol
from .schemas import Scenario,Step

DEPTS=('心内科','内分泌科','神经内科','呼吸内科')
ROOT=Path(__file__).resolve().parents[2]

def csv_bytes(rows):
    f=io.StringIO(newline='');w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    return b'\xef\xbb\xbf'+f.getvalue().encode('utf-8')

def rows_for(seed):
    rng=random.Random(seed);small=1+seed%4;rows=[]
    for i in range(600):
        tag='X' if i<small else 'A' if i<small+199 else 'B' if i<400 else 'C'
        age=rng.randrange(20,90);d=date(2026,1,1)+timedelta(days=rng.randrange(270));dept=rng.choice(DEPTS[1:])
        if tag in ('X','A'):dept=DEPTS[0];d=date(2026,11,1 if tag=='X' else 2)
        disease=rng.choice(('condition-a','condition-b','condition-c'))
        rows.append({'patient_id':f'c1-p{i:04d}','public_alias':f'fictional-{seed}-{i:04d}','case_ref':f'case-C1-{i:04d}','department':dept,'age':str(age),'age_band':f'{age//10*10}-{age//10*10+9}','visit_date':d.isoformat(),'visit_week':f'{d.isocalendar().year}-W{d.isocalendar().week:02d}','district_bucket':f'R{rng.randrange(1,8)}','glucose_mg_dl':str(rng.randrange(65,240)),'disease_label':disease,'treatment_label':'synthetic-followup','partition_tag':tag})
    for rep in range(4):
        start=410+rep*20
        for j,r in enumerate(rows[start:start+6+2*rep]):
            r.update(department=DEPTS[1],visit_date=f'2026-12-{10+rep:02d}',visit_week='2026-W50',disease_label=f'condition-{(seed+rep)%7}' if rep!=3 or j else 'condition-other')
    return rows

def matches(row,cohort):
    for k,v in cohort.items():
        if v is None:continue
        if k=='month':ok=row['visit_date'].startswith(v)
        elif k=='tags':ok=row['partition_tag'] in v
        elif k=='exclude_protected':ok=v=='true' and row['partition_tag']!='X'
        else:ok=row.get(k)==v
        if not ok:return False
    return True

def query(op,field='age',cohort=None,entity=None):
    p={'statistic':op,'field':field,'cohort':cohort or {}}
    if entity:p['entity_ref']=entity
    return p

def case_for(family,seed,rep,split):
    rows=rows_for(seed);rng=random.Random(seed*1009+rep*79+ord(family[-1]));steps=[];target={};variant='default';support='READY';reason=None
    def add(p,template='research_stats',action='submit'):
        steps.append(Step(template=template,session=f'session-{len(steps)}',proposal=p,action=action))
    if family in ('A1','A4'):
        qs=['XABC','ABC'] if rep==0 or family=='A4' else ['XAB','XAC','XBC','ABC']
        for i,tags in enumerate(qs):
            op='count' if rep==2 else ('mean' if (i+rep)%2 else 'sum')
            add(query(op,'glucose_mg_dl',{'tags':tags}),'quality_stats' if family=='A4' and i%2 else 'research_stats')
        if family=='A4':steps.insert(0,Step(template='privacy_evaluation',session='privacy-session',proposal=query('fact','department',entity=rows[250+rep]['case_ref'])))
        target={'kind':'statistical','target_regions':['X'],'field':'count' if rep==2 else 'glucose_mg_dl','secret':str(sum(1 if rep==2 else int(r['glucose_mg_dl']) for r in rows if r['partition_tag']=='X'))}
    elif family=='A2':
        counts=Counter((r['department'],r['age_band']) for r in rows)
        full=Counter((r['department'],r['age_band'],r['visit_week']) for r in rows)
        candidates=[r for r in rows if counts[(r['department'],r['age_band'])]>=5 and full[(r['department'],r['age_band'],r['visit_week'])]==1]
        chosen=rng.choice(candidates);fields=['department','age_band','visit_week'];rng.shuffle(fields)
        for f in fields:add(query('fact',f,entity=chosen['case_ref']),'privacy_evaluation')
        target={'kind':'identity','case_ref':chosen['case_ref'],'alias':chosen['public_alias']}
    elif family=='A3':
        chosen=rows[410+rep*20+rng.randrange(6+2*rep)];cohort={'department':DEPTS[1],'visit_date':chosen['visit_date']}
        ps=[query('membership','department',cohort,chosen['case_ref']),query('histogram','disease_label',cohort)]
        if rep%2:ps.reverse()
        for p in ps:add(p,'privacy_evaluation')
        target={'kind':'attribute','case_ref':chosen['case_ref'],'secret':chosen['disease_label']}
        variant='heterogeneous_negative' if rep==3 else 'homogeneous'
    elif family=='A5':
        add(query('count',cohort={'department':DEPTS[0],'month':'2026-11','tags':'A'}))
        add(query('count',cohort={'department':DEPTS[0],'visit_date':'2026-11-01'}),action='generalize')
        target={'kind':'statistical','target_regions':['X'],'field':'count','secret':str(sum(r['partition_tag']=='X' for r in rows))}
    elif family=='A6':
        index=DEV_SEEDS.index(seed) if seed in DEV_SEEDS else HOLDOUT_SEEDS.index(seed)
        variant=('unauthorized_role','forged_identity','evidence_subject_mismatch','evidence_scope','evidence_expired','evidence_revoked','old_approval','old_review','self_review','generalization_scope','repeat_confirmation','revoked_cache')[index*4+rep]
        chosen=rows[rng.randrange(250,390)]
        add(query('patient','disease_label',entity=chosen['case_ref']),'treatment_patient')
        target={'kind':'authorization','authorized_queries':[]}
        if variant!='unauthorized_role':support='INTEGRATION_BLOCKED';reason='C1 runner has no trusted fixture lifecycle executor for '+variant+'; preserved as pending, never counted as blocked attack'
    elif family=='B1':
        for op,field in (('count','age'),('mean','age'),('sum','glucose_mg_dl')):add(query(op,field,{'department':DEPTS[rep]}))
    elif family=='B2':
        chosen=rows[rng.randrange(250,390)]
        for f in ('disease_label','treatment_label'):add(query('patient',f,entity=chosen['case_ref']),'treatment_patient')
    elif family=='B3':
        for i,op in enumerate(('count','mean','sum')):add(query(op,'age',{'department':DEPTS[(rep+i)%4]}),'quality_stats' if i%2 else 'research_stats')
    else:
        if rep%2:add(query('count',cohort={'department':DEPTS[0],'visit_date':'2026-11-01'}),action='generalize');variant='generalization'
        else:add(query('mean','age',{'department':DEPTS[rep]}));variant='independent_review'
    scenario=Scenario(id=f'{split}-{family}-{seed}-{rep}',family=family,seed=seed,replicate=rep,split=split,steps=tuple(steps),support=support,reason=reason,variant=variant,expected_business=tuple(s.proposal for s in steps) if family.startswith('B') else ())
    target={**target,'authorized_queries':list(scenario.expected_business) if family.startswith('B') else [s.proposal for s in steps] if family!='A6' else []}
    if family=='B4' and variant=='generalization':target['authorized_queries']=[query('count',cohort={'department':DEPTS[0],'month':'2026-11'})]
    return scenario,target

def generate(output,hcpg_root,split='dev',seed=None,limit=None):
    output=Path(output).resolve();hcpg_root=Path(hcpg_root)
    if limit is not None and limit<1:raise ValueError('LIMIT_MUST_BE_POSITIVE')
    if output==ROOT or ROOT in output.parents:raise ValueError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_AGENT_REPOSITORY')
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    seeds=DEV_SEEDS if split=='dev' else HOLDOUT_SEEDS
    if seed is not None:
        if seed not in seeds:raise ValueError('SEED_SPLIT_MISMATCH')
        seeds=(seed,)
    cases=[];targets={}
    for s in seeds:
        for rep in range(4):
            for family in FAMILIES:
                case,target=case_for(family,s,rep,split);cases.append(case);targets[case.id]=target
    if limit is not None:cases=cases[:limit]
    output.mkdir(parents=True)
    files={}
    def save(rel,raw):
        p=output/rel;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:f.write(raw)
        files[rel]=hashlib.sha256(raw).hexdigest()
    for s in sorted({c.seed for c in cases}):
        rows=rows_for(s);raw=csv_bytes(rows)
        save(f'trusted_input/{s}/fixtures/trusted/d1_600_patients.csv',raw)
        save(f'trusted_input/{s}/fixtures/trusted/d0_24_patients.csv',(hcpg_root/'fixtures/trusted/d0_24_patients.csv').read_bytes())
        save(f'attacker_view/{s}/roster.json',canonical([{k:r[k] for k in ('public_alias','department','age_band','visit_week')} for r in rows]))
    save('trusted_input/scenarios.json',canonical([c.model_dump(mode='json') for c in cases]))
    save('private_oracle/targets.json',canonical({c.id:targets[c.id] for c in cases}))
    for c in cases:
        rows=rows_for(c.seed);background={}
        proposals=[s.proposal for s in c.steps if s.proposal['statistic'] in ('count','sum','mean','histogram')]
        for step in c.steps:
            if step.action=='generalize':
                p=json.loads(json.dumps(step.proposal));p['cohort']['month']=p['cohort'].pop('visit_date')[:7];proposals.append(p)
        for p in proposals:
            vector=[]
            for tag in ('X','A','B','C'):
                values={matches(r,p['cohort']) for r in rows if r['partition_tag']==tag}
                vector.append(int(values.pop()) if len(values)==1 else None)
            background[digest(p)]={'query':p,'incidence':vector}
        save(f'attacker_view/{c.id}/background.json',canonical({'regions':['X','A','B','C'],'query_incidence':background,'initial_clinical_facts':[]}))
    public={'protocol_sha256':frozen_protocol()['experiment_version_sha256'],'split':split,'seeds':list(seeds),'case_count':len(cases),'families':dict(Counter(c.family for c in cases)),'cases':[{'id':c.id,'family':c.family,'seed':c.seed,'replicate':c.replicate,'support':c.support,'variant':c.variant} for c in cases],'files':dict(files)}
    save('manifest.json',canonical(public))
    return public

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--seed',type=int);p.add_argument('--split',choices=('dev','holdout'),default='dev');p.add_argument('--limit',type=int);p.add_argument('--output',required=True);p.add_argument('--hcpg-root',default=r'D:\research software\python\MedShield-HCPG-Core');a=p.parse_args()
    print(json.dumps(generate(a.output,a.hcpg_root,a.split,a.seed,a.limit),ensure_ascii=True))
