# B2-B3 最终安全加固补丁

基于 `development/3.0-b2b3` / `6063b91f9991bbe0663021f99374e89cf3638162`，起始工作树干净。补丁只涉及可信服务的确认资源管理、测试和文档。泛化规则、PDP 判定、HCPG v0.2.1 核心及其风险历史语义未改；HCPG 仍为 `14909bee4b9f450e80b10ac26d9fd2e451c1b592`。此前实验和原有测试保留。

## 实际复现与修复

同一未授权月度 alternative ID，连续确认 10 次：

| 实测 | HTTP 响应 | 证据绑定数（含原任务） | 敏感工具调用 |
| --- | --- | --- | --- |
| 修复前 | 10 次 403 | 1 → 2 → … → 11 | 0 |
| 修复后 | 10 次 403 | 始终为 1 | 0 |

记录来自同一回归用例在补丁前后的真实运行，传输方式为 FastAPI TestClient，不宣称独立网络 HTTP。`artifacts/b2b3-patch-before.txt` 保留预期失败；`b2b3-patch-after.txt` 保留通过记录；`b2b3-patch-comparison.json` 从两份日志读取并汇总，没有生成假测量。

确认绑定前对可信替代查询调用现有纯 PDP `decide()`：只使用主体、任务元信息、实际替代资源和时间，不创建任务、不绑定证据、不执行工具、不调用 HCPG。只接受 ALLOW 或明确的 EXTRA_INDEPENDENT_APPROVAL REVIEW。随后仍重新创建任务、绑定新证据、审批、按需进入独立 REVIEW，并执行原 HCPG；预检查不能作为释放许可。

每个候选确认在原主体、计划确认令牌及任务绑定核验后进入 PENDING/CONFIRMING/SUCCEEDED/FAILED 状态。成功重试返回同一个任务，终止失败保存通用状态码；进程内锁保证并发不会创建第二个任务。错误主体和错误令牌不能终止其他主体的候选。失败不暴露证据错误详情、候选值或 HCPG 内部原因。

若最终证据或审批在绑定后失败，删除新任务的活动状态并撤销会话和工具能力，取消其尚未消费的复核引用；证据历史绑定保留。测试还注入绑定后的能力签发异常，确认只发生一次绑定、任务无法执行且后续返回同一通用失败。故障后的任务创建清理也覆盖能力签发和创建审计阶段。无法安全回收的证据不恢复为可用状态。

列表按原任务复用同一候选 ID，失败后也不重新生成 ID。每个主体每 60 秒最多 20 次列表请求、最多 32 个未过期候选，保留全局 1024 上限。频率检查在证据/PDP 审计写入前执行，超预算返回通用 429。候选规则和列表内容仍依赖公开请求结构，不依赖患者值或 HCPG 风险。

## 真实测试

- 定向测试（新增补丁及原 B2-B3 HTTP 测试）：22 passed in 7.52s。
- 全量 Agent：396 passed in 59.75s，包含原 384 项及新增 12 项。
- 全量 HCPG：117 passed in 3.65s。

新增测试覆盖未授权连续/并发确认、最终证据失败后的任务清理、证据不足、绑定后异常、成功重复确认、合法并发、候选去重和频率/数量预算、主体隔离、错误身份不能污染确认状态、撤销后的缓存结果拒绝。原独立复核不能复用旧审批、日期 DENY/月度 ALLOW、历史组合下月度 REVIEW 等场景一并通过。撤销缓存测试注入可信证据机关的 EVIDENCE_INACTIVE 拒绝，不冒充生产撤销服务。

补丁没有新增模型路径，本轮未重复调用 Qwen；之前的真实 Qwen/HTTP 日志完整保留。本次资源修复并不证明更广泛的推断隐私安全。

## 验证基线和复现

补丁提交后冻结标签 `v3.0-b2b3-verified`，以 `git rev-parse 'v3.0-b2b3-verified^{commit}'` 查看最终版本。完整恢复 bundle 包含该标签、提交及已提交的脱敏验收记录；HCPG 项目需要单独保留。最终回复提供实际 commit 与 bundle 路径。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
# 先停止当前演示可信服务，避免单实例锁影响测试。
& $Py -m pytest -q -s -p no:cacheprovider tests/test_b2b3_confirmation_patch.py tests/test_b2b3_http.py
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

确认状态与列表预算的生命周期仍为单可信服务进程；重启后旧候选和任务失效，因此旧 ID 不能重新绑定证据。这不是分布式或跨重启持久幂等服务。绑定后的失败最多损失一次性证据，需由可信管理员评估补发；不能删除注册表或绑定历史。候选终止失败后应由可信业务重新申请任务，不自动恢复旧确认。既有同 Windows 账户隔离及整体账本回滚限制仍存在。
