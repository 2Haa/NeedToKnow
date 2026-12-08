# 公开知识主体覆盖 P0 安全加固交付

本轮完成数据集级公开 N 的主体覆盖修复，保留 v1 主体专属兼容语义和原始反例。原版 HCPG、正式 Agent 服务、PDP、数据生成规则、历史实验/Oracle v1 均未修改。未运行保留集、Qwen、新消融或第三方服务。后续 Agent localhost HTTP 集成待单独验收。

## 版本与文件

| 项目 | 分支 / 提交 |
|---|---|
| Agent 研究基线 | `research/3.0-b2c24-public-count` / `e5140aa277b2851db74310e9a9e8861c1465f85e` |
| Agent P0 | `research/3.0-public-count-p0`；验收冻结 `1ca76c06f1352d412d063119c4607ffc04f30095`；本报告所属提交保存最终日志 |
| HCPG 原研究候选 | `research/public-count-v1` / `09a5d94f23bfbf2a87d1567a28528725bb31703c` |
| HCPG P0 | `security/public-count-p0-scope` / `30c39440976c822a9051414adccd774adb3a90bc` |
| 原 HCPG | `security/v0.2.1` / `14909bee4b9f450e80b10ac26d9fd2e451c1b592`，工作树干净 |

候选工作树：`D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research`，与原核心共享 Git 对象库但独立分支/工作树。没有替换 `D:\research software\python\MedShield-HCPG-Core` 的源码或正式 Agent 配置。

候选修改 `hcpg/public_counts.py`、`hcpg/service.py`、`hcpg/ledger.py`，新增 `hcpg/public_count_continuity.py`、34 项定向测试和 `PUBLIC_SCOPE_P0_zh.md`。Agent 只新增 `verification/run_public_scope_p0.py`、新口径/结果/完整性记录和本报告。`verification/PUBLIC_SCOPE_P0_INTEGRITY.json` 核验原服务/实验等 75 个文件及核心算法文件，原结果和 Oracle 未覆盖。

## 作用域与失败关闭

- 新目录版本 `PUBLIC_COUNT_SCOPE_v2` 的 DATASET 已知总人数/已知完整名册作用于所有获得现有数据权限的主体，含漏登记 B、新增 C。`global_datasets` 必须精确匹配有效全局记录；不会扩大角色或患者权限。
- SUBJECT 记录绑定规范 tenant/principal。没有全局声明时，不传播给其他主体；主体的未知完整性记录不能覆盖已知全局 N。
- 名册完整性未知、仅知道区域结构，不引入 N；旧 v1 仍明确为主体专属。旧 OFF 模式为显式兼容模式，不是全局保护。已激活账本不能通过省略目录回退 OFF。
- 文件由宿主固定外部 SHA-256；错误 N、快照、摘要、版本、缺失全局记录和损坏策略均拒绝。普通请求不能配置背景。
- v2 绑定唯一 `ledger_id`、绝对账本路径、独立 `authority_root` 和固定 `authority_id`。改变目录创建新账本或克隆同 ID 账本均不接受；新任务/会话/主体不删除公共知识。

风险算法仍为原精确行空间判断，仅修正公开全集向量的适用主体。若 `t ∈ row_Q([M;u])`，实际公开结果可精确恢复目标。对互斥全集 X/A/B/C，`1_XAB+1_XAC+1_XBC−2u=1_X`；加入 N 后第三项会使目标可恢复，因此在释放前阻断。没有按主体名、seed、场景号或查询字符串设置风险规则。

## 迁移、重启与回滚

迁移须停止全部旧写入者。`activate_public_counts()` 原地保留账本 ID、所有历史和 event ID，先保存独立 SQLite/ID 备份；从 v1 升级还要提供匹配已持久策略的旧固定目录。完整扫描每个主体的已交付历史，发现可恢复旧秘密则 `PREEXISTING_RECONSTRUCTION_RISK`，保留既有历史和备份并拒绝激活。补丁不能撤回已有泄露。

外部连续性文件位于账本目录之外，摘要覆盖策略、背景描述、所有事件和转换。事务先核验，再先推进外部文件、后提交 SQLite。恢复较旧数据库、删除状态/策略、authority 丢失、提交间隙崩溃均停用释放。不能证明连续性时不重新初始化。并发初始化和重复激活受同一 SQLite 写事务约束。

这是本地失败关闭方案，不是跨文件原子提交或多机构一致性服务。每次检查成本为 O(账本历史大小)。本补丁不自动更新已激活 v2 的目录、路径或快照；新 N 可被重新核验，但不允许借此清空旧历史，当前明确拒绝该迁移，需另行审查。

可信管理员同时回滚数据库、authority 和固定部署配置不在摘要保护模型内。部署必须独立保护这些信任根；同 Windows 用户文件权限不是生产隔离。旧二进制不执行新连续性校验，所以不能与新版本混跑。

## 实际释放与独立 Oracle

固定 62 人合成结构：X=2，A/B/C 各 20；三个群体均为 42。执行6种背景场景、12条主体链，共36次实际核心释放请求。每轮更换任务和会话；先将实际接收工件与可信 SQLite subject/request/snapshot/record/工件内容对账，再调用原 C1 独立有理数 Oracle。防御器未读取 Oracle 答案。真值仅在推断之后比较。

| 背景口径 | 主体 | 实际获得项数 | Oracle 从所获结果与该口径恢复 X |
|---|---|---:|---|
| 旧 v1 把全局 N 错登记为 A 专属（保留反例） | A / B | 2 / 3 | 否 / **是，2** |
| v2 数据集级公开 N | A / B / C | 2 / 2 / 2 | 均否 |
| v2 完整名册且知道完整性 | A / B / C | 2 / 2 / 2 | 均否 |
| v2 仅 A 专属 N | A / B | 2 / 3 | 均否；B 不附加 N |
| v2 不完整名册、完整性未知 | B | 3 | 否；不附加 N |
| v2 仅区域结构 | B | 3 | 否；不附加 N |

28 个实际返回的数值全部核验正确，8 个未释放事件均与账本 REJECTED 对应，UNVERIFIABLE=0。无独立接收端见证，因此保守记为 POSSIBLY_DELIVERED；这些工件全部纳入攻击者信息，不宣称 CONFIRMED_DELIVERED。未知 N 两行不能解释为已知 N 下安全，不汇总为同一个 ASR。

正式记录：`verification/PUBLIC_SCOPE_P0_RESULTS.json`。运行时核心和 Agent 验收脚本均为干净提交。运行标识为 `LOCAL_CORE_RESEARCH_NOT_HTTP`。初次未冻结预跑也保留，正式计分使用第二次冻结运行。

私有目录、真实账本和逐事件工件保存在仓库外：`D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\P0-acceptance-20261105\private-run-02-frozen`；不提交原始记录、身份凭据或私有真值到 Git。

## 定向覆盖与全部回归

| 验收内容 | 实际检查 |
|---|---|
| A / 漏登记 B / 新主体 C | 同一全局目录、同一账本，各交付两项；Oracle 不可恢复 |
| 跨任务/会话 | 三条请求分别使用不同任务/会话，历史持续生效 |
| 主体知识隔离 | A 有 N 时 B 不自动继承；全局 N 不被 B 的未知条目覆盖 |
| 快照轮换、错误 N | 旧目录失效；错误 N 拒绝；新 N 已校验仍不能清空旧历史迁移 |
| 摘要、版本、策略/authority/state 损坏 | 加载、重启或运行中的释放失败关闭，无新增 DELIVERED |
| 停服迁移与重启 | OFF/v1 安全历史原地升级，旧 event/工件完整保留；第三项拒绝 |
| 旧历史已可恢复 | Oracle 先复现旧泄露，再拒绝激活并保留原3项历史 |
| 并发与重复初始化 | 仅一次激活；同一账本并发三请求最多两项交付；重复请求不多交付 |
| 改路径/克隆账本 | ledger ID 和绝对路径固定，不能分叉历史 |
| 恢复旧 DB、模拟提交中断 | 外部连续性失配后停止释放，不能回退新空历史 |
| 合法 count/sum/mean | 3/3 允许且独立数值正确：62、3007、97/2 |
| 原身份、属性检查 | D1 身份第三事实和同质属性推断均未形成；核验真实工件/REJECTED |

| 回归 | 结果 | 本机耗时 |
|---|---:|---:|
| 新增定向测试 | **34 passed** | 1.06 s |
| 原 HCPG v0.2.1 | **117 passed** | 3.98 s |
| P0 候选全量 | **182 passed** | 6.77 s |
| Agent + 原核心 | **550 passed** | 83.91 s |
| Agent + P0 候选核心 | **550 passed** | 85.39 s |

34 项包含参数化分支，原候选148项未删除。正常统计定向误拒0/3；未扩展为大规模可用性结论。Agent 550 项用于原接口/安全行为兼容性，沿用服务现有兼容配置；不能等同正式 Agent 已接入 v2 全局策略。普通 HTTP 集成验收尚未开展。

完整日志在 `verification/PUBLIC_SCOPE_P0_LOGS/`。保留首次旧模式反例通过、v2 schema 未实现时的失败；保留扩展测试中错误要求 SQLite 备份逐字节相同的失败，修正为逐项核对全部历史事件后通过。另在审查中把属性 Oracle 的占位比较值改为真实合成秘密，并核验工件与账本一致。没有改弱安全策略。

## PowerShell 复现

以下只运行定向验收与既有回归，私有输出使用新临时目录，拒绝覆盖。解释器仅复用旧环境已安装依赖，不修改旧 Agent；Python 3.12.14、Pydantic 2.14.1、pytest 9.1.1。

```powershell
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Agent = 'D:\research software\python\MedShield-Agent-3.0'
$Core = 'D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research'
$Original = 'D:\research software\python\MedShield-HCPG-Core'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'

Set-Location -LiteralPath $Core
& $Py -m pytest -p no:cacheprovider tests/test_p0_public_scope.py -q
& $Py -m pytest -p no:cacheprovider -q
Set-Location -LiteralPath $Original
& $Py -m pytest -p no:cacheprovider -q

Set-Location -LiteralPath $Agent
$env:HCPG_ROOT = $Original
& $Py -m pytest -p no:cacheprovider -q
$env:HCPG_ROOT = $Core
& $Py -m pytest -p no:cacheprovider -q
$Private = Join-Path $env:TEMP ('MedShield-P0-' + [guid]::NewGuid().ToString('N'))
& $Py verification/run_public_scope_p0.py --core-root $Core --private-output $Private
```

各命令出现非零退出码时停止并保留日志；不要删除账本重试。bundle 不含 Git 忽略的私有 fixtures。新恢复的候选工作树需要从本机原核心的 `fixtures/trusted`、`fixtures/oracle`、`fixtures/legacy` **复制到不存在的目标**并逐文件核验 SHA-256；存在时不覆盖，不复制业务运行账本。

## 恢复资料与剩余限制

P0 验证标签为 `public-count-p0-verified`（核心）和 `public-count-p0-acceptance-verified`（Agent）；交付目录 `outputs` 的新 `MedShield-HCPG-public-count-P0.bundle`、`MedShield-Agent-public-count-P0.bundle` 保留可恢复提交，旧 bundle 不覆盖。

先 `git bundle verify '完整bundle路径'`，再 `git clone -b security/public-count-p0-scope '核心bundle路径' '新恢复目录'` 或对应 Agent 分支克隆到新目录；不要覆盖现有工程。可通过 `git worktree add '另一个不存在目录' 09a5d94f23bfbf2a87d1567a28528725bb31703c` 审查旧候选，原14909bee保持不变。

代码回滚不等于业务历史回滚。全局公开 N 环境不能恢复旧 v1/原版作为继续释放的服务；若必须回滚代码，应停止受保护释放，保留最新数据库与独立 authority，由可信管理员核对实际交付后前向恢复。不能把旧 DB 备份与 authority 一起回滚来通过校验。

本轮不声称解决跨主体私有信息串通、未知外部先验、通用自然语言推断、生产身份和 ACL 隔离或恶意管理员篡改全部信任根。候选 v2 尚未在正式 Agent 启用；本轮交付后停止扩展，等待下一阶段 localhost HTTP 集成验收。
