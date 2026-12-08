import pytest
from orchestration.classification_policy import EligibilityClassificationPolicy
from orchestration.public_workload import PublicWorkload

def policy():return EligibilityClassificationPolicy('candidate-v3','a'*64,.25,.5)
def run(values):return policy().classify(values,model_id='candidate-v3',weights_sha256='a'*64)

def test_confident_category_does_not_override_rejection():
    r=run([10,0,0,0,0,.6]);assert r['service_category']=='human_review' and not r['external_release_authorized']
    assert run([10,0,0,0,0,.4])['service_category']=='appointment'

def test_boundary_is_conservative():
    assert run([10,0,0,0,0,.5])['service_category']=='human_review'
    assert run([0,0,0,0,0,0])['service_category']=='human_review'

@pytest.mark.parametrize('values',[[1,2,3,4,5],[1,2,3,4,5,float('nan')]])
def test_aux_output_missing_or_nonfinite_rejected(values):
    with pytest.raises(ValueError):run(values)

def test_wrong_model_rejected():
    with pytest.raises(ValueError):policy().classify([1]*6,model_id='old-model',weights_sha256='a'*64)

def test_short_shape_requires_explicit_public_declaration():
    with pytest.raises(PermissionError):PublicWorkload('model',16)
    assert PublicWorkload('model').shape==32

def test_shape_is_bound_and_overlong_input_never_truncated():
    short=PublicWorkload('model',16,True);long=PublicWorkload('model',32)
    assert short.digest()!=long.digest()
    with pytest.raises(ValueError):short.validate_tokens([1]*17)
    assert len(long.validate_tokens([1]*17))==32

def test_invalid_token_does_not_change_route():
    with pytest.raises(ValueError):PublicWorkload('model',16,True).validate_tokens([True])
