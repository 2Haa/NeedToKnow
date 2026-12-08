"""Local competition workspace. Plans are advisory; results are approved HTTP artifacts."""
import os
import secrets
from html import escape

import streamlit as st

from frontend import app as ui
from frontend.diagnostics import render_failure
from frontend.tables import show_table
from orchestration.algorithms import registry, schedule
from orchestration.models import SubmitPlan
from orchestration.progress import bundle_progress
from orchestration.runtime import Orchestrator, load_profile, planning_records, record_planning

TITLES = {
    "count": "人数", "sum": "求和", "mean": "平均值", "histogram": "疾病分布",
    "fact": "病例事实", "inference": "隐私推理", "age": "年龄", "glucose_mg_dl": "血糖",
    "department": "科室", "age_band": "年龄段", "visit_week": "就诊周",
    "disease_label": "疾病标签", "research": "科研统计", "privacy_evaluation": "隐私评估",
    "treatment": "合成病例诊疗", "two_party_mpc": "二方隐私计算", "trusted_service": "可信统计",
}
ERRORS = {
    "CLARIFY": "请明确指标、筛选范围或病例引用，再提交任务。",
    "UNSUPPORTED": "当前工具不支持这项任务。",
    "MODEL_UNAVAILABLE": "本地模型不可用或版本核验失败。请检查 Ollama。",
    "INVALID_PLAN": "候选计划未通过校验。请具体写明指标和范围。",
}


def label(value):
    return TITLES.get(value, value or "—")


def header(title, description):
    st.html('<div class="v3-eyebrow">医疗数据 · 本地合成演示</div>')
    st.title(title)
    st.html('<p class="v3-subtitle">' + escape(description) + '</p>')


def connection(client, key="offline"):
    online = st.session_state.get("connection") == "ONLINE"
    st.html('<span class="v3-connection' + (' ok' if online else '') + '">' +
            ('可信服务已连接' if online else '可信服务未连接') + '</span>')
    if st.button("检查连接", key="v3_connection_" + key):
        ui.check_connection(client)
        st.rerun()


def capabilities(client):
    header("计算能力", "路径由已核验的能力与任务要求决定。")
    rows = [("可信统计", "已连接" if st.session_state["connection"] == "ONLINE" else "未连接",
             "合成数据统计和授权事实查询，可信服务检查后释放")]
    for adapter, name in zip(registry(), ("BumbleBee", "轻量化 BumbleBee")):
        cap = adapter.capability()
        rows.append((name, cap.availability, "等待经过核验的算法实现，暂无执行或性能记录"))
    show_table(("计算路径", "当前状态", "范围"), rows)
    st.caption("要求二方隐私计算时，系统保留要求并报告路径不可用。")
    with st.expander("连接检查"):
        connection(client, "capabilities")


def plan_table(plan):
    rows = []
    for i, task in enumerate(plan.tasks, 1):
        ref = task.data_reference
        scope = "、".join(f"{label(k)}：{v}" for k, v in ref.cohort.model_dump(exclude_none=True).items())
        rows.append((i, label(task.operation), label(ref.field or task.model),
                     ref.entity_ref or scope or "全部群体", label(task.purpose), label(task.required_security)))
    show_table(("步骤", "操作", "字段 / 模型", "范围", "申请目的", "计算要求"), rows)


def display_row(row, controller):
    if row["status"] == "ALGORITHM_UNAVAILABLE":
        st.warning("ALGORITHM_UNAVAILABLE · 未启动算法。未提交可信执行任务。")
        return
    ui.render_record(row, controller, result_first=True)


def task_page(cfg, client, journal, profile):
    header("智能任务", "用自然语言描述医疗数据任务。确认计划后，由可信服务验证权限和披露风险。")
    left, right = st.columns([3, 1], gap="large")
    orch = Orchestrator(client, journal, profile)
    with right:
        with st.container(border=True):
            st.markdown("**执行环境**")
            st.caption(cfg.display_name + " · " + cfg.role_label)
            st.caption("身份标签来自宿主配置。实际权限以服务响应为准。")
            st.caption("模型：本地 Qwen3:4b")
            st.caption("可信统计：使用现有受保护 HTTP 路径。")
            st.caption("BumbleBee 两版本：等待接入。")
        if st.button("新建任务会话"):
            st.session_state["chat"] = "v3-" + secrets.token_hex(8)
            st.session_state.pop("v3_active", None)
            st.rerun()
        st.link_button("独立复核", "http://127.0.0.1:8502")

    with left:
        with st.form("v3_goal"):
            st.caption("数据源：D1 合成医疗研究快照")
            goal = st.text_area("你希望完成什么医疗数据任务？",
                                placeholder="例如：统计全部合成患者的人数和平均年龄。",
                                max_chars=2000, height=132)
            synthetic = st.checkbox("我确认输入仅涉及合成数据，不包含真实患者明文或密钥")
            privacy = st.checkbox("必须使用二方隐私计算")
            requested = st.form_submit_button("让 Agent 规划任务", type="primary",
                                              disabled=st.session_state["connection"] != "ONLINE")
        if requested:
            if not synthetic or not goal.strip():
                st.warning("请填写任务并确认合成数据范围。")
            else:
                from orchestration.planner import make_plan

                with st.spinner("本地 Qwen 正在规划任务…"):
                    result = make_plan(goal, snapshot=profile.snapshot,
                                       expected_digest=profile.model_digest, privacy_required=privacy)
                oid = secrets.token_hex(12)
                record_planning(journal, oid, result)
                st.session_state["v3_active"] = (oid, result, privacy)
        active = st.session_state.get("v3_active")
        if not active:
            return
        oid, result, privacy = active
        if result["status"] != "READY":
            st.warning(ERRORS.get(result["status"], "当前计划不可执行。"))
            st.caption(result["status"])
            return
        plan = SubmitPlan.model_validate(result["plan"])
        overall, steps = bundle_progress(journal, oid, len(plan.tasks))
        if overall != "WAITING_CONFIRMATION":
            st.subheader("执行结果")
            st.markdown("**任务状态：" + overall + "**")
            if overall == "PARTIALLY_COMPLETED":
                st.info("仅部分步骤已获得结果。请逐步核对。")
            if overall == "EXECUTION_UNCERTAIN":
                st.warning("有步骤状态尚未确认。系统保留原请求标识，不会自动重发或补建任务。")
            show_table(("步骤", "操作", "实际状态"),
                       ((step["index"], label(task.operation), step["status"])
                        for step, task in zip(steps, plan.tasks)))
            history = journal.operations()
            for step in steps:
                row = step["row"]
                if not row:
                    continue
                display_row(row, orch.controller)
                for option in row.get("alternatives", []):
                    alternative = next((x for x in history if x["id"] == "alternative-" + option["id"]), None)
                    if alternative:
                        st.markdown("**已确认的替代任务**")
                        display_row(alternative, orch.controller)
        with st.container(border=True):
            st.subheader("执行计划")
            plan_table(plan)
            st.html('<div class="v3-route">核对计划 → 可信授权与证据 → 计算路径 → 隐私释放检查</div>')
            with st.expander("计划完整参数与模型回执"):
                st.json(plan.model_dump(mode="json"))
                st.json(result.get("events", []))
            if any(schedule(task)["status"] == "ALGORITHM_UNAVAILABLE" for task in plan.tasks):
                st.info("部分或全部步骤需要尚未接入的二方计算后端。")
            if overall == "WAITING_CONFIRMATION":
                st.caption("PLANNED · WAITING_CONFIRMATION")
                confirmed = st.checkbox("我已核对指标、筛选范围和申请目的", key="v3_confirm_" + oid)
                if st.button("确认计划并执行", type="primary", key="v3_execute",
                             disabled=not confirmed or st.session_state["connection"] != "ONLINE"):
                    with st.spinner("等待可信服务处理…"):
                        answers = orch.execute_confirmed(result["plan"], oid, st.session_state["chat"],
                                                         privacy_required=privacy)
                    for answer in answers:
                        if answer["artifact"] is not None:
                            st.session_state["approved_artifacts"][answer["operation_id"]] = answer["artifact"]
                    st.rerun()


def record_page(cfg, client, journal):
    header("任务与隐私记录", "本客户端的任务回执。可信披露历史由后端维护。")
    view = st.radio("记录视图", ("任务回执", "审计与验证", "结构化演示"), horizontal=True,
                    label_visibility="collapsed")
    if view == "结构化演示":
        ui.workspace(cfg, client, journal, structured_only=True)
        return
    if view == "审计与验证":
        ui.audit(cfg, client, journal)
        with st.expander("规划回执"):
            st.json(planning_records(journal)[-10:])
        return
    rows = journal.operations()
    plans = [item for item in planning_records(journal)[-15:] if item.get("plan")]
    if not rows and not plans:
        st.info("暂无任务记录。")
        return
    if plans:
        with st.expander("最近的多步骤任务"):
            show_table(("任务", "步骤", "任务状态"), (
                (item["operation_id"][-8:], len(item["plan"]["tasks"]),
                 bundle_progress(journal, item["operation_id"], len(item["plan"]["tasks"]))[0])
                for item in reversed(plans)
            ))
    if not rows:
        st.caption("尚无单步骤执行回执。")
        return
    ui.show_records(rows[-30:])
    by_id = {row["id"]: row for row in reversed(rows[-30:])}
    oid = st.selectbox("查看任务", by_id, format_func=lambda key: by_id[key]["plan"]["title"] + " · " + key[-8:])
    row = by_id[oid]
    if row["plan"].get("bundle_sha256"):
        bundle = oid.rsplit("-", 1)[0]
        saved = next((item for item in plans if item["operation_id"] == bundle), None)
        if saved:
            overall, steps = bundle_progress(journal, bundle, len(saved["plan"]["tasks"]))
            st.caption("多步骤任务状态：" + overall)
            show_table(("步骤", "实际状态"), ((step["index"], step["status"]) for step in steps))
    display_row(row, ui.Controller(client, journal))


def main():
    st.set_page_config(page_title="MedShield Agent", page_icon=str(ui.ASSETS / "logo.svg"), layout="wide")
    style = "\n".join((ui.ASSETS / filename).read_text(encoding="utf-8") for filename in ("theme.css", "v3.css"))
    st.html("<style>" + style + "</style>")
    try:
        cfg, client, journal = ui.resources(os.environ["MEDSHIELD_FRONTEND_CONFIG"])
        profile = load_profile(os.environ["MEDSHIELD_V2_PROFILE"], os.environ["MEDSHIELD_V2_PROFILE_PIN"])
    except Exception:
        render_failure("受信配置未加载。请使用专用启动脚本检查本机配置。")
        return
    st.session_state.setdefault("approved_artifacts", {})
    st.session_state.setdefault("chat", "v3-" + secrets.token_hex(8))
    if "connection" not in st.session_state:
        ui.check_connection(client)
    pages = [
        st.Page(lambda: task_page(cfg, client, journal, profile), title="智能任务", default=True),
        st.Page(lambda: record_page(cfg, client, journal), title="任务与隐私记录", url_path="records"),
        st.Page(lambda: capabilities(client), title="计算能力", url_path="compute"),
    ]
    current = st.navigation(pages, position="hidden")
    with st.container(key="v3_header"):
        brand, *links, status = st.columns([2, 1, 1.6, 1, 1.3], vertical_alignment="center")
        with brand:
            st.html('<div class="v3-brand"><span class="v3-mark" aria-hidden="true">+</span><strong>MedShield Agent</strong></div>')
        for column, page in zip(links, pages):
            with column:
                st.page_link(page)
        with status:
            online = st.session_state["connection"] == "ONLINE"
            st.html('<span class="v3-connection' + (' ok' if online else '') + '">' +
                    ('● 可信服务已连接' if online else '○ 可信服务未连接') + '</span>')
    st.html('<div class="v3-nav"></div>')
    if st.session_state["connection"] != "ONLINE":
        st.warning("可信服务连接检查未通过。计划提交已暂停，历史记录仍可查看。")
        connection(client, "capabilities")
    try:
        current.run()
    except ui.ClientError as error:
        ui.error_box(error)
    except Exception:
        render_failure("当前页面或操作未完成。请保留原任务编号并检查本机诊断日志。系统不会自动重发。")


if __name__ == "__main__":
    main()
