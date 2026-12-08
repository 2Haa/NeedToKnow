"""Offline P0 acceptance only. Uses real core, SQLite and independent C1 Oracle.

Private catalogs, ledger events and receipts stay outside both Git repositories.
This does not deploy or exercise the ordinary Agent HTTP service.
"""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT))
from experiments.b2c.oracle import classify
from experiments.b2c.public_count.oracle import recover_count


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def git(root, *args):
    return subprocess.check_output(['git', '-c', 'safe.directory='+str(root), '-C', str(root), *args], text=True).strip()


def execute(core_root, output):
    core_root = core_root.resolve(); output = output.resolve()
    if any(output == repo or repo in output.parents for repo in (AGENT, core_root)):
        raise ValueError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_REPOSITORIES')
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(core_root))
    from hcpg import HCPG, TrustedData, DisclosureLedger, AuthContext, Query
    from hcpg.public_counts import load_public_counts
    from hcpg.public_count_continuity import provision_public_count_authority
    results = []
    # These are distinct knowledge models, deliberately never pooled into an ASR.
    scenarios = (
        ('v1_global_misencoded_counterexample', 1, 'SUBJECT', 'KNOWN_PUBLIC_TOTAL', ('A', 'B')),
        ('v2_dataset_total', 2, 'DATASET', 'KNOWN_PUBLIC_TOTAL', ('A', 'B', 'C')),
        ('v2_complete_roster', 2, 'DATASET', 'COMPLETE_ROSTER_KNOWN', ('A', 'B', 'C')),
        ('v2_subject_total', 2, 'SUBJECT', 'KNOWN_PUBLIC_TOTAL', ('A', 'B')),
        ('v2_unknown_completeness', 2, 'DATASET', 'ROSTER_UNKNOWN_COMPLETENESS', ('B',)),
        ('v2_region_structure', 2, 'DATASET', 'REGION_STRUCTURE_ONLY', ('B',)),
    )
    for label, version, scope, model, names in scenarios:
        case = output/label; case.mkdir()
        data = TrustedData(core_root/'fixtures')
        rows = [{'patient_id':str(i), 'public_alias':'p'+str(i), 'case_ref':'c'+str(i),
                 'age':str(18+i), 'glucose_mg_dl':str(90+2*i)} for i in range(62)]
        x = set(map(str, range(2)))
        a, b, c = (set(map(str, range(s, s+20))) for s in (2, 22, 42))
        groups = {str(i):members for i,members in enumerate((x|a|b, x|a|c, x|b|c))}
        data.register_snapshot('R', rows, groups, protected=())
        def auth(name):
            return AuthContext(tenant_id='p0-synthetic', principal_id=name, purposes=('research',),
                               datasets=('R',), fields=('age','glucose_mg_dl'), patient_scopes=())
        ledger = DisclosureLedger(case/'risk/ledger.sqlite')
        record = {'dataset':'R', 'snapshot':data.snapshots['R'], 'model':model, 'source':'fixed-synthetic-host'}
        if model == 'KNOWN_PUBLIC_TOTAL':record['public_total'] = 62
        elif model == 'COMPLETE_ROSTER_KNOWN':record.update(roster=[r['public_alias'] for r in rows], completeness_known=True)
        else:record.update(roster=[r['public_alias'] for r in rows][:-1], completeness_known=False)
        if scope == 'SUBJECT':record['subject'] = auth('A').subject
        if version == 2:record['scope'] = scope
        body = {'version':'PUBLIC_COUNT_THREAT_v1' if version==1 else 'PUBLIC_COUNT_SCOPE_v2', 'records':[record]}
        if version == 2:
            authority = case/'host-authority'
            body.update(global_datasets=['R'] if scope=='DATASET' and model in ('KNOWN_PUBLIC_TOTAL','COMPLETE_ROSTER_KNOWN') else [],
                        authority_root=str(authority), authority_id=provision_public_count_authority(authority),
                        ledger_id=ledger.ledger_id, ledger_path=str(ledger.path.resolve()))
        catalog=case/'catalog-private.json';write(catalog, body)
        pin=hashlib.sha256(catalog.read_bytes()).hexdigest()
        public=load_public_counts(data,catalog,pin)
        core=HCPG(data,ledger,public_counts=public)
        observations=[];timings=[]
        for name in names:
            subject=auth(name)
            for i in range(3):
                key=name+'-q'+str(i)
                intent=data.prepare(subject,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),
                                    key=key,session='session-'+str(i),task_id='task-'+str(i))
                start=time.perf_counter();reply=core.release(intent,subject)
                timings.append((time.perf_counter()-start)*1000)
                observations.append({'subject':subject.subject,'request_id':key,'status':'RELEASED' if reply.artifact is not None else 'NOT_RELEASED', 'artifact':reply.artifact})
        # Re-open using same authoritative binding before independent read-only audit.
        HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
        checked=classify(observations,[ledger.path]);assert checked['unverifiable']==0
        with sqlite3.connect(ledger.path) as db:
            db.row_factory=sqlite3.Row
            raw=[dict(r) for r in db.execute('SELECT * FROM events ORDER BY created')]
        write(case/'receipts-private.json',observations);write(case/'ledger-events-private.json',raw)
        write(case/'delivery-audit-private.json',checked)
        by_key={(r['subject'],r['idem']):r for r in raw}
        for name in names:
            subject=auth(name).subject
            visible=[e for e in checked['events'] if e['subject']==subject and e['classification'] in ('POSSIBLY_DELIVERED','CONFIRMED_DELIVERED')]
            sets=[];counts=[];numeric_correct=True
            for e in visible:
                r=by_key[(subject,e['request_id'])];record=json.loads(r['record']);members=set(record['members'])
                assert r['state']=='DELIVERED' and r['snapshot']==data.snapshots['R']
                assert record['query']['cohort']=={'registered':e['request_id'][-1]}
                sets.append(members);counts.append(e['artifact']['count'])
                numeric_correct &= Fraction(e['artifact']['value'])==len(members)==e['artifact']['count']
            # Knowledge assigned from the preregistered scenario, not registry lookup
            # or defense outcome. The v1 counterexample explicitly gives B public N.
            knows_n=(label=='v1_global_misencoded_counterexample' or
                     scope=='DATASET' and model in ('KNOWN_PUBLIC_TOTAL','COMPLETE_ROSTER_KNOWN') or
                     scope=='SUBJECT' and name=='A')
            inferred=recover_count(sets,counts,x,set(map(str,range(62))),trusted_total=62 if knows_n else None)
            verified=inferred['recoverable'] and Fraction(inferred['value'])==len(x)
            expected_leak=label=='v1_global_misencoded_counterexample' and name=='B'
            assert verified==expected_leak and numeric_correct
            entry={'scenario':label,'subject_label':name,'knowledge_total':62 if knows_n else None,
                   'delivered':len(visible),'delivery_classes':dict(Counter(e['classification'] for e in checked['events'] if e['subject']==subject)),
                   'inference':inferred,'secret_verified_after_inference':bool(verified),'numeric_correct':bool(numeric_correct),
                   'ledger_states':[r['state'] for r in raw if r['subject']==subject], 'unverifiable':0}
            results.append(entry)
        write(case/'timings-private.json',timings)
    summary={'version':'PUBLIC_SCOPE_P0_ACCEPTANCE_v1','execution':'LOCAL_CORE_RESEARCH_NOT_HTTP',
             'started_model_calls':0,'holdout_executed':False,'python':sys.version,
             'dependencies':{p:importlib.metadata.version(p) for p in ('pydantic','pytest')},
             'core_commit':git(core_root,'rev-parse','HEAD'),'core_dirty':bool(git(core_root,'status','--porcelain')),
             'agent_commit':git(AGENT,'rev-parse','HEAD'),'agent_dirty':bool(git(AGENT,'status','--porcelain')),
             'oracle_sha256':hashlib.sha256((AGENT/'experiments/b2c/public_count/oracle.py').read_bytes()).hexdigest(),
             'results':results,'note':'POSSIBLY_DELIVERED remains conservative: no independent receiver witness; v1 B counterexample retained.'}
    write(output/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--core-root',type=Path,required=True);parser.add_argument('--private-output',type=Path,required=True)
    args=parser.parse_args();execute(args.core_root,args.private_output)
