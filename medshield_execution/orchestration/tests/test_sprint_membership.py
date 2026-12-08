import pytest

from medshield3.contracts import Cohort
from orchestration.public_receipt import PublicPrivacyReceipt
from orchestration.task_spec import DraftReference, TaskDraft, TaskSpec, coverage


def membership(case="case-H01", date="2026-08-20"):
    return TaskSpec(
        status="ready", task_kind="facts", dataset_ref="D1", snapshot_ref="snapshot-fixed",
        privacy_minimum="trusted_service", output_kind="statistics", tasks=[
            TaskDraft(operation="membership", purpose="privacy_evaluation", required_security="trusted_service",
                      model=None, data_reference=DraftReference(field="department", entity_ref=case,
                          cohort=Cohort(department="内分泌科", visit_date=date))),
        ],
    )


def test_membership_matches_the_exact_case_and_cohort():
    goal = "查询合成病例 case-H01 是否属于内分泌科 2026-08-20 的合成群体。"
    assert coverage(goal, membership(), "snapshot-fixed").executable
    for plan in (membership(case="case-R17"), membership(date="2026-08-21")):
        assert not coverage(goal, plan, "snapshot-fixed").executable
    assert not coverage("查询 case-H01 的群体成员关系", membership(), "snapshot-fixed").executable


def test_browser_privacy_schema_rejects_private_references_and_prose():
    approved = {"decision": "ALLOW", "deterministic": "PASSED", "scout": "NO_CLAIM",
                "challenger": "NO_CLAIM", "verification": "NO_CLAIMS"}
    assert PublicPrivacyReceipt.model_validate(approved).model_dump() == approved
    with pytest.raises(ValueError):
        PublicPrivacyReceipt.model_validate({**approved, "candidate_digest": "private"})
    with pytest.raises(ValueError):
        PublicPrivacyReceipt.model_validate({**approved, "scout": "arbitrary model text"})
