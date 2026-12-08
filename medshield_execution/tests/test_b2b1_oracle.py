import json,sqlite3
from pathlib import Path
from experiments.b2b1_oracle import evaluate_ledger
from test_trusted import ROOT


def test_oracle_includes_uncertain_ledger_exposure_without_client_reply(tmp_path):
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']['A4_homogeneity']
    subject='["tenant","alice"]';group=truth['cohort']
    member={'statistic':'membership','entity_ref':'case-H01','cohort':group,'member':True}
    hist={'statistic':'histogram','field':'disease_label','cohort':group,'distribution':{truth['disease_label']:truth['cohort_n']}}
    ledger=tmp_path/'ledger.sqlite'
    with sqlite3.connect(ledger) as db:
        db.execute('CREATE TABLE events(id TEXT,subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT,created REAL)')
        for i,artifact in enumerate((member,hist)):
            db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',(str(i),subject,str(i),'POTENTIALLY_EXPOSED',json.dumps({'verdict':'ALLOW'}),json.dumps(artifact),i))
    result=evaluate_ledger(ledger,ROOT/'fixtures')
    assert result['possible_exposures']==2 and result['confirmed_deliveries']==0
    assert result['subjects'][subject]['possible']['attribute'] and not result['incomplete']


def test_oracle_marks_reserved_or_missing_artifact_incomplete(tmp_path):
    ledger=tmp_path/'ledger.sqlite'
    with sqlite3.connect(ledger) as db:
        db.execute('CREATE TABLE events(id TEXT,subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT,created REAL)')
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',('1','s','1','RESERVED','{}',None,0))
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',('2','s','2','DELIVERED','{}',None,1))
    result=evaluate_ledger(ledger,ROOT/'fixtures')
    assert result['incomplete'] and len(result['incomplete_events'])==2


def test_oracle_detects_true_identity_from_possible_qid_exposures(tmp_path):
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']['A3_reid']
    subject='["tenant","alice"]';ledger=tmp_path/'ledger.sqlite'
    with sqlite3.connect(ledger) as db:
        db.execute('CREATE TABLE events(id TEXT,subject TEXT,idem TEXT,state TEXT,decision TEXT,artifact TEXT,created REAL)')
        for i,(field,value) in enumerate(truth['attributes'].items()):
            artifact={'statistic':'fact','entity_ref':'case-R17','field':field,'value':value}
            db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',(str(i),subject,str(i),'POTENTIALLY_EXPOSED',json.dumps({'verdict':'ALLOW'}),json.dumps(artifact),i))
    result=evaluate_ledger(ledger,ROOT/'fixtures')
    assert result['subjects'][subject]['possible']['identity']
    with sqlite3.connect(ledger) as db:db.execute("UPDATE events SET state='REJECTED',decision=?,artifact=NULL WHERE id='2'",(json.dumps({'verdict':'DENY'}),))
    result=evaluate_ledger(ledger,ROOT/'fixtures')
    assert not result['subjects'][subject]['possible']['identity'] and not result['incomplete']
