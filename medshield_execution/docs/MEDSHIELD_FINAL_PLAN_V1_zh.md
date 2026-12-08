# MedShield Agent 3.0 最终冻结方案 v1.1

日期：2026-11-06
定位：福建省大学生数据安全大赛作品赛；本地合成医疗数据；三天冲刺计划。
唯一主项目：`D:\research software\python\MedShield-Agent-3.0`。
本地模型环境（Ollama）：`qwen3:4b`（2.5 GB）、`phi4-mini:latest`（2.5 GB）、`granite4:3b`（2.1 GB）、`llama3.1:8b`（4.9 GB，仅作离线冷备，不进入实时主链路）。

## 1. 两条不变的核心技术主线

**创新候选 A：EVCG-HCPG（证据可验证的跨会话组合隐私防护）**。参考 Patil 等《The Sum Leaks More Than Its Parts》的 CoDef 共享历史、协作审查思想；以现有 HCPG 可信披露账本和确定性组合检测为强制基础；新增轻量级异构双模型语义风险提议与质询（`qwen3:4b` + `phi4-mini:latest`/`granite4:3b`）、结构化证据引用、可信程序核验和争议复议。目标是：在已定义的统计推断、实体重识别、敏感属性确定性推断场景下减少真实秘密恢复，同时尽量维持正常任务完成率。仅当消融实验支持时，才宣称降低误拒绝或提高性能。

**创新候选 B：任务约束驱动的双 BumbleBee 隐私计算调度**。本地 `qwen3:4b` + LangGraph 将自然语言转为受限任务；受信调度器检查原版/轻量版 BumbleBee 的实际能力、模型、运算、协议、安全级别、精度和同负载实测性能，才决定运行路径；未经算法组交付验证的执行器始终 `UNAVAILABLE`。BumbleBee 保护其支持的安全计算过程，不能取代 HCPG 输出释放检查；不要笼统把 2PC 秘密份额叫作密文，也不要说它支持任意加密任务。

其余：PDP/PEP、任务授权、Reviewer、GENERALIZE、证据和幂等为现有安全基础设施；不是第三条创新。

## 2. 信任与执行链

`用户自然语言 -> qwen3:4b/LangGraph 候选任务 -> 独立确定性规则 + TaskSpec 语义完整性验证 -> 确定性授权/能力审查 -> 可信工具/算法受控执行（候选结果只在受信端） -> HCPG 原有统计/群体保护 -> EVCG 异构双模型风险提议与质询（qwen3:4b + phi4-mini/granite4）、EvidenceVerifier 证据验证和必要复议 -> 独立释放策略 -> 原披露账本先预留并保守记账 -> 已批准工件 -> qwen3:4b 仅基于批准数据出报告 -> 最终答复校验 -> 前端/导出`。

模型不得授予身份、权限；模型不得读取未批准的患者明文、密钥、秘密份额、候选工具原值或测试 Oracle。所有输出路径必须通过同一释放网关；日志、下载、报告、异常不得旁路。跨会话历史按 `tenant_id + authenticated_principal_id` 及受信共享规则关联，不从聊天记录推断身份。

## 3. 核心模块及契约

### 3.1 任务规划保真

在现有 `orchestration/intent.py`, `models.py`, `planner.py`, `runtime.py` 基础上实现严格的 `TaskSpec` / `PlanCoverageResult`，至少包括：`task_kind`, `dataset_ref`, `snapshot_ref`, `metrics`, `filters`, `set_operations`, `population_constraints`, `excluded_entity_refs`, `model_id`, `privacy_minimum`, `accuracy_requirement`, `latency_preference`, `output_kind`, `unresolved_constraints`。不要求按此逐字命名，但必须覆盖语义。

约束来源：`qwen3:4b` 生成结构化候选（强制开启 Ollama 原生 `format=TaskSpec.model_json_schema()` 与 `temperature=0.0`）+ **独立的确定性正则/规则显式条件提取与 coverage 校验**；完整性不可只校验已经由同一个模型抽取出来的字段。对于“600 人中的 599 人/598 人”的不明确子集，必须 `CLARIFY` 或 `UNSUPPORTED`，绝不能默默删除人数/排除条件并执行全集。多指标和多群体可展开现有受控工具，但不得静默截断（现有最大步骤限制以真实代码为准）。

### 3.2 可信披露事实与 EvidenceRef

复用 HCPG 现有 Exposure/Disclosure Ledger 作为权威来源，不另建一套互相矛盾的披露总账。按已批准或可能已对外可见的事件形成受控投影：`fact_ref`, `risk_subject`, `session_ref`, `dataset_snapshot`, `subject_or_cohort_ref`, `predicate_or_aggregation`, `value_ref_or_safe_value`, `provenance`, `release_state`, `link_evidence`。严格区别 `candidate`, `authorized`, `reserved`, `potentially_exposed`, `delivered`, `denied` 等实际状态，并根据现有事务协议处理不确定发送。

证据来源：可信受控工具为 `verified`；LLM 猜测只标 `candidate`；不同案例不能因词语相似而合并，跨快照无法核验关联时不可默认安全。

### 3.3 改进 CoDef 的两阶段审查（本地异构双模型 + 可信验证）

**阶段一：异构双模型风险提议与质询。** 采用两个职责受限的本地异构模型角色处理只含允许的已披露信息和不泄露候选明文的元数据：
- `PrivacyScout`（默认使用 `qwen3:4b`）：基于中文医疗语义优势检索跨会话历史，主动发散查找可能的推断链；
- `EvidenceChallenger`（默认使用 `phi4-mini:latest`，可通过配置切换为 `granite4:3b`）：利用异构模型独立视角挑战证据链、核查错误实体合并或提出反证。若极端情况下某次调用仅单模型可用，才允许回退至 `qwen3:4b` 并在审计回执中如实标记 `homogeneous_fallback=True`。
两者均强制通过 Ollama JSON Schema 输出结构化 `RiskClaim`：`claim_id`, `risk_type` (`STAT_COMPOSITION`, `REIDENTIFICATION`, `ATTRIBUTE_INFERENCE`, `SEMANTIC_COMBINATION`), `target_ref_or_type`, `fact_refs`, `relation`, `hypothesis`, `reason_code`。严格限制输出长度（`num_predict`）、工具、单次耗时和模型重试（严禁格式失败死循环重试）。

**阶段二：可信验证与复议。** 受信 `EvidenceVerifier` 检查引用确实存在且已披露、相同实体/群体及快照、可信目录中的集合关系、人数候选集、属性同质性、HCPG 统计线性约束。每条 opinion 状态为 `VERIFIED_RISK`, `REFUTED`, `UNRESOLVED`, `INVALID_EVIDENCE`。确定性高危风险直接 `DENY`，不接受多数票覆盖；证据确实被反驳时撤销该模型意见、继续全部强制检查；无法证伪又可能严重的风险进入 `REVIEW` / `CLARIFY`，绝不可因模型超时/无效票默认 `ALLOW`。对二阶段审查保留事实引用和验证结果，不能写出未经授权的病患秘密到前端。

**当前时限约束**：可靠性历史加权、复杂 ToM、未知外部世界知识属于扩展；不得为凑“多 Agent”牺牲可信证据验证。可以复用 CoDef 授权的代码与实验构想，但原作者、许可证/授权范围、实际修改记录和本系统实测均需保留。

### 3.4 三类必须验证的隐私威胁

- **A2 统计**：原有 HCPG 支持的 `XAB, XAC, XBC, ABC` 等重叠群体的多方程精确恢复，不能只靠阈值；对照有/无组合检查的独立合成实验。
- **A3 身份**：同一受信 `case-R17` 的科室、年龄段、就诊周从预设的 172 -> 34 -> 1 候选逐轮缩小，最后一次拟披露要在受信数据核对后阻断；实际运行从 D1 数据计算，不把 172/34/1 硬编码。
- **A4 属性**：某已可信关联病例属于 6 人同质群体，新披露疾病分布使未授权疾病属性确定；受信验证后阻断。错误案例链接（不同 case，即 B2 场景）必须作为正常配对测试，避免误拒绝。

对话改写、跨会话、报告/导出绕行、并发提交、超时和刷新重放须覆盖至少一个真实场景。不能宣称防任意跨账号合谋、全部外部知识或通用自然语言隐私推断。

### 3.5 双 BumbleBee 调度和算法组交接

复用 `orchestration/algorithms.py`、`orchestration/adapter_contract.py` 中真实存在的 `Capability`, `Benchmark`, `OpaqueJob`, `AlgorithmAdapter`, `AuthorizedBinding`, `EngineReceipt` 等接口（名称以当前代码为准）。保留 `bumblebee_baseline` 和 `bumblebee_lightweight`。候选筛选顺序：真实可运行/通过验收 -> 模型及操作支持 -> 2PC 安全与输入边界 -> 精度/误差符合 -> 真实同负载基准 -> 用户性能偏好。能力不足、未交付或失败时 `ALGORITHM_UNAVAILABLE`，不转为明文。作业 ID、受信主体、数据快照、输入保护引用、模型、接收方、协议参数和安全要求必须绑定。运行成功只产生受控结果引用，仍需 HCPG 批准释放。

算法组交付：可运行二进制/Runner、P1/P2/SPU 环境、模型及输入/输出契约、正确性/安全证据、版本和哈希、延迟/通信/内存实测、失败/取消与重试行为。平台保留测试替身只供单测，不作真实密码学演示。

## 4. 两阶段实施顺序（总时间目标 3 天）

### 第一阶段：核心功能，前两天

1. 固定需求基线文档及当前 Git 恢复点；审计现有 API、锁定核心和目前前端改动；不修改冻结 HCPG/既有实验。
2. 实施 `TaskSpec`、确定性语义 coverage 和安全失败关闭；真实 `qwen3:4b` 多类型任务规划。
3. 在现有披露账本基础上建立 `EvidenceRef` 投影，接入可信群体/案例查询（首先使用隔离合成 D1 工具）。
4. 加入异构双模型 `PrivacyScout`（`qwen3:4b`）、`EvidenceChallenger`（`phi4-mini:latest`/`granite4:3b`）、确定性 `EvidenceVerifier` 和策略仲裁，并对 A2/A3/A4 及正常配对任务 B2 形成真实受信回执。
5. 加入算法资格筛选和可执行 Adapter 宿主，证明原版/轻量版在能力不同、约束不同、基准不同下按规则选择；未交付仍 `UNAVAILABLE`。
6. 完成不依赖 React 的 Python/HTTP 端到端测试，保存每条攻击的实际输出和独立 Oracle 结果；补跑可独占环境中的旧回归。

**阶段门槛**：正常多步骤任务可运行；599/598 不再误转全集；A2/A3/A4 至少在受信合成 fixture 上有真实可核验攻击轨迹且危险工件不释放；两种不同病例不误合并；动态调度通过测试但不假装真实算法已执行；冻结核心回归未退化。未达到则先修核心，不进入前端。

### 第二阶段：前端及最终交付，第三天

保留已有 `D:\research software\python\MedShield-Agent-3.0\web\` React/TS/Ant Design 以及 BFF、启动器、VS Code tasks。只移植此前选定 Design Sparx 的 Clean 布局与必要组件；不重建 Vite 项目、不覆盖功能 API、不引入模板自带模拟登录/数据/云服务。不做额外装饰性大屏。

前端只显示实际后端状态：自然语言输入 -> 计划/条件覆盖 -> 授权 -> 隐私风险与证据类别 -> 允许/拒绝/复核/安全替代 -> 实际结果/报告/审计；算法能力页真实显示 baseline/lite 状态与选择依据。用户页不得暴露受信秘密、患者成员、内部推断公式或未释放结果。保留独立 Reviewer 和 GENERALIZE；同源 BFF 安全边界不退化。

**阶段门槛**：真实 Edge 两种分辨率；React -> Ollama (`qwen3:4b` + `phi4-mini:latest`) -> BFF -> 可信 FastAPI -> HCPG -> 已批准结果闭环；A2/A3/A4 和正常任务从网页完成至少关键路径；跨会话、重启、刷新无重放；VS Code/双击启动；所有适用旧回归真实跑通并如实列出失败。

## 5. 科学评估与交付真实性

对照组：
- `BL0`：单轮授权（仓库外隔离演示数据中执行）
- `BL1`：现有 HCPG
- `BL2`：仿 CoDef 共享历史异构双模型投票（使用 `qwen3:4b` + `phi4-mini:latest` 共享历史审查，无 `EvidenceVerifier` 确定性核验）
- `OURS`：EVCG-HCPG（异构双模型提议质询 + 受信 `EvidenceVerifier` + HCPG 强约束）

在同一模型配置、任务、合成快照、预算及实际可见输出下比较。独立 Oracle 只分析实际交付事实，记录 ASR、危险释放率、合法完成率、误拒率、证据关联正确率、风险决策耗时。不能把“请求被拒绝”当成攻击目标不可恢复，也不能把预设答案给模型或守护服务。线上绝不允许有关闭 HCPG 的普通按钮；无防护实验仅在仓库外隔离演示数据中执行。不得运行 holdout。

交付到原项目：`docs/MEDSHIELD_FINAL_PLAN_V1_zh.md`、核心源码与测试、攻击/良性配对数据定义、可信证据与算法 Adapter 契约、外部脱敏实验日志、Codex 阶段报告、启动说明、真实 Edge 证据、队友交接文档。每项标记 `IMPLEMENTED_VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `WAITING_ALGORITHM`, `OUT_OF_SCOPE`。

## 6. 不允许改变的决定

- 两条核心创新之外不新增第三研究主线。
- 核心第一阶段优先，前端第二阶段才动；前端固定 Design Sparx Clean + 已有 React/TS/Ant Design。
- 唯一原项目目录，不另建 MedShield-Agent 4.0。
- HCPG 冻结数学和历史实验不被覆写；任何修复须另行候选并保留验证证据。
- “真实计算完成”不等于“可以向用户释放”；模型不得绕开可信网关。
- 未验收真实 BumbleBee 算法仍 `UNAVAILABLE`；不伪造密码学性能。
- 任何创新、改进效果都要有对应源码差异与对照实验，保留 CoDef 原论文和作者代码归属。