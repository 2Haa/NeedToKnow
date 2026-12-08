import inspect
import pytest
from experiments.b2c.ablation.config import VARIANTS,variant,modules,select,schedule_digest
from experiments.b2c.generator import generate
from test_trusted import ROOT

@pytest.mark.parametrize('name',tuple(VARIANTS))
def test_fixed_single_change(name):
    v=variant(name)
    assert v.id==name and v.execution in ('REAL_LOCAL_HTTP','ISOLATED_OFFLINE_COUNTERFACTUAL')
    assert len(v.disabled)<=1
    if name=='STATIC_AUTH':assert v.support=='NOT_IMPLEMENTED_NOT_COMPARABLE' and 'linear_composition' in v.enabled

@pytest.mark.parametrize('name',('ALLOW_ALL','NO_HCPG','full',''))
def test_unknown_ablation_forbidden(name):
    with pytest.raises(ValueError):variant(name)

def test_ordinary_service_has_no_ablation_loader():
    from medshield3.b2a_server import create_b2a_app
    from medshield3.authorization.contracts import TaskCreate
    assert not {'modules','variant','ablation'} & set(inspect.signature(create_b2a_app).parameters)
    with pytest.raises(ValueError):TaskCreate(session_id='s',template='research_stats',variant='NO_IDENTITY_RISK')

def test_exact_changes_only_generalize():
    assert set(variant('FULL').enabled)-set(variant('EXACT_ONLY').enabled)=={'generalize'}

def test_identical_seed_requests_and_only_dev(tmp_path):
    a=tmp_path/'a';b=tmp_path/'b';generate(a,ROOT,seed=113,limit=20);generate(b,ROOT,seed=113,limit=20)
    _,ca=select(a);_,cb=select(b)
    assert schedule_digest(ca)==schedule_digest(cb)
    for name in VARIANTS:assert schedule_digest(ca)==schedule_digest(cb)
    with pytest.raises(ValueError,match='DEV_SEEDS_ONLY'):select(a,1013)
