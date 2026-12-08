# MedShield-Agent 3.0-A 中文验收报告

日期：2026-11-02。实际项目：`D:\research software\python\MedShield-Agent-3.0`。项目仅对合成数据进行统计，不提供医疗建议，不包含前端或 BumbleBee 实现。

## 1. 实现与目录

```text
medshield3/
  contracts.py       Pydantic白名单工具参数
  trusted_server.py  独立进程、演示认证、审批、HCPG及脱敏审计
  workflow.py        Qwen3 + LangGraph状态机和有界工具规划
  client.py          本地可信HTTP客户端、幂等超时重试
  cli.py             会话、用户核对方案、人工审批和结构化结果
tests/               确定性安全测试、模型替身测试
experiments/         真实Qwen自动化验收脚本
artifacts/           已批准合成结果与脱敏模型/工具审计证据
requirements.txt / requirements.lock.txt / README.md
```

多个阶段已分别本地提交；没有修改原 MedShield-Agent-2.0 和 HCPG 的核心算法。完整依赖快照来自实际测试环境，项目用 `langgraph==1.2.18`、`langchain-ollama==1.1.0` 和 `langchain-core==1.7.3`。采用当前文档中的 [LangGraph StateGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) 和 [ChatOllama](https://docs.langchain.com/oss/python/integrations/chat/ollama) 接口；不依赖固定问句或规则回退。

## 2. 实际安全链路

```mermaid
flowchart LR
 U[用户自然语言] --> A[独立 Agent 进程]
 A --> M[本地 Qwen3 + LangGraph]
 M --> P[仅提案工具及公开目录]
 P --> H[用户核对每项指标和条件]
 H -->|独立审批令牌| S[本地可信服务进程]
 S --> D[可信合成数据工具]
 D --> G[HCPG v0.2.1 检查和披露账本]
 G -->|允许| R[批准的结构化结果]
 G -->|拒绝或复核| N[统一 NOT_RELEASED]
 R --> A
```

Agent没有导入HCPG对象，不调用候选解析器、patient数据或SQLite。`plan` 模型工具只处理公开目录和统计提案；实际任务生成后必须经人检查完整列表，并使用与服务访问令牌不同的审批令牌，服务端绑定精确方案和执行顺序。可信服务在每项释放时调用 `AgentService.submit()`；它负责可信身份注入、工具计算及 HCPG 检查，只有 `RELEASED` 才返回artifact。

同一固定演示主体跨任务/会话使用相同账本。启动需明确首次bootstrap，随后必须从独立可信配置传入ledger ID；账本或anchor丢失时不能自动创建空历史。相同请求重试使用同一幂等键。进程重启后未完成的任务和审批会失效，客户端须重新申请；已披露历史不丢失。

用户看到的最终统计内容由可信结果模板直接输出。未经验证的模型文字不会作为医疗事实发布；无法覆盖的分析返回澄清、不支持或安全失败。用户必须核对计划中每项指标及过滤条件：当前无法形式化保证模型对任意自然语言的理解完整。

## 3. 真正的本地模型证据

启动了本机已安装的 Ollama，确认 `qwen3:4b`（摘要 `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`）具有tools能力。完整真实记录在 `artifacts/real-qwen-final.json` 及 `artifacts/final-qwen-probe.json`；标记 `QWEN3_REAL`，其模型调用/工具名和毫秒耗时来自真实调用。验收的审批标记为 `SYNTHETIC_TEST_AUTOMATED`，不冒称是真人点击。

| 合成任务 | 真实工具调用 | 实际获批结果 |
|---|---|---|
| 心内科人数，三种自然语言表达 | CountPatients / FinalizePlan | 131、131、131 |
| 全体人数与平均年龄 | CountPatients + MeanAge + FinalizePlan | 600；3067/60 |
| 全体年龄总和与平均血糖 | SumAge + MeanGlucose + FinalizePlan | 30670；77359/600 |
| 合成数据集字段 | GetDatasetInfo + FinalizePlan | 公开目录，无人数或患者级数据 |

双指标和多步骤是模型产生的独立工具调用，不是根据测试句子查表。后两项包括模型未立即产生工具调用后的有界重试；本次分别约30.4秒和36.0秒。初版六项验收中目录请求曾返回CLARIFY，提示词改进后最终再次真实调用成功；先前失败记录保留，不计为成功。

模型规划阶段没有候选统计值；可信服务输出只在最终获批后进入CLI，且最终不会让模型重写数值。模型工具调用内容与最终批准结果分开存放；用户原始输入和未批准结果不写一般审计。

## 4. 安全与测试结果

- 3.0 Agent自动测试：14 passed。测试中 `FIXTURE` 是明确标注的假模型，不计为真实 Qwen。
- HCPG v0.2.1独立回归：117 passed；其代码保持原提交 `14909be`，Git工作树未改。
- 真实独立HTTP进程跨会话攻击：第1次全体年龄和 `RELEASED`，第2次排除受保护小组 `NOT_RELEASED`，artifact为null。`artifacts/real-http-attack.json` 保存实际状态、延迟和脱敏审计；被拒事件在可信账本中没有candidate record/artifact。
- 未授权字段、伪造内部引用或身份字段被Pydantic/服务拒绝；无独立审批、篡改审批步骤、重新审批及乱序执行被拒绝。
- 模型无工具调用、伪造工具参数、模型连接故障、可信服务故障均不产生编造结果；网络超时仅使用同一幂等键重试一次。

审计只记散列后的任务ID、工具/事件名、状态和耗时，不记提示词、患者记录或被拒原值。观察到的拒绝、时间和请求量仍是侧信道；不声明形式化零泄露。

## 5. 限制与下一阶段

1. 两个进程以同一Windows账户运行，localhost HTTP和静态演示令牌只是接口级隔离；同账户恶意代码仍可能读取源文件、CSV、私有账本或进程环境变量。生产需独立服务身份、ACL、受限令牌、可信本地传输与可审计认证。
2. HCPG只覆盖其文档所述的有界精确统计、实体及属性推断。不能证明任意开放域自然语言隐私安全；不做未验证自由文本事实检查。
3. 模型可能误解或遗漏要求；可见方案和人工核对降低静默执行风险，但不是自然语言完备性证明。涉及医疗风险的真实数据尚未获准在此原型中使用。
4. 可信服务当前为单worker、内存任务状态，重启需要重新审批；账本ID需由可信外部配置固定。未实现生产级身份系统、审批服务、任务恢复、ACL部署、完整语义报告生成或真实患者授权。
5. Qwen3在此机器上工具调用有时需要重试，耗时较长；曾出现无工具计划/CLARIFY，系统如实返回失败，不使用规则答案冒充模型。

PowerShell 启动、首次账本初始化及后续固定ID命令见 README。真实验收脚本默认使用演示令牌，需先以独立进程启动可信服务；测试运行前应配置独立账本，并将自动化审批与真人审批区分。
