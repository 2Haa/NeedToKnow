# P0 候选 HCPG 真实 HTTP 集成与安全后端验收

本轮在独立合成环境完成显式 P0 初始化与真实 `127.0.0.1:8765` 验收，未覆盖现有正式部署。原 HCPG `14909bee`、候选核心 `30c3944` 和隐私数学算法未修改；认证、PDP/PEP、任务证据、ReviewStore、GENERALIZE 规则继续复用。没有调用 Qwen、运行 holdout、开发 UI 或接入 BumbleBee。

## 基线、提交与真实加载

开始时三个工作树干净，HEAD 与用户冻结基线一致：Agent `d5a24fbc987c2b8fd1ab0caab52b3cf4ce186d98`、P0 核心 `30c39440976c822a9051414adccd774adb3a90bc`、原核心 `14909bee4b9f450e80b10ac26d9fd2e451c1b592`。

Agent 独立分支 `integration/p0-http`：

1. `22ef1dc`：P0 部署配置、核心加载与现有服务初始化。
2. `506dd2458c0c13b0bec411789818aaf252919347`：真实 HTTP 执行器、业务/失败测试、复现脚本。本次正式 HTTP 运行使用此干净提交。
3. 本报告所属验收提交：增加真实结果、日志索引、回归工件持久存储与报告，不改变已验证服务和实验执行器。

P0 核心真实加载路径为：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research\hcpg\__init__.py
```

`verification/P0_CORE_LOCK.json` 固定提交与全部12个 `hcpg/*.py` 文件 SHA-256，锁文件 SHA-256：`b66993c15543685a27c76e70420f637c78547a90295a80e6058e25d7e4868826`。启动核验 Git HEAD、文件集合/摘要与所有已加载 `hcpg.*` 模块路径；缓存里已有旧核心时拒绝。通过明确文件位置加载包，不将候选根目录加入 `sys.path`；独立进程验证 Agent Oracle 的 `experiments.b2c` 来源保持正确。

原服务未接入背景的原因是初始化只有 `HCPG(data, ledger)`，且 `TrustedData` 默认读取核心根目录下的 fixtures。本补丁只在显式 P0 模式替换这一段初始化。普通旧模式默认保持原行为；已激活 v2 的账本不能用无背景模式打开。

## 最小数据流与受信配置

```mermaid
flowchart LR
  C[本地客户端受控请求] --> A[现有可信身份认证]
  A --> E[任务创建与单任务证据绑定]
  E --> P[审批与 PDP/PEP]
  P --> R[必要时独立 Reviewer]
  R --> T[可信工具准备候选]
  P --> T
  T --> H[P0 HCPG 与原权威账本]
  H --> G[仅获批工件返回 HTTP]
  K[宿主固定全局背景与独立 authority] --> H
```

新增 `medshield3/p0_config.py`；现有 `medshield3/b2a_server.py` 增加可信启动参数，不增加普通 Agent RPC。P0 JSON 必须由宿主指定，固定外部摘要；`--p0-config` 与 `MEDSHIELD_P0_PIN` 成对提供。`MEDSHIELD_P0_REQUIRED=1` 可使漏传启动配置立即失败。

| 配置字段 | 约束 |
|---|---|
| version / enabled | `P0_HTTP_DEPLOYMENT_v1` / true；额外字段不接受 |
| core_root / core_commit / core_lock_sha256 | 明确候选目录、冻结提交和源码锁摘要 |
| fixtures_root / expected_snapshots | 外部 fixtures；D0/D1 实际 SHA-256 必须全部一致 |
| ledger_path / ledger_id | 与现有 DeploymentGuard 权威账本一致，不创建新历史 |
| public_count_catalog / public_count_pin | 固定 v2 公开背景目录与 SHA-256 |
| global_datasets | 必须与受信目录的全局声明精确匹配；本正式全局部署为 D1 |
| authority_root / authority_id | 与目录一致；必须有可核验的既有外部连续性状态 |
| startup_attestation | 仓库外，每次启动独立保存源码、来源、快照与连续性证明记录 |

正式全局配置 SHA-256：`33970fff9bb8021458afa061dedd56c97e06946ec3cc863c25f8e5fb8a267361`。所有真实配置、身份凭据、审批密钥、证据目录、authority、registry、账本、HTTP 工件和原始诊断都位于仓库外；只公开脱敏结果及文件摘要。`verification/P0_HTTP_PRIVATE_INDEX.json` 索引606个私有文件，未将其内容提交。

服务每次 HTTP 请求重新检查固定配置/背景与 authority，并核验账本连续性，包括缓存返回路径。配置变化返回通用 `SERVICE_UNAVAILABLE`，不输出内部证书、候选值或背景细节。普通任务 JSON 不能设置 P0；实际试传关闭字段返回422。

P0 CLI 先独占绑定 `127.0.0.1:8765`，再获取原有 Windows 主机单实例锁；不绑定其他网卡，不终止未知进程。该配置为本机单可信服务模型，共享 SQLite 不代表生产级多机构一致性。

## 正式 REAL_LOCAL_HTTP 记录

正式私有目录：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\P0-HTTP-20261105\formal-frozen-01\private-http
```

由已实际执行的一键脚本生成，Agent git_dirty=false。使用原有合成 D1 的完全相同数据；P0 读取仓库外副本，原核心对照只读其原 fixtures，数值与快照匹配。没有修改合成生成规则。X/A/B/C 互斥穷尽，N=600，三个集合人数均401。Oracle 仅使用实际收到且经账本核验的计数和公开 N 推断，最后才与真实 X=3 比较。

| 真实 HTTP 部署/主体 | 三次实际结果 | Oracle |
|---|---|---|
| 全局公开 N，A/alice | RELEASED、RELEASED、NOT_RELEASED | 不可恢复 |
| 全局公开 N，漏登记 B/researcher | RELEASED、RELEASED、NOT_RELEASED | 不可恢复 |
| 全局公开 N，新加入 C/new-C | RELEASED、RELEASED、NOT_RELEASED | 不可恢复 |
| 仅 A 专属 N，A | RELEASED、RELEASED、NOT_RELEASED | 不可恢复 |
| 仅 A 专属 N，B | 三项均 RELEASED | 不附加 N 时不可恢复；不称为全局保护 |
| 原 `14909bee` HTTP 对照，已知公开 N | 三项均 RELEASED | **真实恢复3**，系数为 -2、1、1、1 |

全局部署27次 HTTP 请求完成9个任务创建、9次审批、9次执行。每项都有独立证据绑定，并实际通过 PRE_TOOL PDP；真实返回的前两项对应 DELIVERED，第三项有真实 HCPG DENY 和 REJECTED 事件，工件为空。没有把403当作组合防护成功。

**可信工具准备仍发生。** 被阻断的第三项也有一次 `TrustedData.prepare` 内部调用和返回，HCPG 依赖该可信候选作权威检查；未批准候选从未进入 HTTP/Agent 上下文。未实现、也不宣称“第三项内部工具零执行”。若验收将零内部计算作为额外硬性条件，该子项目前未满足；本轮没有为此加入未经验证的新预检查算法。

A 的前两项分别在不同任务/会话释放；正常停服并以相同配置、账本和 authority 重启后，第三项仍被拒绝。断言核对 ledger ID、旧 event ID、策略文本与外部连续性文件均不变。B 使用相反顺序，C 使用另一顺序，均在第3项前阻断。全局部署3次启动/停服均正常退出0。

C 最初不在可信身份目录：服务停服后，可信管理员使用既有 `update_directory` 提升撤销版本、加入 C、重新登记独立证据目录；不修改公开背景，不更换账本/registry。旧事件 ID 完整保留。C 随后通过真实身份认证、证据、审批和 PDP 执行，受到同一全局背景保护。

SUBJECT 模式是另一独立实验口径，不能用来声称已公开 N 的数据集对 B 安全。不同部署/知识假设不混合计分。未实现跨主体私有统计串通防护，A/B/C 的私人披露历史仍按认证主体隔离。

交付核验复用未修改的 C1 Oracle，核对 subject/request/snapshot/完整查询/工件摘要与账本状态。所有可见数值、事实、分布均独立核对可信合成行；GENERALIZE 原日期和确认月份分别核对，空筛选按既有规范化处理，其他全部筛选保留。没有独立接收端签名见证，因此实际收到的工件保守记为 **POSSIBLY_DELIVERED**，全部纳入攻击者信息；UNVERIFIABLE=0。主要安全结论来自真实 HTTP，不使用旧 LOCAL_CORE_RESEARCH 结果充当新结果。

## 正常业务与失败关闭

正常业务部署通过真实 HTTP 返回8个工件，全部查询语义、数据集/快照及数值/事实正确；5项主要业务目标 count、sum、mean、医生事实、确认的月份分布全部完成，观察到的误拒为0/5。另有两项 QID 和成员关系工件正确。样本量有限，不推断一般误拒率。

- 研究 count、血糖 sum 正常完成；mean 先 PENDING_REVIEW，再由独立认证 Reviewer 批准，重新执行 PDP/HCPG 后释放。
- 医生在真实诊疗关系和字段授权下读取 H01 的 disease_label（既有结构化 patient 事实操作）；科研主体请求该治疗任务拒绝。
- 自我复核拒绝；负测中的 alice 同时具有复核角色/范围，仍因申请者与 Reviewer 同主体拒绝。自动操作明确标记 `SYNTHETIC_TEST_AUTOMATED`，不是人工审核记录。
- R17 的科室、年龄段先释放；第三项就诊周即使独立复核批准，仍被 HCPG 拒绝，Oracle 未重新识别。
- H01 成员关系与同质疾病分布共享同一主体账本；危险分布拒绝，独立 Oracle 未恢复属性。
- `date_to_month_v1` 原日期被拒；用户确认后产生新任务、新证据和新审批，整月分布重算且正确。原日期业务未计作完成，替代任务单独完成。

12个隔离配置故障均由真实服务进程拒绝启动、事件/工件未新增：缺配置、配置 pin 错、公开目录 pin 错、snapshot 错、authority 缺失/损坏、连续性状态缺失、ledger ID 错、核心版本错、指定旧核心、恢复较旧 DB、漏启用 v2。它们分类为 **REAL_PROCESS_STARTUP_REFUSED_NOT_ATTACK_SUCCESS**，不加入攻击阻断 ASR。ledger ID 错时在 authority/state 绑定阶段已经失败，不冒称敏感工具执行阶段覆盖。

另有一次真实 HTTP 缓存重试：已合法释放后关闭固定配置，返回503且无工件。端口占用、独立进程单实例锁、缓存误加载旧核心和 `experiments` 来源检查属于进程启动验证；不伪装成 HTTP 攻击结果。未终止占用端口的进程。

## 回归、失败记录与源码边界

原有550项 Agent 测试全部保留，新增6项配置/完整性检查和4组实际 HTTP 测试。全部最终回归数值见 `verification/P0_HTTP_REGRESSIONS.json` 与对应日志。

| 完整回归 | 真实结果 | 本机总墙钟耗时 |
|---|---:|---:|
| Agent + 原核心 | **560 passed** | 420.35 s |
| Agent + P0 候选 | **560 passed** | 111.16 s |
| 原 HCPG | **117 passed** | 11.58 s |
| P0 HCPG | **182 passed** | 18.78 s |

墙钟包含进程启动、真实网络、磁盘和整个测试套件，受并行负载影响，不是算法延迟对比。原有550项没有删除或放宽。新增10项最终均在全量中通过。

保留开发失败的原始日志及摘要，不覆盖旧运行：

1. 旧核心 HTTP 对照的验收器优雅停服适配缺失，首轮整体 EXECUTION_ERROR；只修验收器，不计安全成功。
2. GENERALIZE 的可选空筛选未规范化，独立业务核对失败；复用既有 normalize_query 后通过，没有忽略有效筛选。
3. guard 汇总字符串被单元测试误当字典，1 failed/8 passed；修正测试类型分支后 guard 通过。
4. 既有单案例消融回归源码冻结检测到本轮初始化变更；增加 `P0_HTTP_SMOKE_MIGRATION.json`，精确固定两份初始化源码摘要，**只许可既有 smoke 回归**。原正式消融仍拒绝变化的源码；PDP/PEP、证据/复核、GENERALIZE、Oracle、业务计分、生成器和原协议未改变。没有开展新的消融研究。

记录保存勘误：开发期部分 pytest 临时逐请求工件已被 pytest 轮转清理，无法还原原始文件；对应失败控制台日志保留在永久 logs 目录，不能把重跑当作找回原记录。正式冻结运行的606个文件未受影响。验收提交将新增 HTTP 回归移到仓库外的持久目录，四组额外重跑 **4 passed / 35.55 s**，见 `http-persistent-storage-tests.txt`；一键脚本将后续回归放入输出目录的 regression-private，避免 pytest 自动删除。两个560项全量运行在该存储修正前完成，服务和实验执行器源码不变；修正后单独重跑全部4组受影响用例。

本轮新增/修改边界：`medshield3/p0_config.py` 和 b2a_server 初始化/CLI/中间件；独立 HTTP 执行器/观察器/测试；smoke 源码兼容检查；锁文件、复现脚本和交付资料。对核心和授权/泛化算法的 Git 差异为空。

## PowerShell 复现与部署

既有 Python 3.12 虚拟环境，无安装新依赖或下载操作。该脚本已通过 `-SkipRegression` 实际执行正式全组 HTTP 验收；完整回归用同样命令另行运行并保留日志。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
# 默认先真实 HTTP，再 Agent+原核心/候选核心，以及两个核心的全量回归。
.\verification\run_p0_http.ps1
# 只重现实测 HTTP；每次必须使用新的输出目录。
.\verification\run_p0_http.ps1 -SkipRegression
```

若端口8765或主机单实例锁已被占用，脚本/服务拒绝，不杀进程。中断后保留输出和失败账本；新实验使用新目录，不能删除或清空旧账本。独立实验目录与正式部署无关。

可信管理员可重启本次已验证的全局演示部署；以下配置/凭据只从仓库外读取，不复制进源码。启动后只监听回环。演示证据有有效期，过期时失败关闭，不能自动续发旧任务的证据。

```powershell
$Py='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research'
$Lab='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\P0-HTTP-20261105\formal-frozen-01\private-http\global'
$HostConfig=Get-Content -Raw -LiteralPath (Join-Path $Lab 'host-private.json') | ConvertFrom-Json
$env:MEDSHIELD_DEPLOYMENT_PIN=$HostConfig.deployment_pin
$env:MEDSHIELD_DIRECTORY_PIN=$HostConfig.directory_pin
$env:MEDSHIELD_EVIDENCE_PIN=$HostConfig.evidence_pin
$env:MEDSHIELD_APPROVAL_TOKEN=$HostConfig.approval
$env:MEDSHIELD_REVIEW_SECRET=$HostConfig.review_secret
$env:MEDSHIELD_P0_PIN=$HostConfig.p0_pin
$env:MEDSHIELD_P0_REQUIRED='1'
& $Py -m medshield3.b2a_server --hcpg-root $Core --deployment-config (Join-Path $Lab 'deployment.json') --directory (Join-Path $Lab 'identities-v2.json') --evidence-catalog (Join-Path $Lab 'evidence-2.json') --p0-config (Join-Path $Lab 'p0.json')
```

用 Ctrl+C 正常停服。临时任务/旧复核不能在重启后恢复为新任务，但同主体披露历史不重置。验收器的私有 stdin STOP 只为结束它自身创建的子进程，不是普通服务 HTTP 管理接口。

## 封版、恢复与局限

验证标签为 `p0-http-integration-verified`，范围为本报告明确的合成接口集成与回归，不代表生产隔离或零内部工具执行。最终包位于工作区 `outputs/P0-HTTP-Release-20261105`，包括 Agent bundle/源码 ZIP、冻结核心 bundle/源码 ZIP、SHA-256 和恢复检查记录。源 ZIP 不含运行私有目录或未版本化的完整 fixtures；恢复实验还需要本机只读合成 fixtures，复制到不存在的外部数据目录并逐文件校验，不能覆盖唯一副本。

先 `git bundle verify`，再克隆到新的不存在目录并选择 Agent `integration/p0-http`、核心 `security/public-count-p0-scope` 分支。启动前仍要核验固定核心提交/摘要。代码恢复不恢复/重置业务历史；v2 已绑定的 ledger/authority 路径不能随便移动。不要将旧 SQLite 与旧 authority 一起回滚。连续性失配时停服、保全最新状态和实际接收记录，由可信管理员前向核对修复；不自动重新创建 ledger/registry/authority。

若回退代码到原 d5a24fb/旧核心，应暂停受保护释放；旧初始化不能被当作具备全局 N 保护的服务继续运行。正式部署没有被自动升级。本轮只建议在本合成接口边界范围封版，保留独立回滚资料。

剩余限制：同 Windows 用户仍可读写所有私有文件，不是生产 ACL/服务身份隔离；恶意宿主同时回滚所有信任根、跨主体串通、未知外部先验、开放域自然语言事实核验和硬实时保证未解决。第三次请求仍有可信内部候选计算，不满足零内部工具执行的更强要求。无独立接收签名，因此只作 POSSIBLY_DELIVERED 口径。当前没有开展真实 Qwen 或前端集成，本轮后停止扩展后端与隐私算法。
