# MedShield Agent 3.0 比赛交付

2026-11-08 封版证据与复现见 [最新验收](FINAL_FREEZE_20261108_zh.md)。下文的阶段一记录保留作历史对照。

正式源码位于原仓库 `D:\research software\python\MedShield-Agent-3.0`。阶段一检查点为 `80163e48ae3150c6a8fc676c0fcc3babb98d95bc`。实现对应与限制见 [需求追踪](IMPLEMENTATION_TRACEABILITY_zh.md) 和 [阶段一检查点](STAGE_ONE_SPRINT_zh.md)。

## 启动与演示

在 VS Code 打开原项目文件夹，运行任务 **构建并启动 MedShield Agent**。日常可运行 **启动 MedShield Agent** 或双击根目录的 **启动 MedShield Agent.bat**。使用前启动本地 Ollama，宿主会校验 Qwen3:4b 与 Phi-4 Mini 的固定摘要。两个界面分别为 [工作台](http://127.0.0.1:8501/) 和 [独立复核](http://127.0.0.1:8502/)。停止使用 VS Code 的 **停止 MedShield Agent**、根目录停止 BAT 或以下命令。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
.\scripts\dev.ps1 -Build
# 在另一终端正常停止
.\scripts\dev.ps1 -Stop
```

使用原合成部署时保留 ledger、authority、证据目录、配置和正式会话签名密钥。首次演示可显式指定新目录并初始化。新建的固定 D1 合成配置包含有限病例别名目录，原有部署只要按原病例引用操作即可。已启用 EVCG 的账本继续通过正式入口运行。

| 演示顺序 | 在工作台输入或操作 | 核验点 |
|---|---|---|
| 1 | 请统计全体合成患者的人数和平均年龄 | Qwen 形成两个步骤；同意范围后人数先释放，均值等待独立复核 |
| 2 | 在复核窗口读取并独立确认，再回原步骤继续 | 独立 Reviewer 不参与批准超出 HCPG 保护的输出 |
| 3 | 分别在三个会话统计标签 XAB、XAC、XBC 的人数 | 实际签名隐私回执显示释放、释放、阻断 |
| 4 | 查询内分泌科 2026-08-26 的合成患者疾病分布，勾选可提出替代 | 精确日期拒绝；用户确认月度后创建新任务，再通过原授权与释放流程 |
| 5 | 请统计600人中的598人的人数 | 澄清所需成员定义 |
| 6 | 在合成数据集 D1 上使用 BERT 进行二方隐私推理 | 两个适配器实际资格结果均为 ALGORITHM_UNAVAILABLE |
| 7 | 统计全体合成患者人数并给出安全摘要 | 受控报告仅引用当前批准事实，可在当次页面下载 |
| 8 | 打开隐私防护页和任务记录 | 模型意见状态、程序核验、最终决策分别显示 |

## 实际交付状态

| 功能 | 状态与证据 |
|---|---|
| 任务工作台、隐私防护、计算中心和任务记录 | IMPLEMENTED_VERIFIED。保留原 React、TS、Ant Design、Vite 与同源 BFF，移植了固定提交的 Design Sparx Clean 主题、导航与卡片，证据见最新验收 |
| 固定 D1 别名与成员关系 | IMPLEMENTED_VERIFIED。别名由受信配置登记，Qwen 提议的标签必须与输入中的唯一原文标签一致。数据范围仍由原证据和授权判断 |
| P0 和正式 EVCG 统一释放 | IMPLEMENTED_VERIFIED。真实 TCP FastAPI、签名回执、原权威账本、首次交付及缓存复核 |
| 多步骤、Reviewer、GENERALIZE、报告下载、刷新、重启 | IMPLEMENTED_VERIFIED。实际 Edge 与 localhost |
| 模型失败关闭 | IMPLEMENTED_VERIFIED。真实 Edge 和正式 HTTP，使用隔离的受控模型提供方断连 |
| 两个 BumbleBee 的能力筛选 | IMPLEMENTED_VERIFIED。实际登记结果为 UNAVAILABLE，未发生密码学执行 |
| 原版、轻量版实际计算和性能测量 | WAITING_ALGORITHM。见 [算法组交接](BUMBLEBEE_INTEGRATION_zh.md) |
| 任意开放域别名、跨账号合谋、医院级密钥隔离 | OUT_OF_SCOPE |

主流程、同账本重启、独立病例三会话和受控故障的实际结果见 [脱敏 Edge 证据](../verification/sprint/edge.json)。附两种分辨率的真实截图。独立 Oracle 的正式 HTTP 证据见 [阶段一数据](../verification/sprint/stage-one.json)。

混合历史浏览器首轮验收保留了一次真实误拒。两个模型都对病例关系给出未决意见，EvidenceVerifier 以 DIFFERENT_TRUSTED_ENTITIES 反驳了已列意见，最终仍为 REVIEW。该历史样本推动了封版中的逐项合并修复。新验证结果见最新验收。独立合成病例用例中 A3 和 A4 均阻断危险结果，B2 完成。公平对照中 OURS 与 BL1 打平，未测得额外防护或误拒收益。

## 回归与复现

阶段一历史回归分别为 Agent 560、原 HCPG 117、P0 HCPG 182、原前端 41、编排/BFF/版本锁 93、Node 前端契约 3。TypeScript 类型检查及 Vite 构建通过。冻结核心加载路径、版本和文件 SHA-256 已记录在阶段一脱敏证据中。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$edgePython = 'D:\research software\python\MedShield-Agent-3.0\frontend\.venv\Scripts\python.exe'
$run = Join-Path 'D:\Codex\Workspace' ('medshield-final-' + [guid]::NewGuid().ToString('N'))
& $python -m experiments.stage_one.sprint_http --output "$run-http"
& $python -m experiments.stage_one.semantic_pairs --output "$run-paired"
& $python -m web.tests.sprint_edge --browser-python $edgePython --output "$run-edge"
& $python -m web.tests.sprint_edge --cases --browser-python $edgePython --output "$run-cases"
& $python -m web.tests.edge_provider_fault --browser-python $edgePython --output "$run-fault"
```

这些验收命令使用独立目录和真实本机服务，测试复核明确标记 SYNTHETIC_TEST_AUTOMATED。各轮私有记录、失败栈和成功记录保留在外部 `D:\Codex\Workspace\MedShield-Sprint-*`，通过目录命名对应测试。可恢复 Git bundle 仅包含源代码版本历史，运行配置和合成披露账本由原宿主单独保存。
