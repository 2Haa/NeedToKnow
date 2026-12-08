import pytest

from orchestration.reports import ReportOutline, approved_report


class FixtureCaller:
    def __init__(self, order):
        self.order = order
        self.payload = None

    def invoke(self, _model, schema, payload, _instruction):
        self.payload = payload
        return schema(order=self.order)


def test_report_excludes_denied_and_renders_approved_value():
    caller = FixtureCaller(["F1"])
    receipt = {"status": "RELEASED", "artifact": {"statistic": "count", "value": "15", "count": 15}}
    denied = {"status": "NOT_RELEASED", "artifact": {"value": "PRIVATE_CANARY"}}
    report = approved_report([receipt, denied], caller)
    assert report["facts"] == [{"fact_ref": "F1", "label": "患者人数", "value": "15"}]
    assert "PRIVATE_CANARY" not in str(caller.payload)


def test_report_rejects_invented_references():
    caller = FixtureCaller(["F99"])
    receipt = {"status": "RELEASED", "artifact": {"statistic": "count", "value": "15", "count": 15}}
    with pytest.raises(ValueError, match="REPORT_REFERENCE_MISMATCH"):
        approved_report([receipt], caller)
