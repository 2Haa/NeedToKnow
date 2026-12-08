import pytest
from orchestration.classification_policy import ClassificationPolicy

def test_zero_threshold_is_not_deployable():
 with pytest.raises(ValueError):ClassificationPolicy('v1','a'*64,0)
def test_ambiguous_result_routes_to_human_without_release():
 p=ClassificationPolicy('v1','a'*64,.30348186793592313)
 r=p.classify([0,0,0,0,0],model_id='v1',weights_sha256='a'*64)
 assert r['service_category']=='human_review' and not r['external_release_authorized']
def test_model_pin_and_bad_numbers_fail_closed():
 p=ClassificationPolicy('v1','a'*64,.30348186793592313)
 with pytest.raises(ValueError):p.classify([1,0,0,0,0],model_id='v2',weights_sha256='a'*64)
 with pytest.raises(ValueError):p.classify([float('nan')]*5,model_id='v1',weights_sha256='a'*64)
def test_confident_category_still_does_not_authorize_sharing():
 p=ClassificationPolicy('v1','a'*64,.30348186793592313)
 r=p.classify([5,0,0,0,0],model_id='v1',weights_sha256='a'*64)
 assert r['service_category']=='appointment' and r['external_release_authorized'] is False
