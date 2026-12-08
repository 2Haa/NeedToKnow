# B2-B3 复现说明

本阶段只支持将结构化 count 或 histogram 的合法精确日期替换为同一自然月；其余字段、筛选条件、数据集、快照、主体及用途保持。候选不代表已授权或安全。仅使用合成数据；请先读 `REPORT_B2B3_zh.md` 和 `README_B2B2.md`。

## 回归

停止当前可信服务，避免 B1.1 的单实例锁与测试冲突。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

## 实际 HTTP 和 Qwen 重跑

需停止现有可信服务，确认本机 Ollama 有本地 `qwen3:4b`，且 8765 未占用。命令在系统临时目录创建全新合成租户和账本，不能用于代替已有主体的账本。实验复核及确认均为合成自动操作，日志不含被拒绝的候选值。输出使用新文件，保留现有记录。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m experiments.b2b3_real_http "artifacts\b2b3-run-$([guid]::NewGuid().ToString('N')).jsonl"
```

常规服务和 CLI 的合成配置见 `README_B2B2.md`。管理员必须事先为精确日期及整月各自明确配置 TaskGrant 和未使用的任务证据；B2-B2 默认演示隐私授权没有月度范围，不能自动放宽。已批准原查询不能释放时，CLI 可展示确定性替代方案及语义差异，用户确认后发起新任务。新任务仍执行 PDP、按需独立 REVIEW 和 HCPG；最终仅输出获准结果。

服务端接口：`POST /v2/tasks/{task_id}/alternatives` 只从已批准的公开查询结构生成候选，不读取候选值或风险结果；`POST /v2/alternatives/{id}/confirm` 需要明确 `{"confirm":true}`、原主体凭据和计划确认令牌，并创建新任务。客户端不能提交自选替代参数。随后按原有执行和复核接口使用新任务。复核只能处理单步骤计划，服务重启后未完成的内存任务和候选失效。

## 最终确认安全补丁

补丁报告和证据消耗对照见 `REPORT_B2B3_patch_zh.md`。同一原任务复用候选 ID；同一候选成功确认只返回同一任务，终止失败不重新建任务或消耗证据。绑定前的纯 PDP 预检查拒绝明显超范围请求，最终授权与 HCPG 仍逐项执行。候选列表限制为每主体 20 次/60 秒、32 个活动候选。进程重启后旧任务和候选失效；无法安全回收的证据绑定不会被删除。验证基线标签为 `v3.0-b2b3-verified`。
