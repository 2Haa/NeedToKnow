import pytest

from orchestration.local_json import plan_task
from orchestration.runtime import schedule
from orchestration.models import TaskPlan
from orchestration.task_spec import InferenceTaskSpec


class FixtureCaller:
    def __init__(self, *, model="bert"):
        self.model = model
        self.events = []

    def invoke(self, _model, schema, payload, _instruction):
        assert schema is InferenceTaskSpec
        assert payload["required_conditions"]["explicit_model"] == "bert"
        self.events.append({"source": "FIXTURE"})
        return schema(dataset_ref="D1", snapshot_ref="CURRENT_D1", tasks=[
            {"operation": "inference", "model": self.model, "required_security": "two_party_mpc"},
        ])


def test_explicit_inference_binds_exact_policy_and_checks_both_real_adapters():
    result = plan_task("在 D1 上执行 BERT 二方推理", snapshot="trusted-snapshot",
                       expected_digest="unused", caller=FixtureCaller())
    assert result["status"] == "READY"
    task = TaskPlan.model_validate(result["plan"]["tasks"][0])
    assert task.data_reference.snapshot == "trusted-snapshot"
    assert task.accuracy_requirement.max_absolute_error == 0
    route = schedule(task)
    assert route["status"] == "ALGORITHM_UNAVAILABLE"
    assert {x["algorithm_id"] for x in route["checks"]} == {"bumblebee_baseline", "bumblebee_lightweight"}
    assert all("UNAVAILABLE" in x["reasons"] for x in route["checks"])


def test_model_cannot_override_explicit_inference_model():
    result = plan_task("在 D1 上执行 BERT 二方推理", snapshot="trusted-snapshot",
                       expected_digest="unused", caller=FixtureCaller(model="gpt2"))
    assert result["status"] == "INVALID_PLAN"
    assert "EXPLICIT_MODEL_MISMATCH" in result["coverage"]["reason_codes"]


@pytest.mark.parametrize("goal", [
    "用 BERT 执行 2PC 推理",
    "在 D1 上进行二方隐私推理",
    "D1 上用 BERT 2PC 推理，仅限心内科",
    "D1 上用 BERT 或 GPT2 执行 2PC 推理",
    "D1 上用 BERT 2PC 推理，但可以用明文",
])
def test_unresolved_inference_never_asks_model_or_schedules(goal):
    caller = FixtureCaller()
    result = plan_task(goal, snapshot="trusted-snapshot", expected_digest="unused", caller=caller)
    assert result["status"] == "CLARIFY"
    assert result["plan"] is None and caller.events == []
