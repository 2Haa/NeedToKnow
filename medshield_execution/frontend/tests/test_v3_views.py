"""UI regressions with no Pandas/Arrow rendering path."""
from pathlib import Path

import pytest
from frontend.tables import html_table
from frontend.tests.test_v2_ui import v2


ROOT = Path(__file__).resolve().parents[2]


def test_table_escapes_all_untrusted_cells_and_headers():
    data = html_table(("<x>",), [('<img src=x onerror="alert(1)">',), (None,)])
    assert "<img" not in data and "<x>" not in data
    assert "&lt;x&gt;" in data and "&quot;alert(1)&quot;" in data and "—" in data


def test_no_production_dataframe_marshalling_on_any_page():
    for name in ("app.py", "v2_app.py", "v3_app.py"):
        code = (ROOT / "frontend" / name).read_text(encoding="utf-8")
        assert "st.dataframe(" not in code and "st.table(" not in code


def test_v3_empty_page_and_unexpected_error_are_controlled(v2, caplog, monkeypatch):
    from frontend import v3_app
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(ROOT / "frontend/v3_app.py"))
    app.run()
    assert not app.exception and app.title[0].value == "智能任务"
    assert "v3_active" not in app.session_state
    assert any(button.label == "让 Agent 规划任务" for button in app.button)

    def failed(*args):
        raise AttributeError("INTERNAL_ONLY_PANDAS_CAPI")
    monkeypatch.setattr(v3_app.ui, "resources", failed)
    app.run()
    assert not app.exception and "受信配置未加载" in app.error[0].value
    assert "INTERNAL_ONLY_PANDAS_CAPI" not in app.error[0].value
    assert "INTERNAL_ONLY_PANDAS_CAPI" in caplog.text
