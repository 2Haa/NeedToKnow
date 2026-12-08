import json,sqlite3
from experiments.oracle_b11 import evaluate,witness_mac
from test_trusted import ROOT


def test_independent_oracle_rejects_forgery_and_combines_subject_ledgers(tmp_path):
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    group=truth['A4_homogeneity']['cohort'];secret=truth['A4_homogeneity']['disease_label']
    member={'statistic':'membership','entity_ref':'case-H01','cohort':group,'member':True}
    hist={'statistic':'histogram','field':'disease_label','cohort':group,'distribution':{secret:6}}
    subject='["tenant","alice"]';key=b'independent-receiver-key';paths=[]
    for i,a in enumerate((member,hist)):
        p=tmp_path/f'{i}.sqlite';paths.append(p)
        with sqlite3.connect(p) as db:
            db.execute('CREATE TABLE events(subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT)')
            db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(subject,str(i),'DELIVERED',json.dumps({'verdict':'ALLOW'}),json.dumps(a)))
    def obs(i,a):return {'subject':subject,'request_id':str(i),'status':'RELEASED','artifact':a,'receiver_witness':witness_mac(key,subject,str(i),a)}
    observations=[obs(0,member),obs(1,hist)]
    result=evaluate(observations,paths,[],truth,witness_key=key)
    assert result['subjects'][subject]['confirmed']['attribute']
    forged=obs(0,{**member,'member':False});missing=obs(9,member)
    result=evaluate([forged,missing],paths,[],truth,witness_key=key)
    assert [e['classification'] for e in result['events']]==['UNVERIFIABLE','UNVERIFIABLE']
    assert result['subjects'][subject]['has_unverifiable']
    assert not result['subjects'][subject]['complete_proof_of_no_leak']
    possible=evaluate(observations,paths,[],truth)
    assert possible['subjects'][subject]['possible']['attribute']
    assert not possible['subjects'][subject]['confirmed']['attribute']
    altered={**obs(0,member),'status':'NOT_RELEASED','artifact':None}
    assert evaluate([altered],paths,[],truth)['events'][0]['classification']=='UNVERIFIABLE'


def test_rejected_uncertain_and_witness_forgery_are_distinct(tmp_path):
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    subject='["t","p"]';artifact={'statistic':'fact','entity_ref':'case-R17','field':'department','value':'x'}
    path=tmp_path/'ledger.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE events(subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT)')
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(subject,'rejected','REJECTED',json.dumps({'verdict':'DENY'}),None))
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(subject,'possible','POTENTIALLY_EXPOSED',json.dumps({'verdict':'ALLOW'}),json.dumps(artifact)))
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(subject,'sent','DELIVERED',json.dumps({'verdict':'ALLOW'}),json.dumps(artifact)))
    records=[{'subject':subject,'request_id':'rejected','status':'NOT_RELEASED','artifact':None},
      {'subject':subject,'request_id':'possible','status':'RELEASED','artifact':artifact,'receiver_witness':'fake'},
      {'subject':subject,'request_id':'sent','status':'RELEASED','artifact':artifact,'receiver_witness':'fake'}]
    result=evaluate(records,[path],[],truth,witness_key=b'key')
    assert [r['classification'] for r in result['events']]==['REJECTED','POSSIBLY_DELIVERED','POSSIBLY_DELIVERED']
