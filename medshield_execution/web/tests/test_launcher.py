"""Local control marker contract. Real Windows process lifecycle is tested separately."""
import json
from pathlib import Path
from threading import Thread
import time

import pytest
from web.launcher import request_stop


def test_stop_request_names_current_supervisor_only(tmp_path):
    nonce = "a" * 32
    active = tmp_path / "active.json"
    active.write_text(json.dumps({"instance": nonce, "pid": 1234}), encoding="utf-8")
    marker = tmp_path / ("stop-" + nonce)

    def simulated_supervisor():
        deadline = time.monotonic() + 4
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists()
        (tmp_path / ("stopped-" + nonce + ".json")).write_text('{"clean":true}', encoding="utf-8")
        active.unlink()

    worker = Thread(target=simulated_supervisor)
    worker.start()
    request_stop(tmp_path)
    worker.join(5)
    assert not worker.is_alive()


def test_stop_rejects_invalid_instance(tmp_path):
    active = tmp_path / "active.json"
    active.write_text('{"instance":"../../unrelated"}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="无法验证"):
        request_stop(tmp_path)
    assert list(tmp_path.iterdir()) == [active]
