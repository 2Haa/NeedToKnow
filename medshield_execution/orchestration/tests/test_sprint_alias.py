from orchestration import scoped_alias
from orchestration.runtime import Profile


def profile():
    return Profile(version="MEDSHIELD_ORCHESTRATION_V2", synthetic_only=True,
                   snapshot="trusted-snapshot", model_digest="a" * 64,
                   case_aliases={"随访样本甲": "case-R17", "随访样本乙": "case-H01"})


def never_plan(*_args, **_kwargs):
    raise AssertionError("unverified alias cannot reach task planning")


def test_multiple_catalog_aliases_clarify_without_planning():
    result = scoped_alias.plan_with_alias("查询随访样本甲或随访样本乙的科室", profile(),
                                         privacy_required=False, planner=never_plan)
    assert result["status"] == "CLARIFY"
    assert result["coverage"]["reason_codes"] == ["ALIAS_AMBIGUOUS"]


def test_a_different_model_selected_label_never_reaches_planning(monkeypatch):
    class WrongModel:
        events = []

        def __init__(self, *_args, **_kwargs):
            pass

        def invoke(self, _model, schema, _payload, _instruction):
            return schema(label="随访样本乙")

    monkeypatch.setattr(scoped_alias, "LocalJSON", WrongModel)
    result = scoped_alias.plan_with_alias("查询随访样本甲的科室", profile(),
                                         privacy_required=False, planner=never_plan)
    assert result["status"] == "CLARIFY"
    assert result["coverage"]["reason_codes"] == ["ALIAS_UNVERIFIED"]
