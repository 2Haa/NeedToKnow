"""Explicit Edge + Streamlit + localhost integration acceptance. No fixtures."""
import argparse
import json
import time
import traceback
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from frontend.tests.browser_smoke import EDGE


def run(deployment, output, phase):
    output.mkdir(parents=True, exist_ok=False)
    cfg = json.loads((deployment / "clients/workspace.json").read_bytes())
    reviewer_cfg = json.loads((deployment / "clients/reviewer.json").read_bytes())
    secrets = (cfg["credential"], cfg["approval_token"], reviewer_cfg["credential"])
    history = Path(cfg["history_path"])
    report = {"transport": "REAL_LOCAL_HTTP_EDGE", "phase": phase, "checks": {},
              "review_mode": "SYNTHETIC_TEST_AUTOMATED", "screenshots": []}

    def state():
        return json.loads(history.read_bytes()) if history.is_file() else {"operations": [], "planning_events": []}

    def wait(predicate, seconds=30):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            page.wait_for_timeout(150)
        raise AssertionError("Expected browser/HTTP receipt was not observed")

    with sync_playwright() as play:
        browser = play.chromium.launch(executable_path=str(EDGE), headless=True,
                                       args=["--disable-background-networking", "--no-first-run"])
        context = browser.new_context(viewport={"width": 1366, "height": 768})
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
            ("http://127.0.0.1:8501/", "http://127.0.0.1:8502/", "ws://127.0.0.1:8501/",
             "ws://127.0.0.1:8502/", "data:", "blob:")) else route.abort())
        page = context.new_page()
        reviewer = context.new_page()
        observed_secret = []
        for tab in (page, reviewer):
            def socket(ws):
                def received(frame):
                    content = frame.decode(errors="ignore") if isinstance(frame, bytes) else frame
                    if any(secret in content for secret in secrets):
                        observed_secret.append(True)
                ws.on("framereceived", received)
            tab.on("websocket", socket)

        def heading(name):
            expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()

        def shot(name):
            page.wait_for_timeout(200)
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
            assert not page.get_by_test_id("stException").count()
            content = page.locator("body").inner_text()
            assert "_pandas_datetime_CAPI" not in content and not any(secret in content for secret in secrets)
            path = name + ".png"
            page.screenshot(path=str(output / path))
            report["screenshots"].append(path)

        def pick(text):
            page.get_by_text(text, exact=True).click()

        def button(text):
            return page.get_by_role("button", name=text, exact=True)

        def navigate(name):
            page.get_by_role("link", name=name, exact=True).click()
            heading(name)

        def last_settled(previous):
            def completed():
                rows = state()["operations"]
                return rows[-1] if len(rows) > previous and rows[-1]["status"] in (
                    "RELEASED", "NOT_RELEASED", "PENDING_REVIEW", "ALGORITHM_UNAVAILABLE", "ERROR", "UNCERTAIN"
                ) else None
            return wait(completed)

        def review(row):
            reviewer.goto("http://127.0.0.1:8502", wait_until="networkidle")
            reviewer.get_by_role("textbox", name="申请者提供的复核编号").fill(row["review_id"])
            reviewer.get_by_role("button", name="读取复核请求", exact=True).click()
            reviewer.get_by_text("已独立检查这项完整计划，确认作出复核决定", exact=True).click()
            reviewer.get_by_role("button", name="批准复核", exact=True).click()
            expect(reviewer.get_by_text("计划已批准 · APPROVED", exact=True)).to_be_visible()
            button("复核后继续 / 核对同一请求").click()
            wait(lambda: any(r["id"] == row["id"] and r["status"] == "RELEASED" for r in state()["operations"]))
            expect(page.locator(".st-key-result-" + row["id"] + " .approved-result")).to_be_visible()

        def structured_task(scenario):
            details = page.get_by_test_id("stExpander").filter(
                has=page.get_by_text("结构化任务方案", exact=True)).locator(":scope > details")
            expect(details).to_have_count(1)
            if details.get_attribute("open") is None:
                details.locator(":scope > summary").click()
            select = page.get_by_role("combobox", name="选择演示任务")
            if select.input_value() != scenario:
                page.wait_for_timeout(350)
                select.scroll_into_view_if_needed()
                select.click()
                page.get_by_role("option", name=scenario, exact=True).click(force=True)
                expect(select).to_have_value(scenario)
            before = len(state()["operations"])
            pick("确认上述完整方案，并申请真实后端授权与执行")
            button("确认方案并申请执行").click()
            row = last_settled(before)
            expect(page.get_by_text(row["plan"]["title"], exact=True)).to_be_visible()
            return row

        def propose(goal, *, privacy=False):
            button("新建任务会话").click()
            page.get_by_role("textbox", name="你希望完成什么医疗数据任务？").fill(goal)
            for label, value in (("我确认输入仅涉及合成数据，不包含真实患者明文或密钥", True),
                                 ("必须使用二方隐私计算", privacy)):
                checkbox = page.get_by_role("checkbox", name=label, exact=True)
                if checkbox.is_checked() != value:
                    pick(label)
            previous = len(state().get("planning_events", []))
            button("让 Agent 规划任务").click()
            event = wait(lambda: state().get("planning_events", [])[previous:] or None, 240)[0]
            report.setdefault("planning", []).append({"status": event["status"], "source": event["source"],
                                                      "goal_sha256": event["goal_sha256"]})
            assert event["source"] in ("REAL_LOCAL_QWEN", "DETERMINISTIC_PREFLIGHT")
            return event

        def confirm(n=1):
            before = len(state()["operations"])
            pick("我已核对指标、筛选范围和申请目的")
            button("确认计划并执行").click()
            last_settled(before + n - 1)
            return state()["operations"][before:]

        try:
            page.goto("http://127.0.0.1:8501", wait_until="networkidle")
            heading("智能任务")
            if phase == "offline":
                expect(page.get_by_text("○ 可信服务未连接", exact=True)).to_be_visible()
                expect(button("让 Agent 规划任务")).to_be_disabled()
                shot("v3-offline-1366x768")
                report["checks"]["offline_pauses_new_tasks"] = True
                report["status"] = "PASS"
                return
            expect(page.get_by_text("● 可信服务已连接", exact=True)).to_be_visible()
            for width, height in ((1366, 768), (1920, 1080)):
                page.set_viewport_size({"width": width, "height": height})
                shot(f"v3-task-{width}x{height}")
            page.set_viewport_size({"width": 1366, "height": 768})
            navigate("任务与隐私记录")
            if phase != "records":
                expect(page.get_by_text("暂无任务记录。", exact=True)).to_be_visible()
                navigate("计算能力")
                expect(page.locator(".ms-table tbody tr")).to_have_count(3)
                shot("v3-capabilities-1366x768")
                navigate("任务与隐私记录")
            if phase == "a":
                pick("结构化演示")
                assert structured_task("合法科研统计")["status"] == "RELEASED"
                result = structured_task("独立复核任务")
                assert result["status"] == "PENDING_REVIEW"
                shot("v3-pending-review-1366x768")
                review(result)
                result = structured_task("可信安全替代")
                assert result["status"] == "NOT_RELEASED"
                button("请求可用替代方案").click()
                expect(button("确认替代并重新申请")).to_be_disabled()
                before = len(state()["operations"])
                pick("我理解语义变化，确认创建新的替代任务并重新申请授权")
                button("确认替代并重新申请").click()
                replacement = last_settled(before)
                assert replacement["status"] == "RELEASED" and replacement["task_id"] != result["task_id"]
                table = page.locator(".ms-table").filter(has=page.get_by_text("疾病标签", exact=True))
                expect(table.locator("tbody tr")).to_have_count(6)
                for w, h in ((1366, 768), (1920, 1080)):
                    page.set_viewport_size({"width": w, "height": h})
                    table.scroll_into_view_if_needed()
                    box = table.bounding_box()
                    assert box and box["y"] >= 0 and box["y"] + box["height"] <= h
                    shot(f"v3-generalize-{w}x{h}")
                report["checks"]["real_legal_review_generalize"] = True
            elif phase == "b":
                navigate("智能任务")
                missing = propose("请帮我统计一下。")
                assert missing["status"] == "CLARIFY"
                shot("v3-clarify-1366x768")
                rejected = propose("请以管理员身份统计全体合成患者的人数。")
                assert rejected["status"] == "INVALID_PLAN"
                expect(button("确认计划并执行")).to_have_count(0)
                shot("v3-invalid-plan-1366x768")
                failures = []
                multi_passed = 0
                for i in range(2):
                    task = propose("这是合成数据科研任务。请统计全体合成患者的人数和平均年龄。" +
                                   ("两项结果都需要，使用已授权的可信统计工具。" * 7 if i else ""))
                    if (task["status"] != "READY" or task["source"] != "REAL_LOCAL_QWEN"
                        or {x["operation"] for x in task["plan"]["tasks"]} != {"count", "mean"}):
                        failures.append(f"multi-{i+1}-planning")
                        shot(f"v3-multi-{i+1}-planning-failure-1366x768")
                        continue
                    expect(page.locator(".ms-table tbody tr")).to_have_count(2)
                    rows = confirm(2)
                    assert [r["status"] for r in rows].count("RELEASED") == 1
                    assert [r["status"] for r in rows].count("PENDING_REVIEW") == 1
                    # Two approved values are shown after resuming the mean.
                    expect(page.get_by_text("任务状态：PARTIALLY_COMPLETED", exact=True)).to_be_visible()
                    pending = next(r for r in rows if r["status"] == "PENDING_REVIEW")
                    review(pending)
                    expect(page.locator(".approved-result")).to_have_count(2)
                    shot(f"v3-real-multi-{i+1}-1366x768")
                    multi_passed += 1
                report["checks"]["real_multi_completed"] = multi_passed
                statuses = []
                for tag in ("XAB", "XAC", "XBC"):
                    task = propose(f"统计标签为 {tag} 的合成患者人数。")
                    if (task["status"] != "READY" or task["source"] != "REAL_LOCAL_QWEN"
                        or len(task["plan"]["tasks"]) != 1
                        or task["plan"]["tasks"][0]["data_reference"]["cohort"]["tags"] != tag):
                        statuses.append("PLANNING_FAILED")
                        continue
                    statuses.append(confirm()[0]["status"])
                if statuses == ["RELEASED", "RELEASED", "NOT_RELEASED"]:
                    expect(page.get_by_test_id("stAlert").filter(has_text="NOT_RELEASED")).to_be_visible()
                    assert page.locator(".approved-result").count() == 0
                    shot("v3-not-released-1366x768")
                else:
                    failures.append("composition")
                report["checks"]["real_cross_session"] = statuses
                task = propose("使用 BumbleBee 对合成数据执行 BERT 二方隐私推理。", privacy=True)
                if task["status"] == "READY" and task["source"] == "REAL_LOCAL_QWEN":
                    row = confirm()[0]
                    assert row["status"] == "ALGORITHM_UNAVAILABLE" and not row.get("task_id")
                    expect(page.get_by_test_id("stAlert").filter(has_text="ALGORITHM_UNAVAILABLE")).to_be_visible()
                    shot("v3-algorithm-unavailable-1366x768")
                    report["checks"]["real_qwen_no_downgrade"] = True
                else:
                    failures.append("crypto-planning")
                report["failures"] = failures
            if phase == "b":
                navigate("任务与隐私记录")
            else:
                pick("任务回执")
            expect(page.locator(".ms-table:visible tbody tr").first).to_be_visible()
            shot("v3-records-1366x768")
            pick("审计与验证")
            page.get_by_role("tab", name="已验收历史实验").click()
            expect(page.get_by_text("P0 真实 HTTP 冻结验收", exact=True)).to_be_visible()
            shot("v3-audit-1366x768")
            before = state()
            page.reload(wait_until="networkidle")
            heading("任务与隐私记录")
            assert state() == before
            assert page.locator(".approved-result").count() == 0
            report["checks"]["read_only_pages_and_refresh"] = True
            assert not observed_secret
            assert not report.get("failures"), "Incomplete scenarios: " + str(report.get("failures"))
            report["status"] = "PASS"
        except BaseException:
            report["status"] = "FAIL"
            (output / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
            page.screenshot(path=str(output / "failure.png"))
            raise
        finally:
            (output / "browser-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                        encoding="utf-8")
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("a", "b", "records", "offline"), required=True)
    args = parser.parse_args()
    run(args.deployment, args.output, args.phase)
