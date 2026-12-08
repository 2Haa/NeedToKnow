import json
import multiprocessing
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import pytest
from hcpg import *
from hcpg.trusted import BoundaryError
from conftest import ROOT


def test_restart_and_channels(data,auth,tmp_path):
    db=tmp_path/'persist.sqlite'
    g=HCPG(data,DisclosureLedger(db));i=data.prepare(auth,Query(dataset_id='D0',field='age'),key='first',channel='chat')
    assert g.release(i,auth).artifact
    g=HCPG(TrustedData(ROOT/'fixtures'),DisclosureLedger(db))
    i=g.data.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'}),session='other',channel='export')
    assert g.release(i,auth).decision.verdict==Verdict.DENY


def worker(db, barrier, out, excluded):
    data=TrustedData(ROOT/'fixtures');auth=AuthContext(tenant_id='t',principal_id='same')
    g=HCPG(data,DisclosureLedger(db));q=Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'} if excluded else {})
    intent=data.prepare(auth,q);barrier.wait(timeout=15)
    out.put(g.release(intent,auth).decision.verdict.value)


def test_concurrent_processes(tmp_path):
    ctx=multiprocessing.get_context('spawn');b=ctx.Barrier(2);out=ctx.Queue();db=str(tmp_path/'process.sqlite')
    processes=[ctx.Process(target=worker,args=(db,b,out,x)) for x in (False,True)]
    for p in processes:p.start()
    for p in processes:p.join(timeout=30);assert p.exitcode==0
    assert sorted([out.get(timeout=5),out.get(timeout=5)])==['ALLOW','DENY']


def test_concurrent_idempotency(guard,data,auth):
    intent=data.prepare(auth,Query(dataset_id='D1'),key='same')
    with ThreadPoolExecutor(8) as pool: replies=list(pool.map(lambda _:guard.release(intent,auth),range(8)))
    assert all(r.artifact==replies[0].artifact for r in replies)
    with guard.ledger.tx() as db: assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==1
    changed=data.prepare(auth,Query(dataset_id='D1',cohort={'tags':'ABC'}),key='same')
    assert guard.release(changed,auth).decision.reason_codes==('IDEMPOTENCY_CONFLICT',)


def test_reservations_count_and_safe_cancel(guard,data,auth):
    first=data.prepare(auth,Query(dataset_id='D0',field='age'),key='1')
    reserved=guard.evaluate(first,auth);assert reserved.verdict==Verdict.ALLOW
    second=data.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'}),key='2')
    assert guard.evaluate(second,auth).verdict==Verdict.DENY
    assert guard.cancel(reserved.reservation_id,auth)
    assert guard.release(first,auth).artifact is None
    # Previously denied idempotency keys remain denied; new key can be evaluated.
    second=data.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'}),key='3')
    assert guard.release(second,auth).artifact


def test_exposure_before_callback_failure_retry_partial(guard,data,auth):
    intent=data.prepare(auth,Query(dataset_id='D0',field='age'),key='failure')
    seen=[]
    def partially_send(raw):
        with guard.ledger.tx() as db:
            row=db.execute('SELECT state FROM events WHERE idem=?',('failure',)).fetchone()
            assert row['state']=='POTENTIALLY_EXPOSED'
        seen.append(raw[:20]);raise RuntimeError('SECRET_TRANSPORT_DETAILS')
    reply=guard.release(intent,auth,send=partially_send)
    assert reply.artifact is None and seen and reply.decision.reason_codes==('DELIVERY_UNCERTAIN',)
    assert 'SECRET_TRANSPORT_DETAILS' not in reply.model_dump_json()
    assert not guard.cancel(guard.evaluate(intent,auth).reservation_id,auth)
    other=data.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'}))
    assert guard.release(other,auth).artifact is None
    assert guard.release(intent,auth).artifact['value']=='1192'


def test_denied_no_private_value_or_evidence(guard,data,auth):
    guard.release(data.prepare(auth,Query(dataset_id='D0',field='age')),auth)
    reply=guard.release(data.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'})),auth)
    public=reply.model_dump_json()
    assert all(x not in public for x in ('1078','114','d0-p','target','coefficients','members'))
    with guard.ledger.tx() as db:
        row=db.execute("SELECT record,artifact FROM events WHERE state='REJECTED'").fetchone()
        assert row['record'] is None and row['artifact'] is None


def test_snapshot_change_review_no_false_combination(data,auth,tmp_path):
    g=HCPG(data,DisclosureLedger(tmp_path/'snapshot.sqlite'))
    assert g.release(data.prepare(auth,Query(dataset_id='D0',field='age')),auth).artifact
    # A second trusted snapshot on the SAME dataset, no alignment assumption.
    other=TrustedData(ROOT/'fixtures');other.snapshots['D0']='different-trusted-snapshot'
    g2=HCPG(other,DisclosureLedger(tmp_path/'snapshot.sqlite'))
    r=g2.release(other.prepare(auth,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'})),auth)
    assert r.decision.verdict==Verdict.REVIEW and r.decision.reason_codes==('SNAPSHOT_MISMATCH',)
    fresh=AuthContext(tenant_id='test',principal_id='fresh')
    assert g2.release(other.prepare(fresh,Query(dataset_id='D0',field='age')),fresh).artifact


def test_subject_isolation_and_forged_intents(guard,data,auth):
    intent=data.prepare(auth,Query(dataset_id='D0',field='age'))
    assert guard.release(intent,auth).artifact
    other=auth.model_copy(update={'principal_id':'different'})
    assert guard.release(intent,other).artifact is None
    assert guard.release(data.prepare(other,Query(dataset_id='D0',field='age',cohort={'exclude_protected':'true'})),other).artifact
    for update in ({'requester':'model-user'},{'source':'model-claimed-trusted'},{'output_fields':('age',)}, {'candidate_result_ref':'fake'}):
        assert guard.release(intent.model_copy(update=update),auth).artifact is None


def test_storage_fail_closed_and_no_policy_downgrade(guard,data,auth,monkeypatch):
    with pytest.raises(BoundaryError,match='POLICY_LEDGER_MISMATCH'):
        HCPG(data,guard.ledger,mode='BL0')
    @contextmanager
    def unavailable(): raise sqlite3.OperationalError('PRIVATE_DATABASE_PATH');yield
    monkeypatch.setattr(guard.ledger,'tx',unavailable)
    reply=guard.release(data.prepare(auth,Query(dataset_id='D1')),auth)
    assert reply.artifact is None and reply.decision.verdict==Verdict.REVIEW
    assert 'PRIVATE_DATABASE_PATH' not in reply.model_dump_json()
