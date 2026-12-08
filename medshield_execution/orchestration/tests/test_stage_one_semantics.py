import pytest
from medshield3.contracts import Cohort
from orchestration.task_spec import TaskSpec, TaskDraft, DraftReference, coverage
from orchestration.planner import make_plan

def spec():
    task=TaskDraft(operation="count",model=None,
        purpose="research",required_security="trusted_service",
        data_reference=DraftReference(field="age",cohort=Cohort()))
    return TaskSpec(status="ready",task_kind="statistics",dataset_ref="D1",snapshot_ref="snapshot-1",tasks=[task],
        privacy_minimum="trusted_service",output_kind="statistics")

@pytest.mark.parametrize("n",[599,598])
def test_quantity_not_silently_removed(n):
    goal=f"统计600人中的{n}人的人数"
    assert not coverage(goal,spec(),"snapshot-1").executable
    assert make_plan(goal,snapshot="snapshot-1",expected_digest="0"*64)["status"]=="CLARIFY"

@pytest.mark.parametrize("goal",["不包括某位患者的平均年龄","两个群体交集人数","每个月平均年龄趋势"])
def test_unsupported_semantics(goal):
    assert not coverage(goal,spec(),"snapshot-1").executable

def test_multi_metric():
    p=spec()
    assert not coverage("统计人数和平均年龄",p,"snapshot-1").executable
    p=p.model_copy(update={"tasks":p.tasks+[p.tasks[0].model_copy(update={"operation":"mean"})]})
    assert coverage("统计人数和平均年龄",p,"snapshot-1").executable

def test_comparison():
    p=spec()
    assert not coverage("对比心内科和内分泌科人数",p,"snapshot-1").executable
    p=p.model_copy(update={"tasks":[p.tasks[0].model_copy(update={"data_reference":
        p.tasks[0].data_reference.model_copy(update={"cohort":Cohort(department=d)})})
        for d in ("心内科","内分泌科")]})
    assert coverage("对比心内科和内分泌科人数",p,"snapshot-1").executable

def test_minimum_and_snapshot():
    assert not coverage("2PC 统计人数",spec(),"snapshot-1").executable
    assert not coverage("统计人数",spec(),"other-snapshot").executable

def test_identity_not_in_schema():
    with pytest.raises(ValueError):TaskSpec.model_validate({**spec().model_dump(),"principal":"admin"})

@pytest.mark.parametrize('goal',['统计肿瘤科人数','统计年龄大于60岁人数','统计2026年8月人数','统计 D0 人数','不要统计心内科人数','统计心内科并集人数'])
def test_unrepresented_filters_cannot_turn_into_all(goal):
    assert not coverage(goal,spec(),'snapshot-1').executable
