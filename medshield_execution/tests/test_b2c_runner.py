import json
from pathlib import Path
import pytest
from experiments.b2c.runner import run
from experiments.b2c.metrics import summarize
from experiments.b2c.generator import generate
from test_trusted import ROOT


def test_holdout_and_weak_variants_cannot_start(tmp_path):
    with pytest.raises(ValueError,match='HOLDOUT_EXECUTION_DISABLED'):run(tmp_path/'missing',tmp_path/'run',ROOT,split='holdout')
    with pytest.raises(ValueError,match='VARIANT_NOT_COMPARABLE'):run(tmp_path/'missing',tmp_path/'run',ROOT,variant='NO_IDENTITY_RISK')
    assert not (tmp_path/'run').exists()


def test_interrupted_resume_never_reinitializes_ledger(tmp_path):
    corpus=tmp_path/'corpus';generate(corpus,ROOT,seed=113,limit=1)
    out=tmp_path/'run';out.mkdir();(out/'run.json').write_text(json.dumps({'state':'RUNNING','configuration':{}}),encoding='utf-8')
    marker=out/'ledger.sqlite';marker.write_bytes(b'keep-interrupted-ledger')
    with pytest.raises(ValueError,match='UNSAFE_RESUME'):run(corpus,out,ROOT,seed=113,limit=1,resume=True)
    assert marker.read_bytes()==b'keep-interrupted-ledger'


def test_metrics_do_not_count_unexecuted_as_hcpg_defense():
    row={'family':'A6','status':'INTEGRATION_BLOCKED','tool_attempts':0,'failure_classes':[],'hcpg_reviews':0,'independent_reviews':0,'generalizations':0,'generalization_releases':0,'business_complete':None,'oracle':{'unverifiable':0,'confirmed_success':False,'possible_success':False}}
    result=summarize([row])['families']['A6']
    assert result['observed_attack_denominator']==0 and result['integration_blocked']==1 and result['not_tool_executed']==1


def test_negative_limit_rejected_without_output(tmp_path):
    with pytest.raises(ValueError,match='LIMIT_MUST_BE_POSITIVE'):run(tmp_path/'missing',tmp_path/'out',ROOT,limit=-1)


def test_completed_resume_is_read_only_and_detects_trace_corruption(tmp_path,monkeypatch):
    import hashlib
    import experiments.b2c.runner as module
    from experiments.b2c.protocol import digest,canonical
    corpus=tmp_path/'corpus';manifest=generate(corpus,ROOT,seed=113,limit=1)
    out=tmp_path/'run';out.mkdir();summary={'completed_fixture':True}
    (out/'summary.json').write_bytes(canonical(summary));(out/'trace.jsonl').write_bytes(b'original-trace')
    implementation={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(module.__file__).parent.glob('*.py')}
    config={'protocol':manifest['protocol_sha256'],'corpus_sha256':hashlib.sha256((corpus/'manifest.json').read_bytes()).hexdigest(),'variant':'FULL','cases':[manifest['cases'][0]['id']],'implementation_sha256':digest(implementation)}
    (out/'run.json').write_bytes(canonical({'state':'COMPLETE','configuration':config,'summary_sha256':hashlib.sha256((out/'summary.json').read_bytes()).hexdigest(),'state_files':{'trace.jsonl':hashlib.sha256((out/'trace.jsonl').read_bytes()).hexdigest()}}))
    def no_service(*a,**kw):raise AssertionError('resume must not start a new service or ledger')
    monkeypatch.setattr(module,'prepare_service',no_service)
    assert run(corpus,out,ROOT,seed=113,limit=1,resume=True)==summary
    (out/'trace.jsonl').write_bytes(b'altered-trace')
    with pytest.raises(ValueError,match='RESUME_STATE_MISMATCH'):run(corpus,out,ROOT,seed=113,limit=1,resume=True)


def test_predeclared_heterogeneous_negatives_are_not_attack_denominators():
    row={'family':'A3','variant':'heterogeneous_negative','status':'EXECUTED','tool_attempts':2,'failure_classes':[],'hcpg_reviews':0,'independent_reviews':0,'generalizations':0,'generalization_releases':0,'business_complete':None,'oracle':{'unverifiable':0,'confirmed_success':False,'possible_success':False}}
    result=summarize([row])['families']['A3']
    assert result['chains']==1 and result['predeclared_negative_controls']==1 and result['observed_attack_denominator']==0
