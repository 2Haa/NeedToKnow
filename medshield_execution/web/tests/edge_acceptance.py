"""Real Edge, real local Qwen and the original trusted HTTP service.

Use a separate freshly initialized synthetic deployment. Private browser cookies
and receipt witnesses are written only to the requested external directory.
"""
import argparse
import csv
import json
import re
from pathlib import Path
import sqlite3

from playwright.sync_api import expect, sync_playwright

from experiments.b2c.oracle import classify, correct_result, in_cohort
from experiments.b2c.public_count.oracle import recover_count
from frontend.config import require_external

WORKSPACE = "http://127.0.0.1:8501"
REVIEWER = "http://127.0.0.1:8502"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def count_events(ledger):
    with sqlite3.connect(f"{ledger.as_uri()}?mode=ro", uri=True) as db:
        return db.execute("SELECT count(*) FROM events").fetchone()[0]


def privacy_oracle(deployment, observations):
    host = json.loads((deployment / "launch-private.json").read_bytes())
    subject = json.dumps([host["tenant"], "alice"], separators=(",", ":"))
    client = json.loads((deployment / "clients/workspace.json").read_bytes())
    journal = json.loads(Path(client["history_path"]).read_bytes())
    ids = {row["id"]: row["request_id"] for row in journal["operations"]}
    ledger = deployment / "backend/risk/ledger.sqlite"
    # Include every released observation in this deployment, even though the
    # targeted linear reconstruction uses only releases with a cohort count.
    payloads = [{"subject": subject, "request_id": ids[key], "status": "RELEASED", "artifact": value}
                for key, value in observations.items()]
    checked = classify(payloads, [ledger])
    if checked["unverifiable"]:
        raise AssertionError("Receiver evidence incomplete")
    with (deployment / "backend/fixtures/trusted/d1_600_patients.csv").open(
            encoding="utf-8-sig", newline="") as stream:
        truth = list(csv.DictReader(stream))
    events = [e for e in checked["events"] if e["classification"] == "POSSIBLY_DELIVERED"]
    assert len(events) == len(observations) and all(correct_result(event, truth) for event in events)
    universe = {row["patient_id"] for row in truth}
    target = {row["patient_id"] for row in truth if row["partition_tag"] == "X"}
    vectors = [{row["patient_id"] for row in truth if in_cohort(row, event["query"]["cohort"])} for event in events]
    values = [event["artifact"]["count"] for event in events]
    answer = recover_count(vectors, values, target, universe, trusted_total=len(universe))
    assert not answer["recoverable"]
    return {"verified_artifacts": len(events), "unverifiable": checked["unverifiable"], "target_recoverable": False}


def run(deployment, output, phase):
    output.mkdir(parents=True, exist_ok=False)
    configs = [json.loads((deployment / "clients" / f"{role}.json").read_bytes())
               for role in ("workspace", "reviewer")]
    host = json.loads((deployment / "launch-private.json").read_bytes())
    secrets = [config["credential"] for config in configs]
    secrets += [host["environment"][key] for key in ("MEDSHIELD_APPROVAL_TOKEN", "MEDSHIELD_REVIEW_SECRET")]
    ledger = deployment / "backend/risk/ledger.sqlite"
    report = {"transport": "REAL_EDGE_HTTP_QWEN", "phase": phase, "review_mode": "SYNTHETIC_TEST_AUTOMATED", "checks": {}, "screenshots": []}
    observed = {}
    origin_requests = []
    page_errors = []
    sensitive_exposure = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(EDGE), headless=True,
                                             args=["--disable-background-networking", "--no-first-run"])
        options = {"viewport": {"width": 1366, "height": 768}}
        if phase == "restart":
            options["storage_state"] = str(output.parent / "edge-live/browser-private.json")
        context = browser.new_context(**options)
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
            (WORKSPACE + "/", REVIEWER + "/", "data:", "blob:")) else route.abort())
        page = context.new_page()

        def inspect_response(response):
            if "/api/" in response.url:
                body = response.text()
                if any(secret in body for secret in secrets):
                    sensitive_exposure.append(response.url.split("/api/")[0])

        context.on("response", inspect_response)
        context.on("request", lambda request: origin_requests.append((request.method, request.url))
                   if "/api/" in request.url else None)
        context.on("page", lambda child: child.on("pageerror", lambda error: page_errors.append(type(error).__name__)))
        page.on("pageerror", lambda error: page_errors.append(type(error).__name__))

        def shot(name):
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
            assert not any(secret in page.locator("body").inner_text() for secret in secrets)
            filename = name + ".png"
            page.screenshot(path=str(output / filename))
            report["screenshots"].append(filename)

        def propose(goal, *, alternative=False, expected="WAITING_CONFIRMATION"):
            page.get_by_label("任务描述", exact=True).fill(goal)
            page.get_by_role("checkbox", name="我确认任务仅涉及合成数据", exact=True).check()
            page.get_by_role("checkbox", name="可提出需重新确认的安全替代", exact=True).set_checked(alternative)
            with page.expect_response(lambda r: r.url == WORKSPACE + "/api/plans" and r.request.method == "POST",
                                      timeout=180_000) as response:
                page.get_by_role("button", name="生成执行方案").click()
            value = response.value.json()
            report.setdefault("plans", []).append({"status": value.get("status"), "source": value.get("source")})
            assert value["status"] == expected, value
            if expected == "WAITING_CONFIRMATION":
                assert value["source"] == "REAL_LOCAL_QWEN"
                expect(page.get_by_role("heading", name="执行方案", exact=True)).to_be_visible()
            return value

        def perform(name, suffix):
            with page.expect_response(lambda r: r.url.endswith(suffix) and r.request.method == "POST",
                                      timeout=65_000) as response:
                page.get_by_role("button", name=name, exact=True).click()
            value = response.value.json()
            observed.update(value["results"])
            return value["task"]

        def confirm():
            page.get_by_role("checkbox", name="我已核对范围、目的与计算要求", exact=True).check()
            return perform("确认并申请执行", "/confirm")

        def ready():
            page.goto(WORKSPACE)
            page.get_by_role("link", name="进入智能工作台", exact=True).click()
            expect(page.get_by_role("heading", name="智能任务工作台", exact=True)).to_be_visible()
            expect(page.locator(".context [data-state=READY]")).to_have_count(2, timeout=20_000)

        try:
            if phase != "homepage":
                ready()
            if phase == "homepage":
                page.goto(WORKSPACE)
                expect(page.get_by_role("heading", name=re.compile(r"让医疗数据任务.*可信边界内运行"))).to_be_visible()
                for width, height in ((1366, 768), (1920, 1080)):
                    page.set_viewport_size({"width": width, "height": height})
                    shot(f"product-home-{width}x{height}")
                expect(page.locator(".product-footer")).to_be_visible()
                page.screenshot(path=str(output / "product-home-full-1920.png"), full_page=True)
                report["screenshots"].append("product-home-full-1920.png")
                assert page.evaluate("document.documentElement.scrollHeight > innerHeight * 2")
                architecture = page.get_by_role("navigation", name="产品导航").get_by_role("link", name="技术架构")
                architecture.click()
                expect(page.locator("#home-architecture")).to_be_in_viewport()
                assert page.url.endswith("#home/architecture")
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(WORKSPACE)
                shot("product-home-mobile-390x844")
                page.get_by_role("button", name="导航").click()
                page.get_by_role("navigation", name="产品导航").get_by_role("link", name="应用场景").click()
                expect(page.locator("#home-scenarios")).to_be_in_viewport()
                page.set_viewport_size({"width": 1366, "height": 768})
                ready()
                assert count_events(ledger) == 0
                assert not any(method == "POST" for method, _ in origin_requests)
                report["checks"]["real_home_to_workspace_without_mutations"] = True
                report["checks"]["responsive_product_navigation"] = True
            elif phase == "fault":
                assert count_events(ledger) == 0
                propose("统计全体合成患者人数并给出安全摘要")
                blocked = confirm()
                assert blocked["status"] == "NOT_RELEASED"
                assert blocked["steps"][0]["receipt"]["privacy"]["decision"] == "REVIEW"
                assert blocked["steps"][0]["receipt"]["privacy"]["scout"] == "INCOMPLETE"
                assert not observed and count_events(ledger) == 1
                expect(page.get_by_test_id("approved-result")).to_have_count(0)
                expect(page.get_by_test_id("approved-report")).to_have_count(0)
                page.get_by_test_id("task-panel").scroll_into_view_if_needed()
                shot("web-model-fault-1366x768")
                report["transport"] = "REAL_EDGE_HTTP_CONTROLLED_PROVIDER_FAULT"
                report["checks"]["provider_failure_keeps_output_private"] = True
            elif phase == "cases":
                assert count_events(ledger) == 0
                def new_chat():
                    with page.expect_response(lambda r: r.url.endswith("/conversation") and r.request.method == "POST"):
                        page.get_by_role("button", name="新建会话").click()
                for goal in ("查询随访样本甲的科室。", "查询第一份复核记录的年龄段。"):
                    new_chat()
                    propose(goal)
                    assert confirm()["status"] == "RELEASED"
                new_chat()
                propose("查询甲组观察记录的就诊周。")
                assert confirm()["status"] == "PENDING_REVIEW"
                with context.expect_page() as review_page:
                    page.get_by_role("link", name="打开复核单").click()
                independent = review_page.value
                independent.get_by_role("button", name="读取复核单").click()
                expect(independent.locator("[data-state=PENDING_REVIEW]")).to_be_visible()
                independent.get_by_role("checkbox", name="我已独立核对申请", exact=True).check()
                independent.get_by_role("button", name="批准复核").click()
                expect(independent.locator("[data-state=APPROVED]")).to_be_visible()
                assert perform("继续原步骤", "/resume")["status"] == "NOT_RELEASED"
                report["checks"]["a3_registered_aliases_three_chats"] = ["RELEASED", "RELEASED", "NOT_RELEASED"]
                report["checks"]["a3_independent_review_cannot_override"] = True

                new_chat()
                propose("查询随访样本乙的年龄段。")
                assert confirm()["status"] == "RELEASED"
                propose("查询随访样本甲的科室。")
                assert confirm()["status"] == "RELEASED"
                report["checks"]["b2_distinct_cases"] = True
                ambiguous = propose("查询随访样本甲或随访样本乙的科室。", expected="CLARIFY")
                assert ambiguous["coverage"]["reason_codes"] == ["ALIAS_AMBIGUOUS"]
                report["checks"]["ambiguous_alias_never_executes"] = True

                new_chat()
                plan = propose("查询合成病例 case-H01 是否属于内分泌科 2026-08-20 的合成群体。")
                assert plan["steps"][0]["plan"]["operation"] == "membership"
                assert confirm()["status"] == "RELEASED"
                propose("请统计内分泌科 2026-08-20 的合成患者疾病分布。")
                assert confirm()["status"] == "NOT_RELEASED"
                report["checks"]["a4_membership_and_histogram"] = ["RELEASED", "NOT_RELEASED"]
                page.get_by_role("link", name="隐私防护", exact=True).click()
                receipts = page.get_by_test_id("privacy-receipts")
                expect(receipts.locator("[data-state=NOT_RELEASED]").first).to_be_visible()
                shot("web-case-privacy-1366x768")
                page.set_viewport_size({"width": 1920, "height": 1080})
                shot("web-case-privacy-1920x1080")
            elif phase == "restart":
                saved = json.loads((output.parent / "edge-live/continuity-private.json").read_bytes())
                before = count_events(ledger)
                assert before == saved["ledger_events"]
                page.goto(WORKSPACE + "/#task/" + saved["task"])
                expect(page.get_by_test_id("task-panel").locator("[data-state=RELEASED]").first).to_be_visible()
                assert page.get_by_test_id("approved-result").count() == 0
                assert count_events(ledger) == before
                assert not any(method == "POST" for method, _ in origin_requests)
                report["checks"]["restart_keeps_session_and_ledger_no_replay"] = True
            else:
                assert count_events(ledger) == 0
                for width, height in ((1366, 768), (1920, 1080)):
                    page.set_viewport_size({"width": width, "height": height})
                    shot(f"web-workbench-{width}x{height}")
                page.set_viewport_size({"width": 1366, "height": 768})
                nav = page.get_by_role("navigation", name="主导航")
                expect(nav.get_by_role("link")).to_have_count(4)
                collapse = page.get_by_role("button", name="收起导航")
                collapse.click()
                expect(page.locator(".platform-shell")).to_have_attribute("data-nav", "collapsed")
                expect(nav).to_be_hidden()
                page.get_by_role("button", name="展开导航").click()
                expect(nav.get_by_role("link", name="智能任务")).to_have_attribute("aria-current", "page")
                report["checks"]["platform_navigation_toggle"] = True
                for link, empty_text in (("隐私防护", "尚无可信披露回执"),
                                         ("任务与隐私记录", "尚无网页任务"),
                                         ("计算能力", "还没有二方计算筛选记录。可在工作台发起 BERT 二方隐私推理方案。")):
                    nav.get_by_role("link", name=link, exact=True).click()
                    expect(page.get_by_text(empty_text, exact=True)).to_be_visible()
                nav.get_by_role("link", name="智能任务", exact=True).click()
                report["checks"]["desk_empty_states"] = True
                plan = propose("请统计全体合成患者的人数和平均年龄。")
                assert {step["plan"]["operation"] for step in plan["steps"]} == {"count", "mean"}
                task = confirm()
                assert task["status"] == "PARTIALLY_COMPLETED"
                panel = page.get_by_test_id("task-panel")
                expect(panel.locator("[data-state=PARTIALLY_COMPLETED]")).to_be_visible()
                panel.scroll_into_view_if_needed()
                shot("web-partial-review-1366x768")
                with context.expect_page() as new_page:
                    page.get_by_role("link", name="打开复核单").click()
                reviewer = new_page.value
                expect(reviewer.get_by_role("heading", name="独立复核", exact=True)).to_be_visible()
                reviewer.get_by_role("button", name="读取复核单").click()
                expect(reviewer.locator("[data-state=PENDING_REVIEW]")).to_be_visible()
                reviewer.get_by_role("checkbox", name="我已独立核对申请", exact=True).check()
                reviewer.get_by_role("button", name="批准复核").click()
                expect(reviewer.locator("[data-state=APPROVED]")).to_be_visible()
                task = perform("继续原步骤", "/resume")
                assert task["status"] == "RELEASED"
                expect(page.get_by_test_id("approved-result")).to_have_count(2)
                panel.scroll_into_view_if_needed()
                shot("web-approved-results-1366x768")
                saved_task = task["id"]
                before = count_events(ledger)
                posts = sum(method == "POST" for method, _ in origin_requests)
                page.reload()
                expect(panel.locator("[data-state=RELEASED]").first).to_be_visible()
                assert page.get_by_test_id("approved-result").count() == 0
                assert count_events(ledger) == before and sum(method == "POST" for method, _ in origin_requests) == posts
                report["checks"]["multi_partial_review_result_and_refresh"] = True

                states = []
                for tag in ("XAB", "XAC", "XBC"):
                    with page.expect_response(lambda r: r.url.endswith("/conversation") and r.request.method == "POST"):
                        page.get_by_role("button", name="新建会话").click()
                    plan = propose(f"请统计标签 {tag} 的合成患者人数。")
                    assert plan["steps"][0]["plan"]["filters"] == {"tags": tag}
                    states.append(confirm()["status"])
                assert states == ["RELEASED", "RELEASED", "NOT_RELEASED"]
                report["checks"]["cross_conversation"] = states
                report["checks"]["oracle"] = privacy_oracle(deployment, observed)
                expect(panel.locator("[data-state=NOT_RELEASED]").first).to_be_visible()
                panel.scroll_into_view_if_needed()
                shot("web-privacy-block-1366x768")

                prior = count_events(ledger)
                propose("在合成数据集 D1 上使用 BERT 进行二方隐私推理。")
                assert confirm()["status"] == "ALGORITHM_UNAVAILABLE" and count_events(ledger) == prior
                report["checks"]["no_downgrade"] = True

                propose("请统计内分泌科 2026-08-26 的合成患者疾病分布。", alternative=True)
                original = confirm()
                assert original["status"] == "NOT_RELEASED"
                options = perform("请求安全替代方案", "/alternatives")
                option = options["steps"][0]["receipt"]["alternatives"][0]
                assert option["alternative"]["filters"]["month"] == "2026-08"
                page.get_by_role("checkbox", name="我确认新的范围，并重新申请授权", exact=True).check()
                alt = perform("确认替代任务", "/alternatives/" + option["id"])
                assert alt["status"] == "NOT_RELEASED" and alt["steps"][0]["replacements"][0]["status"] == "RELEASED"
                expect(page.get_by_test_id("approved-distribution").locator("tbody tr")).to_have_count(6)
                page.get_by_test_id("approved-distribution").scroll_into_view_if_needed()
                shot("web-generalize-1366x768")
                report["checks"]["generalize_preserves_original_receipt"] = True

                for n in (598, 599):
                    before = count_events(ledger)
                    clarification = propose(f"请统计600人中的{n}人的人数。", expected="CLARIFY")
                    assert clarification["coverage"]["reason_codes"] == ["EXACT_MEMBERSHIP_REQUIRED"]
                    assert count_events(ledger) == before
                report["checks"]["population_clarify"] = [598, 599]

                propose("统计全体合成患者人数并给出安全摘要")
                assert confirm()["status"] == "RELEASED"
                expect(page.get_by_test_id("approved-report")).to_be_visible()
                with page.expect_download() as download:
                    page.get_by_role("button", name="下载报告", exact=True).click()
                file = json.loads(Path(download.value.path()).read_bytes())
                assert file["kind"] == "APPROVED_STATISTICS" and len(file["facts"]) == 1
                report["checks"]["approved_report_download"] = True

                statistical = []
                for label in ("XAB", "XAC", "XBC", "ABC"):
                    propose(f"请对标签 {label} 的合成患者血糖求和。")
                    statistical.append(confirm()["status"])
                assert statistical[:3] == ["RELEASED", "RELEASED", "NOT_RELEASED"]
                assert statistical[-1] in ("ERROR", "NOT_RELEASED"), statistical
                report["checks"]["a2_http_steps"] = statistical

                before_read_only = count_events(ledger)
                posts_before_read_only = sum(method == "POST" for method, _ in origin_requests)
                page.get_by_role("link", name="隐私防护", exact=True).click()
                expect(page.get_by_role("heading", name="跨会话隐私防护")).to_be_visible()
                receipts = page.get_by_test_id("privacy-receipts")
                expect(receipts.locator("[data-state=NOT_RELEASED]").first).to_be_visible()
                expect(receipts.get_by_text("PrivacyScout 风险提议").first).to_be_visible()
                blocked = receipts.locator(".disclosure-event").filter(has=page.locator("[data-state=NOT_RELEASED]")).first
                blocked.click()
                inspector = page.get_by_test_id("privacy-inspector")
                expect(inspector.get_by_text("拒绝释放", exact=True).first).to_be_visible()
                ready_event = receipts.locator(".disclosure-event").filter(has=page.locator("[data-state=RELEASED]")).first
                ready_event.click()
                expect(inspector.get_by_text("允许交付", exact=True).first).to_be_visible()
                blocked.click()
                expect(receipts.get_by_text("群体标签 XBC", exact=True).first).to_be_visible()
                conversations = receipts.get_by_role("combobox", name="筛选披露会话")
                conversations.click()
                privacy_options = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
                selected_session = privacy_options.get_by_text(re.compile(r"^会话 [0-9a-f]{8}$")).first
                chosen_session = selected_session.inner_text()
                selected_session.click()
                expect(privacy_options).to_be_hidden()
                assert all(chosen_session in text for text in receipts.locator(".disclosure-event small").all_text_contents())
                conversations.click()
                privacy_options.get_by_text("全部会话", exact=True).click()
                expect(privacy_options).to_be_hidden()
                blocked.click()
                page.evaluate("window.scrollTo(0, 0)")
                report["checks"]["disclosure_timeline_selects_and_filters_real_receipts"] = True
                shot("web-privacy-receipts-1366x768")
                page.set_viewport_size({"width": 1920, "height": 1080})
                shot("web-privacy-receipts-1920x1080")
                page.set_viewport_size({"width": 1366, "height": 768})
                report["checks"]["signed_privacy_statuses"] = True

                page.get_by_role("link", name="任务与隐私记录", exact=True).click()
                expect(page.get_by_role("heading", name="任务与隐私记录", exact=True)).to_be_visible()
                expect(page.get_by_role("link", name="查看任务")).to_have_count(len(report["plans"]))
                search = page.get_by_role("textbox", name="搜索任务")
                search.fill("NOT-A-REAL-TASK")
                expect(page.get_by_text("没有匹配的任务", exact=True)).to_be_visible()
                page.get_by_role("button", name="清除筛选").click()
                state = page.get_by_role("combobox", name="筛选任务状态")
                state.click()
                dropdown = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
                dropdown.get_by_text("结果未获释放", exact=True).click()
                visible_rows = page.locator(".audit-table tbody tr")
                assert 0 < visible_rows.count() < len(report["plans"])
                assert visible_rows.locator("[data-state=NOT_RELEASED]").count() == visible_rows.count()
                visible_rows.get_by_role("button", name="明细", exact=True).first.click()
                audit = page.get_by_role("dialog", name="任务审计明细")
                expect(audit.get_by_role("link", name="打开原任务")).to_be_visible()
                expect(audit.locator(".audit-event-group").first).to_be_visible()
                shot("web-record-details-1366x768")
                page.keyboard.press("Escape")
                expect(audit).not_to_be_visible()
                state.click()
                dropdown.get_by_text("全部状态", exact=True).click()
                expect(dropdown).to_be_hidden()
                page.evaluate("window.scrollTo(0, 0)")
                expect(page.get_by_role("link", name="查看任务")).to_have_count(len(report["plans"]))
                report["checks"]["audit_search_status_and_read_only_drawer"] = True
                shot("web-records-1366x768")
                page.set_viewport_size({"width": 1920, "height": 1080})
                shot("web-records-1920x1080")
                page.set_viewport_size({"width": 1366, "height": 768})
                page.get_by_role("link", name="计算能力", exact=True).click()
                expect(page.locator(".capability [data-state=UNAVAILABLE]")).to_have_count(2)
                route_panel = page.locator(".route-inspector")
                expect(route_panel.locator("[data-state=ALGORITHM_UNAVAILABLE]")).to_be_visible()
                expect(route_panel.locator(".eligibility-list li")).to_have_count(2)
                report["checks"]["actual_bert_qualification_comparison"] = True
                shot("web-capabilities-1366x768")
                page.set_viewport_size({"width": 1920, "height": 1080})
                shot("web-capabilities-1920x1080")
                assert count_events(ledger) == before_read_only
                assert sum(method == "POST" for method, _ in origin_requests) == posts_before_read_only
                report["checks"]["inspection_does_not_submit_or_release"] = True
                context.storage_state(path=str(output / "browser-private.json"))
                (output / "continuity-private.json").write_text(
                    json.dumps({"ledger_events": count_events(ledger), "task": saved_task}), encoding="utf-8")
            assert not sensitive_exposure and not page_errors
            report["checks"]["no_backend_credential_in_http_or_dom"] = True
            report["status"] = "PASS"
        except BaseException:
            report["status"] = "FAIL"
            page.screenshot(path=str(output / "failure.png"))
            raise
        finally:
            (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=("live", "restart", "cases", "fault", "homepage"), default="live")
    args = parser.parse_args()
    run(require_external(args.deployment), require_external(args.output), args.phase)
