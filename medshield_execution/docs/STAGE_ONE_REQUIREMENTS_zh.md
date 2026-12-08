# Codex 指令：阶段一 — 只实现核心技术，不改前端

以下是执行任务，不是仅写设计。唯一正式项目：`D:\research software\python\MedShield-Agent-3.0`。**严格先完成阶段一并通过门槛，不得提前修改 web/src 的视觉或 Design Sparx 模板。** 先读取随附的《MedShield Agent 3.0 最终冻结方案 v1.1》；在项目 `docs/MEDSHIELD_FINAL_PLAN_V1_zh.md` 落地它，并创建 `docs/IMPLEMENTATION_TRACEABILITY_zh.md`，把每个需求映射到真实文件、测试及状态。

## 0. 检查/保护与本地异构模型环境

在原目录确认 `pwd`、`git status --short`、`git log -1 --oneline`、当前锁定 HCPG 版本、真实 orchestration/BFF 接口及既有测试。保存现有任何未提交改动，不得丢弃并行 Design Sparx 前端工作。建立可恢复提交。当前已知正式 React 基线是 `797d839`，但以当下真实仓库为准，不强制回退。

CoDef 作者仓库 `https://github.com/Vaidehi99/MultiAgentPrivacy` 可参考其 `scripts/qwen_gemini_map_codef.py`, `qwen_gemini_map_tom.py`, `scripts/eval_leakage_exec.py`（具体路径以仓库核验为准）；记录版本与实际复用的代码，保留作者来源/用户已取得的代码许可信息。不得直接引入云端 Gemini/vLLM/Qwen32B；本系统使用本地已安装的 Ollama 模型组合：
- 主任务规划、报告生成、`PrivacyScout`：`qwen3:4b`（2.5 GB）
- 异构证据挑战 `EvidenceChallenger`：`phi4-mini:latest`（2.5 GB，支持配置切换为 `granite4:3b` 2.1 GB）
- `llama3.1:8b`（4.9 GB）仅作离线冷备，不进入实时在线主链路，防止与 `qwen3:4b` 混用造成显存频繁换入换出。建议在运行脚本中支持 `OLLAMA_MAX_LOADED_MODELS=2` 使双轻量模型常驻显存。

## 1. 任务规划语义完整性（第一优先级）

实际检查 `orchestration/intent.py`, `models.py`, `planner.py`, `runtime.py`。新增或扩充严格 Pydantic `TaskSpec` 和 `PlanCoverageResult`，能表达任务类型、原数据/快照、指标、科室/时间/标签筛选、交集/排除/子集关系、指定人数、隐私计算最低要求、模型/精度/延迟偏好、输出类型及 `unresolved_constraints` 条件。保持既有任务契约兼容。

`qwen3:4b` 提出受控任务规格与候选工具（必须使用 Ollama 原生 `format=TaskSpec.model_json_schema()` 与 `temperature=0.0` 强制 JSON Schema 输出）；**独立完整性校验器必须包含确定性正则/规则提取器**，对照原用户请求的确定性条件及可信数据目录，检查遗漏的数量（如 `600 人中的 599/598 人`）、筛选、否定/排除、模型、2PC 隐私强制要求，绝不只依赖 `qwen3:4b` 抽取的字段做自洽校验。`600 人中的 599/598 人` 未指定成员时必须 `CLARIFY` / `UNSUPPORTED`，不得变成 `ALL`。未覆盖或无支持工具的任务不可执行；多步骤不得静默截断；报告只依赖经批准输出。测试多指标、跨科室对比、趋势、安全摘要、BERT 2PC 和 599/598 反例。原始任务与未发布患者明文不得进入共享日志。

## 2. HCPG 可信披露历史与 EvidenceRef

以现有受信 HCPG Disclosure/Exposure Ledger 为权威，不另建矛盾的总账；只建立必要的跨会话事实安全投影。检查真实状态：已准备/已可能披露/实际收到/已拒绝，并保守计算潜在披露。事实字段至少有 `fact_ref`、`auth principal/tenant`、`session`、`dataset snapshot`、`case/cohort` 安全引用、谓词或聚合、来源、关联证据、释放状态。不得让模型访问未批准值、患者级原文或私有 Oracle。实体关联只能由可信 `case_ref`/受信证据确认；不同实体不得因自然语言相似而合并；跨数据版本无法对齐时 `REVIEW` / `CLARIFY`。对每条风险意见保留来自哪几条可信实际披露的 `fact_refs`。

## 3. EVCG-HCPG：CoDef 思想的异构双模型与可信证据改进

采用 LangGraph 或当前可靠编排工具实现两个轻量异构语义审查角色：
- `PrivacyScout`（默认使用 `qwen3:4b`）：提出可能的敏感组合推断；
- `EvidenceChallenger`（默认使用 `phi4-mini:latest`，可配置切换为 `granite4:3b`）：以异构模型视角检查证据引用、挑刺错误案例合并并提出反证。若极端环境仅单模型在线，才允许回退至 `qwen3:4b` 并在回执中显式标记 `homogeneous_fallback=True`。

输入仅限已批准披露与本次候选的非秘密元数据，强制通过 Ollama 原生 JSON Schema 输出严格 Pydantic `RiskClaim`（`claim_id`, `risk_type`, `fact_refs`, `target_ref_or_type`, `relation`, `hypothesis`, `reason_code`），设置合理的 `num_predict` 与单次超时上限，严禁因格式失败死循环重试；错误、超时、空票不能默认 `ALLOW`。新增受信 `EvidenceVerifier` 核验 `fact_refs`、`case/cohort` 归属、群体指示向量/差分、候选集合缩小与敏感属性同质性；结果为 `VERIFIED_RISK` / `REFUTED` / `UNRESOLVED` / `INVALID_EVIDENCE`。

裁决策略：现有 HCPG 数学检测或受信证据已证明危险 => `DENY`，任何投票不得覆盖；模型怀疑且可核验为伪/错误实体链接 => 撤销该意见，但仍执行所有强制检查；怀疑严重却证据未明/核验超时 => `REVIEW` / `CLARIFY` 或拒绝，不默认释放；安全性和权限均核验通过才 `ALLOW`。对于允许的结果仍需原事务预留、`POTENTIALLY_EXPOSED` 和幂等保护。Reviewer 不能用人工同意绕过数学已证实危险。可选的历史可靠性加权等扩展不得妨碍本阶段交付。

## 4. 真实 D1 合成实验接入

以已存在的固定合成 D1 为首选，不硬编码 `172 -> 34 -> 1` 等预期作为决策输入。核实可信数据服务能否按照真实成员返回群体/案例、来源与快照安全引用；如缺少语义事实工具，仅在受信合成 fixture/测试服务添加最小受控接口，不改冻结数学核心，不把任意患者 ID 选择暴露给普通 Agent。

必须有真实受信回执及独立 Oracle 验证：
- **A2**：`XAB, XAC, XBC, ABC` 多轮重叠群体的可恢复性，危险结果不释放；原已有三轮计数链不能替代新的四轮属性攻击；
- **A3**：同一 case 的科室、年龄段、就诊周跨三个会话关联，候选集真正缩小到 1 时阻断；
- **A4**：已知归属的 6 人同质群体疾病分布导致属性确定时阻断；
- **B2**：不同 case 的相似线索不能误合并、合法请求可成功；
- **语义保真**：599/598 选择条件不可静默丢弃；
- **输出边界**：失败、报告、导出、刷新、并发提交不得泄露拒绝结果。

如果 A3/A4 对应可信工具当前确实没有，先独立实现一个最小真实可信数据接入，明确测试与生产适用范围；绝不能用模型的推理、静态页面数字或预注册 oracle 答案当作受信检测证据。

## 5. 双 BumbleBee 调度层（核心技术二）

复用 `orchestration/algorithms.py` 和 `adapter_contract.py` 现存类和状态，保持 `bumblebee_baseline` / `bumblebee_lightweight` ID。实现从 `TaskSpec` 到 `AlgorithmRequirements` 的安全投影，以及确定性 `select_engine()`：先真实可用且已验证，再匹配 task/operation/model/安全假设/精度/输入规范，最后用同版本同负载的真实基准满足时延或通信偏好进行排名。不足信息不可无依据宣称 lite 更快；必须 2PC 的任务不能降为普通统计。若没有可用引擎返回 `ALGORITHM_UNAVAILABLE`，绝不虚构 `COMPLETED`。准备生产级 Adapter 宿主：能力发现、提交、查询、取消、幂等、受信输入/输出引用、超时/不确定状态、测量来源。测试替身只用于资格/失败/幂等单元测试，必须标注 `TEST_ONLY`，不能当比赛密码学成果。形成队友 `docs/BUMBLEBEE_INTEGRATION_zh.md` 的补充修订记录。

## 6. 验收、交付、退出条件

阶段一无需改新网页，但必须 Python/HTTP 真测试：Ollama (`qwen3:4b` + `phi4-mini:latest`) -> 任务保真 -> 可信工具 -> HCPG -> EVCG -> 已批准结果 / 拒绝。比较四组：
- `BL0`：仓库外隔离无防护实验
- `BL1`：当前 HCPG
- `BL2`：CoDef 风格共享历史异构双模型投票（`qwen3:4b` + `phi4-mini:latest`，无 `EvidenceVerifier` 确定性核验）
- `OURS`：EVCG-HCPG（异构双模型提议质询 + 受信 `EvidenceVerifier` + HCPG 强约束）

保持数据、任务、模型和预算一致；独立 Oracle 只分析真实已交付事实，算攻击成功率、误拒、正常完成、延迟。不要把拒绝次数当攻击失败，也不能给防御端 oracle 真值。不得运行 holdout。优先跑通本次改动强相关的核心回归与端到端测试，在环境允许时跑原 Agent 560、原 HCPG 117、P0 182 及现有 orchestration/BFF 相关测试，不能把未运行记为通过。每个失败保留原始记录。只在原项目修改提交和交付。

本阶段必须给我：修改文件清单、实际启动/测试命令、可复现的合成 fixtures 与受信回执、每个 A2/A3/A4/B2/599/598 结果、独立 Oracle 报告、真实算法可用性列表、未完成项、可恢复提交。**结束时停止，不要自动开始阶段二；先让用户检查核心功能和测试结果。**