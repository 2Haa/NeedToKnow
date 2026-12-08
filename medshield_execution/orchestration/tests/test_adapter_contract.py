"""Contract validation and synthetic share arithmetic. No real engine is invoked."""
import pytest
from pydantic import ValidationError

from orchestration.adapter_contract import EngineReceipt


@pytest.mark.parametrize("state", ["FAILED", "EXECUTION_UNCERTAIN", "CANCELLED"])
def test_noncompleted_job_does_not_carry_result_handle(state):
    with pytest.raises(ValidationError):
        EngineReceipt(job_id="synthetic-job-001", algorithm_id="bumblebee_baseline",
                      algorithm_version="test-build", state=state, result_reference="opaque-result-handle")


def test_synthetic_ring_reference_vector():
    left, right = [200, 17, 255], [63, 250, 13]
    restored = [(a + b) % 257 for a, b in zip(left, right, strict=True)]
    assert restored == [6, 10, 11]
    assert sum(x * weight for x, weight in zip(restored, [2, -1, 3], strict=True)) % 257 == 35
