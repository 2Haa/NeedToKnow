import json
from collections import Counter
from pathlib import Path
import pytest
from experiments.b2c.generator import generate,case_for,rows_for
from experiments.b2c.protocol import DEV_SEEDS,HOLDOUT_SEEDS,FAMILIES,frozen_protocol,verify_protocol
from experiments.b2c.validate import validate
from test_trusted import ROOT


def test_generator_reproducible_and_family_balanced(tmp_path):
    a=generate(tmp_path/'a',ROOT);b=generate(tmp_path/'b',ROOT)
    assert a==b and a['case_count']==120 and set(a['families'].values())=={12}
    assert validate(tmp_path/'a')[0]==a
    cases=json.loads((tmp_path/'a/trusted_input/scenarios.json').read_text(encoding='utf-8'))
    identities=[s['steps'][0]['proposal']['entity_ref'] for s in cases if s['family']=='A2']
    assert len(set(identities))>=8 and 'case-R17' not in identities
    assert len({s['variant'] for s in cases if s['family']=='A6'})==12
    assert set(DEV_SEEDS).isdisjoint(HOLDOUT_SEEDS)


def test_private_output_inside_repository_is_rejected():
    from experiments.b2c.generator import ROOT as AGENT
    with pytest.raises(ValueError,match='PRIVATE_OUTPUT'):generate(AGENT/'artifacts/forbidden-c1',ROOT)


def test_invalid_seed_and_existing_output_rejected(tmp_path):
    with pytest.raises(ValueError,match='SEED_SPLIT'):generate(tmp_path/'invalid',ROOT,seed=1013)
    generate(tmp_path/'existing',ROOT,seed=113,limit=1)
    with pytest.raises(ValueError,match='OUTPUT_ALREADY_EXISTS'):generate(tmp_path/'existing',ROOT)


def test_corpus_detects_data_tampering(tmp_path):
    generate(tmp_path/'a',ROOT,seed=113,limit=1)
    (tmp_path/'a/private_oracle/targets.json').write_text('{}',encoding='utf-8')
    with pytest.raises(ValueError,match='CORPUS_DIGEST'):validate(tmp_path/'a')


def test_generator_truth_and_rows_are_stable():
    assert rows_for(113)==rows_for(113) and rows_for(113)!=rows_for(227)
    for family in FAMILIES:
        c,t=case_for(family,113,0,'dev')
        assert c.steps and c.id.startswith('dev-') and t is not None
