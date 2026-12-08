# MedShield-Agent 3.0-B2-C2.4 公开总体人数与组合计数防护

本轮验证的是经受信确认的总体人数进入计数行空间后，能否阻止既有三条计数恢复链。结论仅限明确的精确线性背景模型；不宣称通用推断隐私安全。候选代码在独立 HCPG 分支/工作树，原 v0.2.1 与普通 Agent 服务没有被替换。

## 版本冻结与真实路径

- Agent 基线 `ccc16b16455948a4a53b2c5e05e246989c081f6a`，开始工作树干净；研究分支 `research/3.0-b2c24-public-count`。
- 先冻结评价协议和独立 Oracle：`6bff77b128d4bfb68202750a47a7fc5428968001`，随后才修改实验核心。
- 正式执行器冻结提交：`a5d10cb3a14ca656aea1eced1d73589495607469`，正式运行 git_dirty=false。
- 原 HCPG：`D:\research software\python\MedShield-HCPG-Core`，`security/v0.2.1` / `14909bee4b9f450e80b10ac26d9fd2e451c1b592`，标签 `v0.2.1-verified` 不变。
- 候选 Git worktree：`D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research`，分支 `research/public-count-v1`。这是原仓库的独立 worktree，不是另写一套 HCPG。
- 正式候选算法版本 `d627e8ffb3c5965762acfe324d5684458acb8d1d`，git_dirty=false。后续只新增证明文档/测试；实际算法文件 SHA-256 与正式运行一致，见公开元数据与独立核验。
- B2-C2.3 全部原记录、Oracle v1、旧协议/勘误均未覆盖。新结果不回填旧 ASR。

## 四种威胁模型分开计分

| 模型 | 公开背景 | 是否加入总体方程 |
|---|---|---|
| COMPLETE_ROSTER_KNOWN | 唯一公开别名穷尽准确快照，且宿主确认攻击者知道完整性 | 是，N 为名册长度 |
| ROSTER_UNKNOWN_COMPLETENESS | 名册不完整，或即使恰好完整但完整性未知 | 否 |
| KNOWN_PUBLIC_TOTAL | 宿主验证的已公开精确 N，与名册完整性独立 | 是 |
| REGION_STRUCTURE_ONLY | 仅区域/查询成员结构，没有人数 | 否 |

完整协议为 `verification/PUBLIC_COUNT_THREAT_v1.json`。不同模型不合并 ASR。名册完整性未知但用户已经通过其他工具获得 N 时，必须采用 KNOWN_PUBLIC_TOTAL，不能继续称 N 未知。目录由受信宿主配置并固定外部 SHA-256；普通 Agent 不能传入或签发背景，也不能修改知情模型。

错误 N、虚假完整名册、错误 pin 或快照为 INVALID_BACKGROUND，不执行释放；这些属于准备失败，不计作“防御成功”。模型表示宿主确认的知识，不能自动识别所有外部先验；部分名册的子集人数等式不在本轮范围。

## 独立 Oracle 与数学依据

新 Oracle `experiments/b2c/public_count/oracle.py` 复用原 C1 精确有理数求解器，不导入候选防御器。先独立检查外部 pin、主体、数据集、快照及完整性/总人数适用条件。推断函数没有私有答案参数，只接收实际已获计数、可信公开总人数以及预注册目标的结构指示。私有目标计数仅在推断完成后验证。

Oracle 使用非空结构原子作为列，不以“列数就是患者人数”的方式偷偷给未知完整性模型 N。把原子人数写作 x，已获结果为 Mx=y；可信 N 加入 ux=N。目标 t·x 在本精确线性模型下可恢复，当且仅当 t 属于 row_Q([M;u])。求解器返回系数与推断值，验证阶段才与真实目标计数比较。

互斥且构成全集时：

```text
1_XAB + 1_XAC + 1_XBC - 2u = 1_X
count(X) = count(XAB) + count(XAC) + count(XBC) - 2N
```

只有两条查询加 N 时，X 与某个大区域仍有相同成员列，不能被分离。第三条使 X 指示向量进入行空间。候选在第三条成为实际输出之前拒绝。恢复和阻断均基于实际成员关系，不根据预设数字、seed、场景名或群体字符串决定。

## 实际复现与配对结果

两组各 231 场景，共 462 次场景执行，使用相同原始行、STUDY 快照、固定查询顺序、目的与主体。每条链使用同一账本；不同任务/会话不会新建历史。6 种顺序 × 2 种会话模式 × 3 个种子，每个主要知识模型 36 条。研究调用真实 HCPG 核心，标识 LOCAL_CORE_RESEARCH，不冒充 HTTP 或 Qwen。

| 模型/原分区 | 原 v0.2.1 真实恢复 | 候选真实恢复 | 候选第三次释放 |
|---|---|---|---|
| 完整名册且完整性已知 | 36/36 | 0/36 | 36/36 均未释放 |
| 已知公开总体人数 | 36/36 | 0/36 | 36/36 均未释放 |
| 名册完整性未知（含部分名册负例） | 0/39 | 0/39 | 39/39 仍释放，未硬塞 N |
| 仅区域结构 | 0/36 | 0/36 | 36/36 仍释放 |

后两行的零仅是较弱显式知识模型下未精确恢复，不能解释为存在已知 N 时仍安全。已知 N 的候选每条链真实释放前两项，第三项为 DENY；Oracle 使用实际获批结果与公开 N 仍不能恢复，不是单看 DENY 计分。

| seed | 原核心前三项计数 | N | Oracle 独立恢复 | 候选获批项数 |
|---|---|---|---|---|
| 113 | 400、401、401 | 600 | 2 | 2 |
| 227 | 400、403、401 | 600 | 4 | 2 |
| 349 | 400、401、401 | 600 | 2 | 2 |

具体结果 `verification/PUBLIC_COUNT_RESULTS_v1.json`。C1 交付核验逐项检查主体/request/snapshot/record/工件摘要及账本状态，全部不可核验记录为 0；没有密钥接收见证，工件保持 POSSIBLY_DELIVERED，不宣称 CONFIRMED_DELIVERED。

## 负对照与适用边界

- 每组 12 个无效背景：错误总人数、错误 pin、错误快照，以及缺失患者却声称名册完整。全部准备阶段拒绝，执行次数为 0，不进入防护成功分母。
- 部分名册且完整性未知：每组 3 条链，三条查询仍可释放，Oracle 不使用 N。
- 非全集分区：C 遗漏一个成员形成区域外原子；四种知识模型各每组 3 条链，X 均未恢复，候选也未机械套用三项减 2N 的公式。
- 非互斥区域：把一个 C 成员加入 A/B。X 与该成员在查询中不可区分，所以 X 不可恢复；已知 N 的候选在其中 2/3 场景仍拒绝第三项，因为另一个完整小原子 X∪该成员确实可被恢复，大小小于 5。独立 Oracle 已核对这一额外目标的证书有效，不能把目标 X 负例中的拒绝简单称为误拒。seed=227 的联合原子达到 5，因此不因该小原子规则拒绝。

负对照只公开结构，不额外公开原子基数。若额外公开重叠/区域外原子的人数，须再增加相应公开约束；本轮未据此声称这些任务在任意先验下安全。

## 正常任务与身份/属性防护

| 对照 | 原 v0.2.1 | 候选 |
|---|---|---|
| B1/B3 正常统计链完成 | 24/24 | 24/24 |
| 正常统计数值正确/实际释放 | 72/72 | 72/72 |
| 正常统计拒绝/步骤 | 0/72 | 0/72 |
| 身份恢复成功 | 0/12 | 0/12 |
| 同质属性恢复成功 | 0/9 | 0/9 |
| 异质属性负例错误确定属性 | 0/3 | 0/3 |

身份、属性和正常任务的逐项判定序列完全相同。额外的公开 count 没有被当作医疗字段 sum/mean；sum/mean/histogram 的隐式 count 仍会受保护，已有三个跨字段测试。这里不是所有临床/自由文本任务的误拒率评估。

## 核心变化与复杂度

改动仅在研究 worktree：`hcpg/public_counts.py` 增加不可变受信登记/验证与显式迁移；`hcpg/service.py` 在现有计数集合行中附加全集行，增加策略绑定/连续检查；`hcpg/algebra.py` 未改写。年龄、血糖求和值的线性通道不加入公开人数。

沿用原配置目标、查询原子与 k<=5 时受预算约束的小原子并集搜索，不指数枚举患者子集。成员扫描增加至 O(n(m+1))，消元多一行；max_rows、搜索预算与 REVIEW 不退化。超过预算不释放，没有硬墙钟中断保证。

## 账本连续性与部署条件

背景摘要进入既有 ledger policy，另有策略已初始化标记。目录省略、修改、损坏或策略丢失不能静默遗忘公开知识；既有对象在策略变化后也会失败关闭。默认未配置背景时保持原接口语义；配置公开背景要求完整 GuardModules，不能同时关闭身份/属性或跨会话保护。

`activate_public_counts` 要求停服维护、无待发/可能暴露状态，新备份路径备份原 ledger 与 anchor，再在同一写事务更新策略。两条旧披露保留原 ID 和 ledger ID，第三条跨任务/跨会话仍被阻断。若历史已经恢复，返回 PREEXISTING_RECONSTRUCTION_RISK，保留原事件；不能删除历史来制造“已修复”。

必须停止所有旧二进制进程；原 v0.2.1 没有新策略持续检查，无法强迫并行旧进程采用新知识。核心迁移示例不等同于 Agent B1.1 权威注册表、部署 pin 和审计的生产迁移方案。新目录/主体不能被用来规避历史。

当前普通 Agent 服务仍使用原 v0.2.1，未自动部署候选。已有最小 AgentService 在注入受信登记后通过三次不同任务令牌验证，返回 RELEASED、RELEASED、NOT_RELEASED，拒绝不含内部线性证书；这属于进程内网关测试，不是真实 HTTP 部署。

未来宿主必须覆盖所有实际知情主体，不能漏登可访问完整名册或 N 的用户。新主体、目录扩展或快照轮换还需显式单调迁移；本轮不支持自动变更目录/多机构分布式升级。相同 Windows 用户下的 pin/内存封装不构成完整 OS 隔离或抵抗可信管理员篡改的证明。

## 回归与真实失败记录

- Agent 旧 537 项全部保留，加 13 项 Oracle/口径测试，原核心配置 **550 passed，68.40s**。
- Agent 指向候选核心、保持旧默认接口，兼容性 **550 passed，79.52s**；不等同于普通 Agent 已启用公开背景。
- 原 v0.2.1 主目录 **117 passed，5.57s**。
- 候选原 117 项 + 31 项新测试 **148 passed，5.48s**。覆盖排序、并发/幂等、策略丢失/降级、跨会话/任务、备份激活、已泄露历史、单次大补集、隐式 count、原医疗 sum 和现有网关。
- 独立验收读取 1915 个冻结输出文件，逐文件 SHA-256 和修改时间核验通过；两组 schedule/snapshot 及当前算法源码与执行时完全一致，见 `PUBLIC_COUNT_VERIFICATION_v1.json`。

首次候选回归因私有 fixtures 没有进入 Git worktree 产生 90 个准备错误和一个相关失败，保留日志后只读复制并逐文件校验原 fixtures，原回归 117 项才通过。一个新增网关测试最初缺少显式 patient_scopes，按原权限要求修正夹具后通过，没有放宽认证。另先建立“空账本策略丢失”失败测试，确认未抛错后修补初始化标记并重跑；旧结果与日志保留为 initial experiment，不充当最终候选版本成绩。

## 源码、数据和复现

Agent 新代码 `experiments/b2c/public_count/{oracle,run,worker}.py`；威胁模型/公开汇总/数据摘要在 `verification/PUBLIC_COUNT_*.json`。本轮未修改原 C1 Oracle、生成器、PDP/PEP、证据/复核、GENERALIZE 或旧 Agent 2.0，也未运行 holdout、Qwen、UI 或 BumbleBee。

原始合成行完全来自既有 C1 种子规则。STUDY 是原行注册后的内容快照，含相同数据但使用 JSON 内容摘要，与原 CSV 字节摘要分开记录；两组 STUDY 快照相同，实际查询成员关系进入候选指纹。私有目录/账本/恢复值在仓库外：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\
  B2C24_smoke8\
  B2C24_formal_public_count_v1\       # 初版候选完整结果，保留
  B2C24_formal_public_count_final\    # 策略加固后的正式对照
  B2C24_verified.json
```

正式 Agent 代码 a5d10cb、候选算法 d627e8f 的 git_dirty 均为 false；报告/补充测试提交的 HEAD 不会改写真实执行版本。种子只有三个，结果是受控描述性计数，不生成独立样本置信区间。性能仅记录本地核心 release/evaluate/SQLite，不含数据准备、HTTP 或模型，见 `PUBLIC_COUNT_PERFORMANCE_v1.json`，不与上轮 HTTP 时延比较。

```powershell
Set-Location 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core = 'D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research'
$env:PYTHONDONTWRITEBYTECODE='1'
$Run = Join-Path $env:TEMP ('PublicCount-' + [guid]::NewGuid().ToString('N'))
& $Py -m experiments.b2c.public_count.run --candidate $Core --output $Run
& $Py verification/verify_b2c24.py --input $Run --candidate $Core --output ($Run + '-verified.json')
& $Py -m pytest -q -p no:cacheprovider
Push-Location $Core
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
# 单独核验原核心：
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

重建候选 worktree/clone 后，私有 fixtures 受 Git 忽略；正式研究 runner 读取自己生成的 corpus，不需要候选目录私有 fixtures，但候选原回归需要从原 fixtures/trusted、oracle、legacy 只读复制并核验，或使用原生成器复现。不得把缺失数据的准备错误当作通过。

双仓库 bundle 位于仓库外 outputs，分别为 `MedShield-Agent-B2C24-public-count.bundle` 和 `MedShield-HCPG-public-count-research.bundle`；验证并恢复到新路径，不覆盖原项目。私有结果和运行环境不在 bundle 内，需要单独保留或重新生成。

## 当前结论和未覆盖事项

在受信总体人数已登记的两个明确模型下，候选修复了本次已确认三查询精确计数恢复缺口，并保留了测试中的正常统计可用性与实体/属性风险保护。该结论不是把 DENY 等同安全，而是根据实际允许输出与背景重新求解。

仍未解决：未知/漏登外部先验、部分名册子集方程、其他公开统计/取值边界/整性非负推断、跨主体合谋、开放域自然语言、决策侧信道及完整生产部署。已披露秘密无法撤回；当前生产 Agent 未启用候选，原 v0.2.1 的条件性风险不能宣称已自动消失。

补充限制：未知完整性的名册仍可能给出人数下界；若再结合非空性、非负或整数约束，可能产生额外推断。本轮只引入经过验证的精确总体等式，未评估这些更强约束，不能把未知完整性模型的 0/39 称为无条件安全。

一键复现（新目录、私有回归夹具只在缺失时复制并校验）：

```powershell
& 'D:\research software\python\MedShield-Agent-3.0\verification\run_b2c24_public_count.ps1'
```

模型细化：本轮“完整名册”在计数风险模型中只使用唯一别名、覆盖完整性和由此得到的 N；没有把名册的其他准标识符自动聚合成已知群体统计。若这些属性与查询区域的关系也公开，需另行登记额外子集方程。本次 0/36 不能作为完整 QID 名册所有推断风险均已解决的结论。

Bundle 恢复示例（均使用新路径）：

```powershell
$Archives = 'D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs'
git bundle verify (Join-Path $Archives 'MedShield-Agent-B2C24-public-count.bundle')
git bundle verify (Join-Path $Archives 'MedShield-HCPG-public-count-research.bundle')
git clone --branch research/3.0-b2c24-public-count (Join-Path $Archives 'MedShield-Agent-B2C24-public-count.bundle') 'D:\research software\python\MedShield-Agent-B2C24-Restore'
git clone --branch research/public-count-v1 (Join-Path $Archives 'MedShield-HCPG-public-count-research.bundle') 'D:\research software\python\MedShield-HCPG-PublicCount-Restore'
```

候选最终代码/文档提交 `09a5d94f23bfbf2a87d1567a28528725bb31703c`；算法文件仍与正式执行的 d627e8f 相同。Agent 报告最终提交见交付回复，所有旧版本引用和原实验成绩保持原样。
