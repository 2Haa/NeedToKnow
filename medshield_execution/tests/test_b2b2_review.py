import json,sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest
from medshield3.authorization.review import Binding,Reviewer,ReviewError,ReviewStore

KEY=b'k'*32
@pytest.fixture
def setup(tmp_path):
    clock=[100.0];store=ReviewStore(tmp_path/'review.sqlite',KEY,clock=lambda:clock[0])
    binding=Binding(tenant_id='hospital',principal_id='alice',task_id='t1',template='research_stats',purpose='research',plan_digest='a'*64,evidence_digest='b'*64,policy_version='B2A-1',revocation_version=1,expires_at=200)
    reviewer=Reviewer('hospital','bob',('research_stats',),('research',),True)
    return store,binding,reviewer,clock

def create(store,b):return store.create(b,pdp_decision='REVIEW',review_reason='EXTRA_INDEPENDENT_APPROVAL')

def test_independent_review_rechecks_pdp_and_single_consumption(setup):
    s,b,r,_=setup;rid=create(s,b);assert s.get(rid)['state']=='PENDING_REVIEW'
    assert s.decide(rid,r,approve=True)=='APPROVED'
    with pytest.raises(ReviewError,match='PDP_NOT_ALLOWED'):s.consume(rid,b,pdp_recheck=lambda _: 'DENY')
    assert s.get(rid)['state']=='APPROVED'
    assert s.consume(rid,b,pdp_recheck=lambda _: 'ALLOW') is None
    assert s.get(rid)['state']=='CONSUMED'
    with pytest.raises(ReviewError):s.consume(rid,b,pdp_recheck=lambda _: 'ALLOW')

@pytest.mark.parametrize('decision,reason',[('DENY','EXTRA_INDEPENDENT_APPROVAL'),('ALLOW','EXTRA_INDEPENDENT_APPROVAL'),('REVIEW','HCPG_DENY'),('REVIEW','MISSING_EVIDENCE')])
def test_only_explicit_reviewable_pdp_conditions(setup,decision,reason):
    s,b,_,_=setup
    with pytest.raises(ReviewError):s.create(b,pdp_decision=decision,review_reason=reason)

@pytest.mark.parametrize('reviewer',[Reviewer('hospital','alice',('research_stats',),('research',),True),Reviewer('other','bob',('research_stats',),('research',),True),Reviewer('hospital','bob',('other',),('research',),True),Reviewer('hospital','bob',('research_stats',),('other',),True),Reviewer('hospital','bob',('research_stats',),('research',),False)])
def test_review_identity_and_scope_restrictions(setup,reviewer):
    s,b,_,_=setup;rid=create(s,b)
    with pytest.raises(ReviewError,match='REVIEWER_DENIED'):s.decide(rid,reviewer,approve=True)
    assert s.get(rid)['state']=='PENDING_REVIEW'

def test_rejected_review_cannot_be_reapproved(setup):
    s,b,r,_=setup;rid=create(s,b);assert s.decide(rid,r,approve=False)=='REJECTED'
    with pytest.raises(ReviewError):s.decide(rid,r,approve=True)

def test_expiration_and_cancel(setup):
    s,b,r,clock=setup;rid=create(s,b);s.cancel(rid,b);assert s.get(rid)['state']=='CANCELLED'
    rid=create(s,b);clock[0]=201;assert s.get(rid)['state']=='EXPIRED'
    with pytest.raises(ReviewError):s.decide(rid,r,approve=True)

def test_changed_task_evidence_or_version_cannot_reuse_approval(setup):
    s,b,r,_=setup;rid=create(s,b);s.decide(rid,r,approve=True)
    for change in ({'task_id':'t2'},{'plan_digest':'c'*64},{'evidence_digest':'d'*64},{'revocation_version':2},{'principal_id':'other'}):
        with pytest.raises(ReviewError):s.consume(rid,b.model_copy(update=change),pdp_recheck=lambda _: 'ALLOW')

def test_state_persists_and_tampering_fails_closed(setup):
    s,b,r,_=setup;rid=create(s,b);s.decide(rid,r,approve=True)
    again=ReviewStore(s.path,KEY,clock=lambda:100);assert again.get(rid)['state']=='APPROVED'
    with sqlite3.connect(s.path) as db:
        body=db.execute('SELECT body FROM reviews WHERE id=?',(rid,)).fetchone()[0]
        doc=json.loads(body);doc['state']='CONSUMED';db.execute('UPDATE reviews SET body=? WHERE id=?',(json.dumps(doc),rid))
    with pytest.raises(ReviewError,match='REVIEW_UNAVAILABLE'):again.get(rid)

def test_concurrent_review_has_one_winner(setup):
    s,b,r,_=setup;rid=create(s,b)
    def attempt(_):
        try:return s.decide(rid,r,approve=True)
        except ReviewError:return 'DENIED'
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,range(2)))
    assert sorted(results)==['APPROVED','DENIED']

def test_changed_secret_cannot_validate_old_record(setup):
    s,b,r,_=setup;rid=create(s,b)
    with pytest.raises(ReviewError):ReviewStore(s.path,b'z'*32,clock=lambda:100).get(rid)


def test_existing_review_store_mode_does_not_create_missing_file(tmp_path):
    from medshield3.authorization.review import ReviewStore,ReviewError
    path=tmp_path/'missing.sqlite'
    with pytest.raises(ReviewError,match='REVIEW_STORE_MISSING'):
        ReviewStore(path,b'x'*32,require_existing=True)
    assert not path.exists()
