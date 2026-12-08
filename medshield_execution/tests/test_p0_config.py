"""Configuration-only tests; REAL_LOCAL_HTTP has a separate subprocess harness."""
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from medshield3.p0_config import P0Config,P0Deployment


def test_missing_pinned_configuration_is_fatal(tmp_path):
    with pytest.raises(OSError):P0Deployment(tmp_path/'missing','0'*64,tmp_path)


@pytest.mark.parametrize('value',({}, {'version':'P0_HTTP_DEPLOYMENT_v1','enabled':False}, {'p0_enabled':True}))
def test_incomplete_or_disabled_configuration_cannot_enable_p0(value):
    with pytest.raises(ValidationError):P0Config.model_validate_json(json.dumps(value))


def test_lock_covers_exact_frozen_python_sources():
    root=Path(__file__).resolve().parents[1]
    lock=json.loads((root/'verification/P0_CORE_LOCK.json').read_bytes())
    assert lock['commit']=='30c39440976c822a9051414adccd774adb3a90bc'
    assert {'hcpg/algebra.py','hcpg/evidence.py','hcpg/service.py','hcpg/public_counts.py','hcpg/public_count_continuity.py'}<=lock['files'].keys()


def test_legacy_formal_ablation_stays_frozen_and_smoke_requires_pins(monkeypatch):
    from experiments.b2c.ablation import evaluator
    with pytest.raises(ValueError,match='PROTECTED_IMPLEMENTATION_CHANGED'):evaluator.check_protected_sources(False)
    assert evaluator.check_protected_sources(True)['type']=='LEGACY_SMOKE_ONLY_PINNED_INITIALIZATION_MIGRATION'
    monkeypatch.setattr(evaluator,'git',lambda *a,**k:'medshield3/authorization/policy.py')
    with pytest.raises(ValueError,match='PROTECTED_IMPLEMENTATION_CHANGED'):evaluator.check_protected_sources(True)
