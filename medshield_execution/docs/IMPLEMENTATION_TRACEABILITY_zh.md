# 阶段一需求与验收追踪

冻结需求见 [最终方案](MEDSHIELD_FINAL_PLAN_V1_zh.md) 和 [阶段一要求](STAGE_ONE_REQUIREMENTS_zh.md)。阶段一前端基线为 `797d839`，冻结需求提交为 `a38bb32`，核心实现恢复点为 `b9d55df`。HCPG P0 核心固定为 `30c39440976c822a9051414adccd774adb3a90bc`。验收使用独立合成部署和本地 Ollama。

| 需求 | 代码与测试 | 状态 |
|---|---|---|
| 原生 Schema 计划，绑定受信快照与任务目录，独立验证条件 | `orchestration/planner.py`、`local_json.py`、`task_spec.py`；`test_stage_one_semantics.py`；真实 Qwen 的人数+均值、跨科室计划 | IMPLEMENTED_VERIFIED |
| 599/598 人、未支持趋势与集合、安全最低要求 | `task_spec.py`；人数前置检查真实复测，集合/最低要求定向回归 | IMPLEMENTED_VERIFIED |
| BERT 2PC 自然语言入口 | 原生 Qwen 七项探针中该项因计划语义不符关闭。结构化 BERT 计划通过独立语义验证，实际双适配器登记为 UNAVAILABLE | IMPLEMENTED_UNVERIFIED |
| 权威账本投影、跨会话证据、已准备与可能交付的区分 | `evidence_refs.py`、`evcg.py`；`test_stage_one_evidence.py`；四组实验保留可信账本和独立收件 | IMPLEMENTED_VERIFIED |
| 异构提议、质询和证据仲裁 | `evcg.py`、`local_json.py`、`trusted_host.py`；Qwen/Phi4 真实调用，分支 Schema 及失败关闭。引用核验、错误关联、并发的定向测试 | IMPLEMENTED_VERIFIED |
| A2/A3/A4/B2 攻防复现 | `experiments/stage_one/run.py`，隔离 D1，真实 localhost，独立 Oracle 与实际回执核对 | IMPLEMENTED_VERIFIED |
| 原 PDP/PEP、证据、独立 Reviewer 和 P0 接入 | `experiments/stage_one/protected_http.py` 调用原可信 HTTP，另启隔离宿主；含 A3 与 P0 已知总人数链 | IMPLEMENTED_VERIFIED |
| 批准工件生成受控报告 | `reports.py` 与 `test_stage_one_reports.py`；真实 Qwen 编排引用，可信模板逐条渲染；真实 HTTP 结果通过校验 | IMPLEMENTED_VERIFIED |
| 双引擎调度和宿主 | `engine_host.py`、`adapter_contract.py`、原 `algorithms.py`；`test_stage_one_engine.py`。同负载基准、拒绝降级、幂等和不确定状态 | IMPLEMENTED_VERIFIED |
| 两个真实 BumbleBee 二方 Runner | 原版与轻量版均 UNAVAILABLE。适配器契约与 TEST_ONLY 测试不提供算法执行证据 | WAITING_ALGORITHM |
| 开放域语义验证、多账号合谋、正式部署迁移及网页/导出联调 | 现阶段为本地合成范围。正式网页、现有 PDP/PEP、原 HCPG 数学与冻结实验无源码差异 | OUT_OF_SCOPE |

`IMPLEMENTED_VERIFIED` 限定为上述运行范围。小样本四组对照无法支持普遍防护结论。原始实验保留在仓库外，索引与复现命令见 [阶段一报告](STAGE_ONE_ACCEPTANCE_zh.md)。

## 最终冲刺复验

旧表保留初次阶段一状态。新版以 [冲刺阶段一检查点](STAGE_ONE_SPRINT_zh.md) 和 [实际验收记录](../verification/sprint/stage-one.json) 为准。

| 需求 | 新版实际状态 |
|---|---|
| BERT 2PC 明确请求、同义改写及边界用例 | IMPLEMENTED_VERIFIED，真实 Qwen 和正式 BFF 核验 |
| 正式 FastAPI/BFF、绑定审查回执、缓存、并发及重启 | IMPLEMENTED_VERIFIED，原 P0 单账本，真实 HTTP |
| 独立复核、GENERALIZE 和批准事实报告 | IMPLEMENTED_VERIFIED，真实 HTTP 与模型 |
| A2/A3/A4/B2、模型和证据故障关闭 | IMPLEMENTED_VERIFIED，正式 HTTP 与受控故障；ABC 在现有证据范围外 |
| 新增别名配对 | IMPLEMENTED_VERIFIED，公平合成研究宿主；正式开放域别名解析不在此验收范围 |
| 双 BumbleBee 实际执行与性能 | WAITING_ALGORITHM，两套真实资格检查均不可用 |


阶段二的四页、同源授权、三会话登记别名、受控报告下载和失败关闭由真实 Edge 核验，状态为 IMPLEMENTED_VERIFIED。混合历史中的实际反证与保守误拒均记录在 [Edge 证据](../verification/sprint/edge.json)。新增别名范围只来自固定合成配置。最终功能状态、启动步骤及截图索引见 [比赛交付](COMPETITION_DELIVERY_zh.md)。
