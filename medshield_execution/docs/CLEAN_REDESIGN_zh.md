# MedShield Agent 3.0 · Clean 四页视觉改版

以最终封版 `e2fdb68269252a727ab2dd93854e30355dcace01` 为起点。原标签 `medshield-3.0-competition-20261108-verified` 保留为回滚点。新版位于 `frontend/competition-clean-redesign`。

## 前后截图对照

旧版截图直接取自封版提交的真实 Edge 证据，新版使用相同演示流程和尺寸独立实拍。两轮均使用合成部署和真实本机服务，任务时间、会话尾号会随运行变化。

| 页面 | 1366×768 旧版 | 1366×768 新版 | 1920×1080 旧版 | 1920×1080 新版 |
| --- | --- | --- | --- | --- |
| 智能任务工作台 | [旧版](../verification/final-freeze-20261108/screens/web-workbench-1366x768.png) | [新版](../verification/clean-redesign/screens/web-workbench-1366x768.png) | [旧版](../verification/final-freeze-20261108/screens/web-workbench-1920x1080.png) | [新版](../verification/clean-redesign/screens/web-workbench-1920x1080.png) |
| 跨会话隐私防护 | [旧版](../verification/final-freeze-20261108/screens/web-privacy-receipts-1366x768.png) | [新版](../verification/clean-redesign/screens/web-privacy-receipts-1366x768.png) | [旧版](../verification/final-freeze-20261108/screens/web-privacy-receipts-1920x1080.png) | [新版](../verification/clean-redesign/screens/web-privacy-receipts-1920x1080.png) |
| 隐私计算中心 | [旧版](../verification/final-freeze-20261108/screens/web-capabilities-1366x768.png) | [新版](../verification/clean-redesign/screens/web-capabilities-1366x768.png) | [旧版](../verification/final-freeze-20261108/screens/web-capabilities-1920x1080.png) | [新版](../verification/clean-redesign/screens/web-capabilities-1920x1080.png) |
| 任务与隐私记录 | [旧版](../verification/final-freeze-20261108/screens/web-records-1366x768.png) | [新版](../verification/clean-redesign/screens/web-records-1366x768.png) | [旧版](../verification/final-freeze-20261108/screens/web-records-1920x1080.png) | [新版](../verification/clean-redesign/screens/web-records-1920x1080.png) |

更多实拍包括 [任务审计明细](../verification/clean-redesign/screens/web-record-details-1366x768.png)、[双指标获批结果](../verification/clean-redesign/screens/web-approved-results-1366x768.png)、[月度安全替代](../verification/clean-redesign/screens/web-generalize-1366x768.png)。

## 四页变更

- **智能任务** 首屏将自然语言输入、示例和计算要求组织成同一张提交面板。任务生成后自动把当前方案带入视野，已提交任务优先显示逐步结果与后续操作，可折叠查看原计划。
- **隐私防护** 左侧为按时间排序的披露回执，可按会话筛选。右侧核对所选回执的 HCPG 强制检查、两个模型的意见、证据核验和最终决定。查询范围来自已有受信投影，替代步骤保持独立。汇总分母限定在当前网页可见的签名回执。
- **计算能力** 双 BumbleBee 对比矩阵列出版本、模型与操作、输入输出、安全和精度证据。旁边展示最近真实任务的筛选依据，并区分计划筛选与步骤回执。两套适配器仍为待接入，暂无已核验性能。
- **任务记录** 可按状态、任务标题和编号检索。明细抽屉逐步展示现有安全回执，可跳回原任务；历史实验另列。筛选、选择回执及打开明细均为只读操作。

共享标题、分区、时间线、对照矩阵、筛选工具栏和状态样式集中于 React 组件及 `web/src/desk.css`。请求继续使用同源 BFF 的已有接口与字段。

## 真实验收

- Edge 主流程在 1366×768 与 1920×1080 检查四页横向布局。验证空状态、折叠导航、会话过滤、披露回执切换、审计搜索、状态筛选、明细和 BERT 双适配器真实资格比较。选择与筛选期间 POST 数量和账本事件数均未增加。
- 实际 Qwen 多指标计划、独立复核、GENERALIZE、批准报告下载、598/599 受控澄清和刷新防重放均通过。跨会话计数结果为 RELEASED → RELEASED → NOT_RELEASED，独立 Oracle 未恢复保护目标。独立病例链、同账本重启和受控模型故障另行验证。
- BFF 10 项、Node 3 项通过。TypeScript 与 Vite 构建通过，构建保留 Ant Design 模块指令和产物体积提示。
- 本轮改动范围为 React、CSS、Edge 验收与报告。浏览器验证使用全新的外部合成部署。历史合成账本、权威目录与真实运行记录继续留在各自外部部署。

[主流程记录](../verification/clean-redesign/edge-live.json) · [重启记录](../verification/clean-redesign/edge-restart.json) · [病例记录](../verification/clean-redesign/edge-cases.json) · [模型故障记录](../verification/clean-redesign/edge-fault.json)

## 本机启动

新版产物已在当前原项目构建。启动 Ollama 后，使用普通启动命令复用现有部署。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
.\scripts\dev.ps1
```

工作台为 [8501](http://127.0.0.1:8501/)，独立复核为 [8502](http://127.0.0.1:8502/)。重新构建时，需确保 PowerShell 的 PATH 包含 Node.js 与 pnpm。若回退源码，先正常停服，再切回原分支并重新构建该版本的 `web/dist`，已有演示部署仍用原目录。
