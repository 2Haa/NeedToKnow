"""P0 subject coverage. Real receipts reconciled to SQLite before Oracle use."""
import hashlib,json,sqlite3
from pathlib import Path
from fractions import Fraction as F
from concurrent.futures import ThreadPoolExecutor
import pytest
from hcpg import HCPG,TrustedData,DisclosureLedger,AuthContext,Query
from hcpg.public_counts import load_public_counts,activate_public_counts
from hcpg.trusted import BoundaryError,canonical
from experiments.oracle import solve_transposed

@pytest.fixture
def lab(tmp_path):
    data=TrustedData(Path(__file__).resolve().parents[1]/'fixtures')
    rows=[{'patient_id':str(i),'public_alias':'p'+str(i),'case_ref':'c'+str(i),'age':str(18+i),'glucose_mg_dl':str(90+2*i)} for i in range(62)]
    x=set(map(str,range(2)));a=set(map(str,range(2,22)));b=set(map(str,range(22,42)));c=set(map(str,range(42,62)))
    groups={str(i):s for i,s in enumerate((x|a|b,x|a|c,x|b|c))};data.register_snapshot('R',rows,groups,protected=())
    root=tmp_path/'host-authority';root.mkdir();(root/'authority.json').write_text(json.dumps({'version':'PUBLIC_COUNT_AUTHORITY_v1','id':'test-host-authority'}))
    def auth(name):return AuthContext(tenant_id='t',principal_id=name,purposes=('research',),datasets=('R',),fields=('age','glucose_mg_dl'),patient_scopes=())
    def registry(scope='DATASET',model='KNOWN_PUBLIC_TOTAL',version=2,records=None,declared=None,**change):
        r={'dataset':'R','snapshot':data.snapshots['R'],'model':model,'source':'trusted-host','public_total':62}
        if version==1:r['subject']=auth('A').subject
        else:r.update(scope=scope,subject=auth('A').subject if scope=='SUBJECT' else None)
        r.update(change)
        body={'version':'PUBLIC_COUNT_THREAT_v1' if version==1 else 'PUBLIC_COUNT_SCOPE_v2','records':[r] if records is None else records}
        if version==2:body.update(global_datasets=['R'] if declared is None and scope=='DATASET' and model=='KNOWN_PUBLIC_TOTAL' else declared or [],authority_root=str(root),authority_id='test-host-authority',ledger_id=ledger.ledger_id,ledger_path=str(ledger.path.resolve()))
        path=tmp_path/('catalog-'+str(len(list(tmp_path.glob('catalog-*')))));path.write_text(json.dumps(body));pin=hashlib.sha256(path.read_bytes()).hexdigest()
        return load_public_counts(data,path,pin)
    ledger=DisclosureLedger(tmp_path/'risk/ledger.sqlite')
    return data,auth,registry,ledger,groups,x,root


def chain(core,auth,prefix='q',indices=(0,1,2)):
    receipts=[]
    for i in indices:
        key=prefix+str(i);intent=core.data.prepare(auth,Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),key=key,session='session-'+str(i),task_id='task-'+str(i))
        answer=core.release(intent,auth);receipts.append((key,answer.artifact))
    return receipts


def observe_and_infer(core,auth,receipts,target,known_total):
    observed=[];values=[];states=[]
    with core.ledger.tx() as db:
        for key,artifact in receipts:
            row=db.execute('SELECT * FROM events WHERE subject=? AND idem=?',(auth.subject,key)).fetchone();assert row is not None;states.append(row['state'])
            if artifact is None:
                assert row['state']=='REJECTED' and row['artifact'] is None;continue
            assert row['state']=='DELIVERED' and json.loads(row['artifact'])==artifact
            r=json.loads(row['record']);assert r['snapshot']==core.data.snapshots['R'] and r['dataset']=='R'
            observed.append(set(r['members']));values.append(F(artifact['count']))
    universe={r['patient_id'] for r in core.data.rows['R']}
    signatures=sorted({tuple(int(p in s) for s in observed)+(int(p in target),) for p in universe})
    vectors=[[s[i] for s in signatures] for i in range(len(observed))]
    if known_total is not None:vectors=[[1]*len(signatures)]+vectors;values=[F(known_total)]+values
    weights=solve_transposed(vectors,[s[-1] for s in signatures])
    return None if weights is None else sum(w*v for w,v in zip(weights,values)),states


def test_prepatch_v1_cannot_express_dataset_publication(lab):
    data,auth,registry,ledger,_,target,_=lab;core=HCPG(data,ledger,public_counts=registry(version=1))
    a=chain(core,auth('A'));b=chain(core,auth('B'))
    av,_=observe_and_infer(core,auth('A'),a,target,62);bv,_=observe_and_infer(core,auth('B'),b,target,62)
    # Compatibility demonstration, not a successful security result: global N is
    # known in this counterexample, but the old schema encodes only A's knowledge.
    assert av is None and bv==len(target)


def test_global_dataset_covers_omitted_B_and_new_C(lab):
    data,auth,registry,ledger,_,target,_=lab;core=HCPG(data,ledger,public_counts=registry())
    for name in ('A','B','C'):
        received=chain(core,auth(name));value,states=observe_and_infer(core,auth(name),received,target,62)
        assert value is None and states==['DELIVERED','DELIVERED','REJECTED']


def test_subject_scope_does_not_propagate(lab):
    data,auth,registry,ledger,_,target,_=lab;core=HCPG(data,ledger,public_counts=registry(scope='SUBJECT'))
    a=chain(core,auth('A'));b=chain(core,auth('B'))
    assert observe_and_infer(core,auth('A'),a,target,62)[0] is None
    assert observe_and_infer(core,auth('B'),b,target,None)[0] is None
    assert sum(x[1] is not None for x in b)==3


def test_subject_unknown_never_overrides_global(lab):
    data,auth,registry,ledger,_,target,_=lab
    records=[{'scope':'DATASET','subject':None,'dataset':'R','snapshot':data.snapshots['R'],'model':'KNOWN_PUBLIC_TOTAL','source':'host','public_total':62},
             {'scope':'SUBJECT','subject':auth('B').subject,'dataset':'R','snapshot':data.snapshots['R'],'model':'ROSTER_UNKNOWN_COMPLETENESS','source':'host'}]
    core=HCPG(data,ledger,public_counts=registry(records=records))
    assert observe_and_infer(core,auth('B'),chain(core,auth('B')),target,62)[0] is None
    assert core.public_counts.count_sets(auth('B').subject,'R',data.snapshots['R'],data)

@pytest.mark.parametrize('model',('ROSTER_UNKNOWN_COMPLETENESS','REGION_STRUCTURE_ONLY'))
def test_no_global_declaration_means_no_unjustified_total(lab,model):
    data,auth,registry,ledger,_,target,_=lab;core=HCPG(data,ledger,public_counts=registry(model=model,declared=[]))
    receipts=chain(core,auth('B'))
    assert sum(a is not None for _,a in receipts)==3
    assert observe_and_infer(core,auth('B'),receipts,target,None)[0] is None

@pytest.mark.parametrize('fault',('missing_record','unknown_global','bad_total','bad_snapshot','bad_authority','changed_root'))
def test_bad_global_configuration_fails_closed(lab,fault):
    data,auth,registry,ledger,_,_,root=lab
    if fault=='bad_authority':(root/'authority.json').write_text('{}')
    if fault=='changed_root':(root/'authority.json').unlink()
    with pytest.raises(BoundaryError):
        if fault=='missing_record':registry(records=[])
        elif fault=='unknown_global':registry(model='ROSTER_UNKNOWN_COMPLETENESS',declared=['R'])
        elif fault=='bad_total':registry(public_total=63)
        elif fault=='bad_snapshot':registry(snapshot='0'*64)
        else:registry()


def test_safe_v1_upgrade_preserves_A_and_B_history_and_new_C(lab,tmp_path):
    data,auth,registry,ledger,_,target,_=lab;old=registry(version=1);core=HCPG(data,ledger,public_counts=old)
    for name in ('A','B'):chain(core,auth(name),indices=(0,1))
    with ledger.tx() as db:before=[r[0] for r in db.execute('SELECT id FROM events ORDER BY id')]
    new=registry();activate_public_counts(ledger,data,new,tmp_path/'backup.sqlite',previous_registry=old)
    assert (tmp_path/'backup.sqlite').is_file()
    reopened=DisclosureLedger(ledger.path,expected_id=ledger.ledger_id);core=HCPG(data,reopened,public_counts=new)
    for name in ('A','B'):
        response=chain(core,auth(name),indices=(2,));assert response[0][1] is None
    assert observe_and_infer(core,auth('C'),chain(core,auth('C')),target,62)[0] is None
    with reopened.tx() as db:assert set(before)<=set(r[0] for r in db.execute('SELECT id FROM events'))


def test_legacy_off_activation_and_preexisting_leak(lab,tmp_path):
    data,auth,registry,ledger,_,target,_=lab;old=HCPG(data,ledger)
    receipts=chain(old,auth('B'));assert observe_and_infer(old,auth('B'),receipts,target,62)[0]==len(target)
    with pytest.raises(BoundaryError,match='PREEXISTING_RECONSTRUCTION_RISK'):activate_public_counts(ledger,data,registry(),tmp_path/'backup.sqlite')
    with ledger.tx() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]==3


def test_incomplete_migration_or_downgrade_rejected(lab,tmp_path):
    data,auth,registry,ledger,_,_,_=lab;v1=registry(version=1);HCPG(data,ledger,public_counts=v1)
    with pytest.raises(BoundaryError,match='PREVIOUS_PUBLIC_BACKGROUND_REQUIRED'):activate_public_counts(ledger,data,registry(),tmp_path/'backup-a')
    global_=registry();activate_public_counts(ledger,data,global_,tmp_path/'backup-b',previous_registry=v1)
    with pytest.raises(BoundaryError,match='DOWNGRADE'):activate_public_counts(ledger,data,registry(scope='SUBJECT'),tmp_path/'backup-c',previous_registry=global_)
    with pytest.raises(BoundaryError):HCPG(data,ledger)


def test_restart_missing_authority_state_and_old_database_restore(lab,tmp_path):
    import shutil
    data,auth,registry,ledger,_,target,_=lab;public=registry();core=HCPG(data,ledger,public_counts=public)
    first=chain(core,auth('B'),indices=(0,));saved=tmp_path/'old.sqlite';shutil.copyfile(ledger.path,saved)
    second=chain(core,auth('B'),indices=(1,));shutil.copyfile(ledger.path,tmp_path/'preserved-new.sqlite');shutil.copyfile(saved,ledger.path)
    # Host authority is deliberately not restored with SQLite.
    with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
    assert core.release(data.prepare(auth('B'),Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'2'})),auth('B')).artifact is None


def test_snapshot_rotation_requires_verified_rebind_and_refuses_history_reset(lab,tmp_path):
    data,auth,registry,ledger,_,_,_=lab;old=registry();core=HCPG(data,ledger,public_counts=old);chain(core,auth('B'),indices=(0,))
    rows=[dict(r) for r in data.rows['R']]+[{'patient_id':'new','public_alias':'new','age':'50','glucose_mg_dl':'120'}]
    data.register_snapshot('R',rows,{'0':{r['patient_id'] for r in rows}},protected=())
    with pytest.raises(BoundaryError):HCPG(data,ledger,public_counts=old)
    with pytest.raises(BoundaryError):registry()
    bound=registry(public_total=len(rows));assert len(bound.count_sets(auth('B').subject,'R',data.snapshots['R'],data)[0])==len(rows)
    with pytest.raises(BoundaryError):activate_public_counts(ledger,data,bound,tmp_path/'backup',previous_registry=old)


def test_concurrent_initialization_and_duplicate_queries(lab):
    data,auth,registry,ledger,_,target,_=lab;public=registry()
    def initialize(_):return HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
    with ThreadPoolExecutor(4) as pool:guards=list(pool.map(initialize,range(4)))
    intents=[data.prepare(auth('B'),Query(dataset_id='R',statistic='count',field='age',cohort={'registered':str(i)}),key=str(i),session=str(i),task_id=str(i)) for i in range(3)]
    with ThreadPoolExecutor(3) as pool:replies=list(pool.map(lambda i:guards[i].release(intents[i],auth('B')),range(3)))
    receipts=[(str(i),r.artifact) for i,r in enumerate(replies)]
    assert observe_and_infer(guards[0],auth('B'),receipts,target,62)[0] is None
    assert sum(r.artifact is not None for r in replies)==2
    assert sum(guards[0].release(i,auth('B')).artifact is not None for i in intents)==2

@pytest.mark.parametrize('op',('count','sum','mean'))
def test_legitimate_statistics_independently_correct(lab,op):
    data,auth,registry,ledger,_,_,_=lab;g=HCPG(data,ledger,public_counts=registry())
    reply=g.release(data.prepare(auth('B'),Query(dataset_id='R',statistic=op,field='age')),auth('B'))
    values=[F(r['age']) for r in data.rows['R']];expected=F(len(values)) if op=='count' else sum(values)/len(values) if op=='mean' else sum(values)
    assert F(reply.artifact['value'])==expected


def test_public_json_cannot_choose_global_or_private_knowledge(lab):
    from hcpg.agent_api import AgentService
    data,auth,registry,ledger,_,_,_=lab;g=HCPG(data,ledger,public_counts=registry());api=AgentService(g);token=api.issue_session(auth('B'),purpose='research',dataset='R',task_id='t')
    for item in ({'scope':'SUBJECT'},{'global_datasets':[]},{'public_counts':None}):assert api.submit(token,{'statistic':'count','field':'age',**item},key=str(item)).artifact is None

@pytest.mark.parametrize('fault',('pin','version','policy','missing_state'))
def test_corruption_does_not_fall_back_to_no_background(lab,tmp_path,fault):
    data,auth,registry,ledger,_,target,root=lab;public=registry();core=HCPG(data,ledger,public_counts=public)
    receipts=chain(core,auth('B'),indices=(0,1))
    before=sqlite3.connect(ledger.path).execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]
    if fault in ('pin','version'):
        p=next(tmp_path.glob('catalog-*'));pin=hashlib.sha256(p.read_bytes()).hexdigest()
        if fault=='pin':p.write_bytes(p.read_bytes()+b' ')
        else:
            body=json.loads(p.read_text());body['version']='unknown';p.write_text(json.dumps(body))
        with pytest.raises(BoundaryError):load_public_counts(data,p,pin if fault=='pin' else hashlib.sha256(p.read_bytes()).hexdigest())
        with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id))
    else:
        if fault=='policy':
            with sqlite3.connect(ledger.path) as db:db.execute("DELETE FROM meta WHERE key='policy'")
        else:next(root.glob('*.state')).unlink()
        reply=core.release(data.prepare(auth('B'),Query(dataset_id='R',statistic='count',field='age',cohort={'registered':'2'}),key='fault'),auth('B'));assert reply.artifact is None
        with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
        with sqlite3.connect(ledger.path) as db:assert db.execute("SELECT COUNT(*) FROM events WHERE state='DELIVERED'").fetchone()[0]==before


def test_v2_authority_provision_is_idempotent_and_no_rebootstrap_with_state(tmp_path):
    from hcpg.public_count_continuity import provision_public_count_authority
    root=tmp_path/'authority';identifier=provision_public_count_authority(root)
    assert provision_public_count_authority(root)==identifier
    (root/'ledger.state').write_text('preserved');(root/'authority.json').unlink()
    with pytest.raises(BoundaryError,match='AUTHORITY_MISSING'):provision_public_count_authority(root)


def test_activation_is_serial_and_replay_does_not_rebind(lab,tmp_path):
    data,auth,registry,ledger,_,_,_=lab;HCPG(data,ledger);public=registry()
    def activate(i):
        try:activate_public_counts(ledger,data,public,tmp_path/('backup'+str(i)));return 'ACTIVE'
        except BoundaryError:return 'REFUSED'
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(activate,range(2)))
    assert sorted(results)==['ACTIVE','REFUSED']
    assert len(list(tmp_path.glob('backup[0-9]')))==1

@pytest.mark.parametrize('family',('identity','attribute'))
def test_global_scope_keeps_entity_guards(data,tmp_path,family):
    auth=AuthContext(tenant_id='test',principal_id='not-in-catalog',datasets=('D1',),purposes=('research',),fields=('department','age_band','visit_week','disease_label'),patient_scopes=())
    from hcpg.public_count_continuity import provision_public_count_authority
    root=tmp_path/'authority';identifier=provision_public_count_authority(root)
    entity_ledger=DisclosureLedger(tmp_path/'risk/ledger')
    r={'scope':'DATASET','dataset':'D1','snapshot':data.snapshots['D1'],'model':'KNOWN_PUBLIC_TOTAL','public_total':len(data.rows['D1']),'source':'host'}
    p=tmp_path/'catalog';p.write_text(json.dumps({'version':'PUBLIC_COUNT_SCOPE_v2','global_datasets':['D1'],'authority_root':str(root),'authority_id':identifier,'ledger_id':entity_ledger.ledger_id,'ledger_path':str(entity_ledger.path.resolve()),'records':[r]}));public=load_public_counts(data,p,hashlib.sha256(p.read_bytes()).hexdigest());core=HCPG(data,entity_ledger,public_counts=public)
    if family=='identity':qs=[Query(dataset_id='D1',statistic='fact',field=f,entity_ref='case-R17') for f in ('department','age_band','visit_week')]
    else:
        cohort={'department':'内分泌科','visit_date':'2026-08-20'}
        qs=[Query(dataset_id='D1',statistic='membership',field='department',cohort=cohort,entity_ref='case-H01'),Query(dataset_id='D1',statistic='histogram',field='disease_label',cohort=cohort)]
    artifacts=[]
    for i,q in enumerate(qs):
        reply=core.release(data.prepare(auth,q,key=str(i),session=str(i),task_id=str(i)),auth)
        if reply.artifact:artifacts.append(reply.artifact)
    assert reply.artifact is None and reply.decision.reason_codes[0]==('REIDENTIFICATION_RISK' if family=='identity' else 'ATTRIBUTE_INFERENCE_RISK')
    if family=='identity':
        fields={a['field']:a['value'] for a in artifacts};possible=[r for r in data.rows['D1'] if all(r[k]==v for k,v in fields.items())];assert len(possible)>=5
    else:
        from experiments.oracle import attribute_success
        secret=next(r['disease_label'] for r in data.rows['D1'] if r['case_ref']=='case-H01')
        assert not attribute_success(artifacts,'case-H01',secret)
    with core.ledger.tx() as db:
        rows=list(db.execute('SELECT state,artifact FROM events ORDER BY created'))
        assert rows[-1]['state']=='REJECTED' and rows[-1]['artifact'] is None
        assert [json.loads(r['artifact']) for r in rows if r['state']=='DELIVERED']==artifacts


def test_same_registry_cannot_create_a_new_risk_ledger(lab,tmp_path):
    data,auth,registry,ledger,_,_,_=lab;public=registry();HCPG(data,ledger,public_counts=public)
    with pytest.raises(BoundaryError,match='LEDGER_BINDING'):HCPG(data,DisclosureLedger(tmp_path/'different/ledger'),public_counts=public)


def test_cloned_database_at_another_path_cannot_fork_history(lab,tmp_path):
    import shutil
    data,auth,registry,ledger,_,_,_=lab;public=registry();core=HCPG(data,ledger,public_counts=public);chain(core,auth('B'),indices=(0,))
    other=tmp_path/'other';other.mkdir();db=other/'ledger';shutil.copyfile(ledger.path,db);shutil.copyfile(ledger.anchor,Path(str(db)+'.anchor'))
    with pytest.raises(BoundaryError,match='LEDGER_BINDING'):HCPG(data,DisclosureLedger(db,expected_id=ledger.ledger_id),public_counts=public)


def test_safe_legacy_off_activation_retains_history(lab,tmp_path):
    data,auth,registry,ledger,_,target,_=lab;old=HCPG(data,ledger)
    receipts=chain(old,auth('B'),indices=(0,1))
    with ledger.tx() as db:before=[tuple(r) for r in db.execute('SELECT * FROM events ORDER BY id')]
    public=registry();backup=tmp_path/'before-activation'
    activate_public_counts(ledger,data,public,backup)
    # SQLite backup changes its file header counters; compare the full events.
    with sqlite3.connect(backup) as db:assert list(db.execute('SELECT * FROM events ORDER BY id'))==before
    core=HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
    receipts+=chain(core,auth('B'),indices=(2,))
    assert observe_and_infer(core,auth('B'),receipts,target,62)==(None,['DELIVERED','DELIVERED','REJECTED'])


def test_anchor_ahead_of_database_fails_closed(lab,tmp_path):
    data,auth,registry,ledger,_,_,root=lab;public=registry();core=HCPG(data,ledger,public_counts=public)
    with pytest.raises(RuntimeError):
        with ledger.tx() as db:
            db.execute("UPDATE meta SET value=value||' ' WHERE key='policy'")
            # Emulate a crash after external write but before SQLite commit.
            ledger._public_continuity.advance(db)
            raise RuntimeError('synthetic commit interruption')
    intent=data.prepare(auth('B'),Query(dataset_id='R',statistic='count',field='age'),key='after-crash')
    assert core.release(intent,auth('B')).artifact is None
    with pytest.raises(BoundaryError):HCPG(data,DisclosureLedger(ledger.path,expected_id=ledger.ledger_id),public_counts=public)
