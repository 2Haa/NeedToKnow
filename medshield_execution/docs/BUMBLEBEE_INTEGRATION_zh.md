# BumbleBee 算法接入

2026-11-10 补充：下文是3988507交接时的接入规范。本轮已新增真实VMware传输、持久Adapter、可信患者输入端和共享演示，详见 `PATIENT_DEMO_MANUAL_zh.md`、`PATIENT_MODEL_CARD_zh.md` 与本轮原始验收。默认生产registry仍为UNAVAILABLE：新措辞分类未过门槛，独立两方部署和完整风险语义资格未完成；不能因为演示计算成功而修改这些资格条件。

算法组交付 BumbleBee 原版与轻量化版的执行器、Adapter、正确性与安全证据以及可复现实测。网页、Qwen/LangGraph、PDP/PEP、Reviewer、GENERALIZE 和 HCPG 由 MedShield Agent 提供。两个执行器当前的能力是 `UNAVAILABLE`。

| 位置 | 用途 |
| --- | --- |
| `orchestration/algorithms.py` | `Capability`、`Benchmark`、`OpaqueJob`、`AlgorithmAdapter`、登记和筛选。沿用 `bumblebee_baseline` 与 `bumblebee_lightweight` |
| `orchestration/adapter_contract.py` | 可信宿主的任务与身份绑定、执行器状态、测量与结果句柄 |
| `orchestration/runtime.py` | 用户确认、受信 HTTP、幂等任务和步骤回执。二方任务当前仅做筛选 |
| `web/presentation.py` | 浏览器允许看到的能力字段，从真实 Adapter 的 `capability()` 读取 |
| `medshield3/` 与外部 HCPG | 受信授权、证据、审查及结果释放 |

## Adapter 与 C++ 进程

1. 在两种 Adapter 中实现 `capability()`、`submit(OpaqueJob)`、`status(run_id)` 和 `cancel(run_id)`。字典形式的运行回执通过 `EngineReceipt.model_validate()` 验证。保持能力 ID 不变，单独记录编译版本、模型版本、二进制 SHA-256 与实验条件。
2. 用宿主固定的绝对程序路径和预审参数启动 C++ 执行器，Python 使用参数数组，关闭 shell 解释。建议用长度受限的 UTF-8 JSON Lines 传输控制消息，按作业 ID 对应一个响应。字段白名单见下表。原始协议输出和诊断保存在受控目录。
3. 输入句柄由可信侧生成并绑定作业。跨服务传输前验证权限、有效期、数据快照、任务摘要和主体。计算方只按威胁模型领取各自的份额或密文。明文、密钥、另一方份额和私有授权证据留在各自边界内。
4. 完成时返回不透明输出句柄。可信结果验证器核对作业、算法及模型版本、输出契约、正确性证据和释放策略。通过适用的 HCPG 与结果释放检查后才生成网页可读工件。计算器报告 `COMPLETED` 不提供释放授权。

| 层 | 数据 |
| --- | --- |
| 宿主私有 `AuthorizedBinding` | `job_id`、认证主体、任务目的、`algorithm_id`、快照、负载摘要、最低安全级别、`OpaqueJob` |
| 计算器请求 | 操作类型、`job_id`、受控模型、输入句柄、已绑定的参数。进程边界之外只传该方所需的句柄与元数据 |
| 计算器响应 `EngineReceipt` | 作业 ID、算法与版本、状态、输出和诊断句柄、真实测量 |
| 可信回执 | 经验证的任务及结果绑定、正确性证据、最终释放决策、批准工件 |

状态为 `UNAVAILABLE`、`READY`、`RUNNING`、`COMPLETED`、`FAILED`、`CANCELLED` 或 `EXECUTION_UNCERTAIN`。提交先持久绑定作业 ID 和任务摘要，再分派执行。请求超时或 IPC 中断时查原作业，复用同一幂等 ID。取消须由执行器确认，尚未确认时保留不确定状态。对超时、异常输出、版本不匹配、进程退出、取消和重启保留诊断引用。

## 能力与调度

`Capability` 登记运行及验证状态、任务类型、操作、模型、输入输出格式、威胁模型、安全边界、参数和可证明的最大绝对误差。现有 `schedule()` 比较任务与算法条件，并要求基准版本和负载摘要一致。候选路径只代表资格筛选。正式接入时由可信宿主核验授权与风险回执后才允许执行。默认运行时仍保留未接入路径，适配器登记后网页可直接显示能力元数据。真实执行尚需实现可信作业分发、份额传递和结果释放三项对接。

`Benchmark` 必须包含算法版本、负载摘要、证据 SHA-256、P95 毫秒、峰值内存字节、通信字节。证据记录冷启动与预热次数、样本数、模型、CPU/GPU、线程、参与方、网络、数值误差和测量工具。通信量来自各方字节计数并说明去重口径，内存来自进程或隔离容器实测。单作业的 `ExecutionMeasurement` 使用同样的来源规范。由真实性、任务支持、安全参数、精度和授权先筛选，随后用同负载实测与用户偏好排名。需要二方计算时保持原安全要求。

## 验证顺序

- 可复现的最小合成份额向量。环模数 257，两方为 `[200,17,255]` 和 `[63,250,13]`，逐项相加取模得到 `[6,10,11]`，与 `[2,-1,3]` 点积取模为 35。这只是检查环与份额边界的参考值。见 `orchestration/tests/test_adapter_contract.py`。
- 各算法使用自己的真实 BERT 或支持模型验证向量，比对参考输出，报告每种误差界和失败输入。
- 验证伪造、过期、跨主体及跨快照句柄失败，验证候选筛选不会直接启动执行。
- 验证断线、重复提交、取消和恢复，同一作业不会重复计算或释放。
- 验证达到执行完成的结果仍需可信核验和授权，记录获批及阻断两类真实 HTTP 流程。
- 分别运行已有 Agent、HCPG 和网页回归，并提交真实测量证据。

算法组在 Adapter、C++ 包装和相关测试范围内开发。可信策略、隐私数学核心、旧实验协议和保留集继续使用封版版本。二方进程隔离、密钥托管和实际联调需要在收到算法交付后验收。


## 最终冲刺后的编排入口

明确模型和数据范围的 2PC 请求进入 Qwen 原生推理提案。当前可信目录要求 D1 和已登记模型。TaskSpec 独立核对输入，再生成绑定快照的 TaskPlan。默认精确，显式但尚未支持的精度、时延或筛选要求进入澄清。前端与已确认执行均经 runtime.schedule 调用 engine_host.select_engine，保留每个适配器的资格检查。缺少已验证执行器时，两条路径均为 ALGORITHM_UNAVAILABLE。

Runner 联调需交付可信绑定中的模型、作业 ID、参与方、数据快照、协议与安全参数、输入保护句柄、输出句柄。输入格式登记为 opaque_two_party_share_reference 时，必须证明它只引用该参与方可用的份额。返回 EngineReceipt 时绑定作业和版本。适配器调度器只产生候选资格。真实引擎的结果进入同一授权、审查与 HCPG 释放边界之前，不能对外展示。作业状态重启调和、实际二方传输、独立正确性向量和正式释放仍需联调验收。

当前隔离替身验证资格排序、撤权、幂等与超时终态。真实实验状态、复现与不足见 [阶段一检查点](STAGE_ONE_SPRINT_zh.md)。

## C++ 联调检查点（封版交接）

`OpaqueJob` 现有字段为 `task_id`、`plan_sha256`、`input_handle`、`trusted_gate_receipt`、`model_id`。外层 `AuthorizedBinding.job_id` 是独立执行标识。接入时由可信适配层建立 `job_id → (task_id, plan_sha256, snapshot, algorithm_version, party)` 的单向绑定，通过下述控制帧传递 `job_id`。C++ 子进程只接收已绑定的最小参数。现有 `AlgorithmAdapter.submit(OpaqueJob)` 不直接携带外层 ID。团队需在可信分派层显式传递这项绑定，不能用 `task_id` 猜测作业 ID。可信宿主私有回执由 `verify_binding` 核验，不传给计算方。

| 控制面 | 交接要求 |
| --- | --- |
| 进程 | 原版与轻量版各用固定绝对路径和二进制摘要。进程用参数数组启动，cwd 指向私有作业目录。标准输出只接受协议帧，标准错误进入私有诊断。 |
| 作业 | 建议每条 UTF-8 JSONL 消息由协议版本、动作 `submit/status/cancel`、`job_id` 和请求摘要标识。由宿主限制帧长、子进程数、等待时间及输出类型。只允许预先登记的操作和模型。 |
| 数据面 | 建议控制帧携带 `model_id`、参与方标识、协议与安全参数、该参与方的 `input_handle`。两方份额走算法组交付的受限数据通道。私有明文、密钥及另一方份额始终在其各自边界内。 |
| 回执 | 映射到 `EngineReceipt`。`job_id`、`algorithm_id`、`algorithm_version` 必须吻合；只有 `COMPLETED` 可以包含 `result_reference`。结果和诊断均为不透明引用。 |
| 测量 | `ExecutionMeasurement` 记录 `elapsed_ms`、可选峰值字节、通信字节、`measurement_reference`。`Benchmark` 还绑定工作负载摘要和证据文件 SHA-256。未测量项留空。 |
| 恢复 | 查同一作业。超时、帧校验失败、进程退出后保留 `EXECUTION_UNCERTAIN` 和原作业绑定。取消需明确回执，失败或未确认时不可重新调度。当前宿主的 `status` 读取持久状态，外部进程重启后的对账需要联调。 |
| 可信释放 | 校验输出引用、版本、输出契约与正确性证据，复核当前授权、任务证据及适用的 HCPG 判定，再由可信端产生获批工件。开放域模型输出的语义核验需单独验收。 |

上述 JSONL 是两组实现统一适配时的建议 IPC 规范。目前 BERT 流程只执行能力筛选，两个适配器均为 `UNAVAILABLE`。联调的最小数据向量及参考值见上节；生产上还需提供各算法的模型专属向量、独立参考实现输出、精度和故障记录。启动任何真实算法前，先运行契约回归。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
& $python -m pytest -q orchestration/tests/test_adapter_contract.py orchestration/tests/test_stage_one_engine.py
pnpm.cmd --dir web test
```
