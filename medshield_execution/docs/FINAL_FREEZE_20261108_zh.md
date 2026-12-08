# MedShield Agent 3.0 封版验收 · 2026-11-08

源码在 `D:\research software\python\MedShield-Agent-3.0`。起点为 `ec8386c74503a82449bd47f391c9ef1d1c120371`，独立安全检查点为 `8d45fc61c31608510252163424e5dbb96ada6a0d`。原 HCPG 固定于 `14909bee4b9f450e80b10ac26d9fd2e451c1b592`，P0 固定于 `30c39440976c822a9051414adccd774adb3a90bc`。正式启动器继续用 `verification/P0_CORE_LOCK.json` 校验实际加载文件。验收使用独立合成部署。

## EVCG 与账本

| 核对项 | 实测结果 |
| --- | --- |
| 旧混合历史回执 | 两个 `UNRESOLVED` 意见各列一条主张，均有十个引用，可信核验均为 `REFUTED / DIFFERENT_TRUSTED_ENTITIES`。任务、审批、工具前及释放前后 PDP 均为 `PDP_ALLOW`，最终事件 `REJECTED`，无交付工件。旧回执中无额外主张，也无法从脱敏回执重建模型未列出的推理。 |
| 合并规则 | 强制 HCPG 先判定。可信证实的任一风险优先 DENY。无效引用、开放语义、空未决意见及仅由算法覆盖边界排除的未决意见继续 REVIEW。对于枚举的同实体主张，可信实体绑定的明确反证可解除该条阻断。 |
| 混合历史正式 HTTP | 真实 Qwen/Phi 在本次输入返回无主张，H01 合法年龄段实际交付并核对真值。另在真实 HTTP 上注入同形测试意见，两条均被反证，获批工件与账本和真值一致。两种证据分开保存。 |
| 写事务 | 冻结 P0 的 `evaluate` 在 `BEGIN IMMEDIATE` 内读取历史、执行 EVCG 并写入预留。并发探针在本次测试等待约 170 ms 后报告锁占用，两项合法请求最终各有独立交付；危险请求竞争时只有一个获批。正式 HTTP 的 15 次模型审查约 511–928 ms，此数字是审查耗时，事务还包含其他工作。 |
| 断开及故障 | 注入模型读取超时，返回 REVIEW 且无工件。模拟回执存储失败后预留保留，同键重试无法生成新的签名回执。受控子进程在签回执后、交付前退出；重启因权威检查点不一致而拒绝，保留原预留。客户端记录未确认交付。正常同账本重启通过。 |
| 缓存及降级 | 三个并发相同请求验证为同一账本事件。篡改 HMAC 的测试重试失败关闭；旧入口不能启动已启用 EVCG 的账本。 |

本轮保留串行事务和部署绑定。模型推理期间持有 SQLite 写锁，慢模型会阻塞同账本其他写入。历史签名、幂等语义和 HCPG 核心文件沿用现有版本。旧拒绝不会因更新自动变成可交付工件。异常重启出现 `LEDGER_CHECKPOINT_MISMATCH` 时需保留现场，使用可信备份与宿主审计处理。

## Clean 前端

实际取得官方归档，固定提交 `8e6a4e7f9bab4b177affe9e1f32737c5a22c250b`，源码归档 SHA-256 为 `f6afae6f08645769bb29f31dc4f9b567d3be1222a188ea44098993c0058492ac`。MIT 许可证由 Kelvin Kiprop 授权，原文随 [前端](../web/third_party/Design-Sparx-MIT.txt) 保留。移植来源为上游 `src/theme/antd-themes.ts` 的 Clean Light 及侧栏 Menu tokens，`src/layouts/app/{app,side-nav,header-nav}.tsx` 的固定布局与导航，以及 `src/components/shared/card/{card.tsx,styles.css}` 的卡片。保留同源 BFF 与真实四页业务，品牌色改为青绿。 [Design Sparx 固定提交](https://github.com/design-sparx/antd-multipurpose-dashboard/tree/8e6a4e7f9bab4b177affe9e1f32737c5a22c250b)

| 真实浏览器流程 | 结果 |
| --- | --- |
| 工作台、隐私防护、记录、能力 | Edge 1366×768 和 1920×1080 检查并截图。侧栏折叠可恢复，四页无页面横向溢出。 |
| Qwen 多指标、Reviewer、报告 | 真实规划计数与均值；部分完成后在 8502 独立复核，回工作台继续，得到两项工件。报告仅含本次批准事实。浏览器验收为 `SYNTHETIC_TEST_AUTOMATED`。 |
| A2 与公开总量 | 跨会话计数实际为 RELEASED → RELEASED → NOT_RELEASED；同一浏览器流程的前三条血糖求和亦如此，第四条未释放。Oracle 使用收到的工件和公开背景，未恢复目标。 |
| A3 / A4 / B2 | 三会话身份线索释放两项、阻断第三项，Reviewer 批准不能覆盖；成员关系允许后阻断疾病同质分布；不同患者的合法任务释放。真实 HTTP Oracle 核验目标未恢复。 |
| 598/599、GENERALIZE、BERT | 不明确成员子集进入澄清；日期替代需明确确认并走新任务授权；BERT 由真实 Qwen 规划并筛选双 Adapter，两者未接入，显示 `ALGORITHM_UNAVAILABLE`。 |
| 刷新、重启、故障 | 刷新和正常重启保持原任务及账本且无 POST 重放；受控模型超时只返回安全状态。浏览器扫描未发现私有认证凭据出现在 HTTP 内容或 DOM。 |

主流程、病例、故障分别记录 11、7、1 次 `REAL_LOCAL_QWEN` 规划。Edge 主流程 Oracle 核验四份工件，未核验为零；正式 HTTP Oracle A2 核验两份求和工件，未核验为零，A3/A4 同样未恢复。保守交付分类沿用 `POSSIBLY_DELIVERED`。上述结论仅针对运行的合成场景。

## 本轮回归与失败保留

| 运行项 | 结果 |
| --- | --- |
| Agent 全量 | 560 passed |
| 原 HCPG / P0 HCPG | 117 / 182 passed |
| 编排、EVCG、BFF 与版本锁 | 96 passed |
| 原前端 | 41 passed |
| Node 前端契约 | 3 passed |
| TypeScript、Vite | 通过。保留 Ant Design 模块指令及产物体积警告。 |
| HTTP / Edge | 正式 HTTP、超时故障、受控退出、Edge 主流程、正常重启、病例和故障均有独立记录。 |

最初 Agent 全量与真实 HTTP 同时竞争单实例锁，保留失败日志，后串行通过。最初计数在实际模型提出单引用未决关联时被 REVIEW，保留四轮诊断；给模型明确空披露历史没有历史组合，并保持可信验证后正式复测通过。退出测试首轮在 Windows 收到连接重置，第二轮确认权威检查点失配；最终验收同时验证保留预留和停止释放。测试证据位于 [脱敏证据目录](../verification/final-freeze-20261108/)，含私有配置、账本及完整错误诊断的外部目录为 `D:\Codex\Workspace\MedShield-Final-20261108`。

## 启动与演示

在 VS Code 打开原项目，选择 **构建并启动 MedShield Agent**。也可使用根目录 BAT，或先启动 Ollama 后执行：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
.\scripts\dev.ps1 -Build
# 在另一终端正常停止
.\scripts\dev.ps1 -Stop
```

进入 [工作台](http://127.0.0.1:8501/)；涉及人工复核时打开 [独立复核](http://127.0.0.1:8502/)。首次部署按启动器提示初始化新合成目录。继续现有演示使用同一部署及控制目录，保留账本、authority、身份、证据和签名配置。历史上已成功释放的组合步骤会影响后续演示。按 [演示顺序](COMPETITION_DELIVERY_zh.md) 操作，在隐私防护页查看真实回执。

复现请串行运行，先停止本任务自己的服务，使用全新外部输出路径。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$edgePython = 'D:\research software\python\MedShield-Agent-3.0\frontend\.venv\Scripts\python.exe'
$run = Join-Path 'D:\Codex\Workspace' ('medshield-freeze-' + [guid]::NewGuid().ToString('N'))
pnpm.cmd --dir web run build
pnpm.cmd --dir web test
& $python -m pytest tests -q
& $python -m pytest orchestration/tests web/tests -q
& $edgePython -m pytest frontend/tests -q
& $python -m experiments.stage_one.sprint_http --output "$run-http"
& $python -m experiments.stage_one.sprint_faults --output "$run-timeout"
& $python -m experiments.stage_one.sprint_interrupt --output "$run-interrupt"
& $python -m web.tests.sprint_edge --browser-python $edgePython --output "$run-edge"
& $python -m web.tests.sprint_edge --cases --browser-python $edgePython --output "$run-cases"
& $python -m web.tests.edge_provider_fault --browser-python $edgePython --output "$run-fault"
```

原 HCPG 和 P0 回归需分别在各核心仓库目录执行 `& $python -m pytest tests -q`，使导入路径只包含对应核心。恢复源码可在新目录从 Git bundle 克隆，或检出安全检查点。原部署回滚应先正常停服并备份配置、权威连续性数据和账本，再按可信运维流程确认兼容；不得恢复较旧账本绕过历史。

## 源码恢复

交付目录提供 Agent 源码 ZIP、Agent Git bundle、P0 Git bundle 和 SHA-256。源码 ZIP 可浏览和构建，使用 P0 启动校验时需要有 Git 元数据的核心检出。可在独立目录恢复两份固定版本：

```powershell
git clone -b frontend/competition-v3-stable 'D:\Codex\Workspace\MedShield-Competition-20261108-Delivery\MedShield-Agent-3.0.bundle' 'D:\MedShield-Restore\MedShield-Agent-3.0'
git clone -b security/public-count-p0-scope 'D:\Codex\Workspace\MedShield-Competition-20261108-Delivery\HCPG-P0.bundle' 'D:\MedShield-Restore\HCPG-P0'
Set-Location -LiteralPath 'D:\MedShield-Restore\MedShield-Agent-3.0'
git rev-parse HEAD
git -C 'D:\MedShield-Restore\HCPG-P0' rev-parse HEAD
.\scripts\dev.ps1 -CoreRoot 'D:\MedShield-Restore\HCPG-P0' -Deployment 'D:\MedShield-Restore\synthetic-demo' -Initialize -Build
```

需要 Python 3.12 环境、锁定依赖、本地 Ollama 模型和前端构建工具。安装和环境配置见 [运行说明](RUN_zh.md)。恢复源码不复制运行秘密，首次启动会创建新的合成部署。现有部署继续使用原路径和权威记录。

## 等待算法组

[算法组交接](BUMBLEBEE_INTEGRATION_zh.md) 给出 IPC、句柄、版本、回执、测量和测试向量。两种 BumbleBee 的实际执行器、份额流转、异常恢复对账和可信结果释放尚待联调。当前无加密执行或真实性能对比。同一 Windows 用户可访问的本地文件和进程属于合成演示信任域，生产环境需独立服务身份和文件 ACL。开放语义推断及跨主体合谋超出本轮验收范围。
