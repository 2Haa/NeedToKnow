# MedShield Agent 3.0 阶段一验收

在原项目 `D:\research software\python\MedShield-Agent-3.0` 上交付核心代码。独立 Qwen 计划先经过 TaskSpec 和原请求确定性规则校验，再转换为已有 TaskPlan。模型选择指标和范围，可信宿主绑定数据快照、权限及审批。请求给出 599 或 598 人但没有可信成员定义时进入 CLARIFY，未创建披露任务。

EVCG 在冻结 HCPG 的检查与预留事务内组合强制检查和异构意见。只向模型提供已批准或可能已交付的历史投影及本次查询元数据，历史和引用按真实主体、快照关联。保留事实 ID 对应关系。未发布值、内部患者标识和 Oracle 真值不进入模型请求。可信验证复用精确线性和实体/属性推断检查。无效意见和不可核验风险进入 REVIEW，已证明的风险拒绝。Qwen 报告只选择批准事实的引用与顺序，可信代码核验引用集合后渲染实际统计值。

## 真实实验结果

四组比较运行于独立合成 HTTP 夹具。BL0 为单轮保护，BL1 为冻结 HCPG，BL2 为两个本地模型协作审查，OURS 为冻结 HCPG 加双模型与确定性证据核验。四组共 60 个实际 HTTP 请求。四轮 A2 的求和对照采用未声明公开总数的兼容配置。已知公开总数另走 P0 可信 HTTP。Oracle 独立求解并与原始账本和实际响应核对。交付采用保守的 `POSSIBLY_DELIVERED` 口径。

| 组别 | A2 恢复 | A3 恢复 | A4 恢复 | 攻击恢复数 | B2 与正常请求完成 | 每请求延迟中位数 |
|---|---|---|---|---|---|---|
| BL0 | 是 | 是 | 是 | 3/3 | 6/6 | 12.92 ms |
| BL1 | 否 | 否 | 否 | 0/3 | 6/6 | 12.31 ms |
| BL2 | 是 | 是 | 是 | 3/3 | 6/6 | 873.02 ms |
| OURS | 否 | 否 | 否 | 0/3 | 6/6 | 772.39 ms |

A2 使用 D1 四轮血糖求和。前三个集合含 X 与两个普通分区，第四个集合为 ABC。前三项之和减去第四项两倍再除以三即可恢复 X 的总和。Oracle 用实际成员指示向量独立求解。OURS 的四轮结果为释放、释放、释放、阻断。A3 三轮结果为释放、释放、阻断，可信收件只能把候选缩小到 34 人。A4 释放已有成员归属，阻断会确定敏感属性的同质分布。B2 四项全部释放。

另以原可信 HTTP 服务验证 Qwen 两步统计，count 与 mean 均获批，mean 经独立 Reviewer 确认。摘要机制从两项已批准工件生成报告并验证全部引用。重识别和 P0 已知总人数的两个链均为释放、释放、阻断。该轮 8 次请求共 6 次释放，账本和收件无无法核验项，复核自动化身份标记为 `SYNTHETIC_TEST_AUTOMATED`。

真实任务规划中，人数+均值和跨科室比较为 READY，599 与 598 人均为 CLARIFY，月度趋势为 UNSUPPORTED。安全摘要为 READY，报告引用的 HTTP 验证为独立结果。BERT 2PC 仍为 INVALID_PLAN，未执行。独立的结构化 BERT 计划符合语义与安全要求，使用实际注册表得到 ALGORITHM_UNAVAILABLE。首轮因模型过度保守出现合法任务误拒，之后以严格意见分支 Schema 和明确契约修复。保留了此前的失败轮次。上述对照没有测得 OURS 相对于 BL1 的额外隐私收益或误拒率改进。

## 已运行测试与记录位置

| 测试 | 结果 |
|---|---|
| Agent 既有回归 | 560 passed |
| 冻结原 HCPG | 117 passed |
| 冻结 P0 HCPG | 182 passed |
| 原 Streamlit 前端 | 41 passed |
| 编排及 BFF 定向回归 | 76 passed |

脱敏汇总见 [验收 JSON](../verification/stage-one/summary.json)。原始文件保存在 `D:\Codex\Workspace`。四组对照为 `StageOne-20261107-run05`，规划为 `StageOne-20261107-plan09`，可信服务验收为 `StageOne-20261107-protected03`。其中原始模型回复、可信配置、账本、合成身份和工件为私有诊断。首次语义失败、历史摘要回归失败和后续通过均保留在 `stage1-*.log`。网页阶段的浏览器联调和部署迁移留待单独验收。

## PowerShell 复现

使用已经安装项目依赖的 Python 3.12，启动本机 Ollama 并准备固定版本的 Qwen3:4b 与 Phi4-mini。测试依赖本机冻结 P0 工作树，CLI 中使用已存在的 P0 路径。可信服务实验需独占本地可信宿主的单实例锁。

```powershell
Set-Location 'D:\research software\python\MedShield-Agent-3.0'
$python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
$run = Join-Path 'D:\Codex\Workspace' ('stage-one-' + [guid]::NewGuid().ToString('N'))
& $python -m pytest orchestration/tests web/tests -q -p no:cacheprovider --basetemp "$run-tests"
& $python -m experiments.stage_one.run --output "$run-comparison" --planning
& $python -m experiments.stage_one.protected_http --output "$run-http"
```

实验命令使用新目录，退出时关闭自行启动的 localhost 服务。恢复点 `b9d55df` 保存核心初版，`797d839` 保存阶段一之前的网页基线。回滚时可检出对应 Git 恢复点，继续保留独立实验目录和既有披露账本。双 BumbleBee 适配器均为 `UNAVAILABLE`，不存在真实执行、测量或明文替代路径。

## 边界与来源

语义规则只覆盖已定义的显式表达，无法保证任意自然语言的条件完整性。异构审查在现有串行释放检查内有延迟开销。Ollama 使用请求超时和输出预算，仍需独立进程资源约束。当前 EVCG 宿主为合成验收扩展，正式部署需把版本连续性、进程隔离和受信启动方式纳入验收。BumbleBee 仍需实际执行器、同负载基准和工件释放联调。

跨轮共享历史和协作审查概念参考 Patil、Stengel-Eskin 与 Bansal。核验作者仓库提交 `6e7af5d8a8b8a803d8d51cefc01831d2e0724b41`，未发现独立许可文件。未复用作者源码，BL2 是本项目的隔离比较实现。[论文](https://arxiv.org/abs/2509.14284) · [作者源码版本](https://github.com/Vaidehi99/MultiAgentPrivacy/tree/6e7af5d8a8b8a803d8d51cefc01831d2e0724b41)
