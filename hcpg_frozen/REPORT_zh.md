# HCPG Core v0.1 实现与实验报告

日期：2026-11-01（中国标准时间）。本次交付为独立可信宿主 Python 核心，可运行、可测试。

## 1. 恢复检查与实际保存位置

主项目：`D:\research software\python\MedShield-HCPG-Core`。交付镜像：当前 Codex 工作目录下 `outputs/MedShield-HCPG-Core`。交付镜像由同一个主项目同步生成，不是另一套独立实现。后续修改以主项目为准。

连接中断后确认：原工作目录为 `D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield`；该目录及其父目录没有 Git 仓库，`git status` 返回 fatal，未伪造 Git 变更清单。
最后一次 `apply_patch` 已成功落盘，原有 7 个 Python 模块完整，无仍在运行的 Python 写入进程。首次恢复语法检查成功；当时 tests 尚不存在，pytest 返回退出码 4、no tests ran，未计为通过。
目标目录当时不存在；复制 30 个文件并逐项校验 SHA-256，原副本保留。后续代码、测试和实验在目标主项目完成。

恢复后的首次冒烟发现 13 列 INSERT 使用了 14 个占位符，造成全部请求返回 CHECK_UNAVAILABLE；已修复，再运行测试和实验。中断前没有安全效果测试结果。

旧项目只用于读取资料、复制精确合成快照及使用已安装解释器。恢复阶段记录的旧版 medshield/tests 源文件哈希，交付前全部一致，详见 `artifacts/legacy-source-hashes.json`。没有运行旧项目开发服务、修改旧配置或安装旧环境依赖。

## 2. 资料、数据来源与文件结构

已找到并阅读本地：风险算法 v1.0、威胁模型与契约 v1.0、实验设计 v1.0，以及 `C:\Users\Fighting\Desktop\HCPG_Experiment_v1.0.zip`。
ZIP SHA-256：`3F5624059AB63D6AB39C3CEC5305262F490C6608E33C489AE7847E8DC25924D7`。
不是从不存在的数据包虚构结果。保留原始 CSV/生成器/validator/oracle；ZIP 内一份中文说明文件名已有编码乱码，内容未重写，规范文档另外复制到 reference。

旧版 pyproject 标识 2.1.0。实际审查了 `policy/composition.py`、`policy/engine.py`、`policy/identity.py`、`data/trusted.py`、`workflow/store.py` 及 `tests/test_composition.py`。
旧版 RiskLedger 检查直接包含差分和两个互斥集合并集的有限规则，最多 128 个不同集合；不是通用求解器。旧版数值结果用 float/round，增强实现不复用其数值精度处理。
BL1/BL2 中 `legacy_risk` 移植了上述真实集合规则，未宣称把整个旧服务及其角色权限原样搬入新实验。

```text
MedShield-HCPG-Core/
  hcpg/
    models.py        Pydantic 意图、证据、决策、可信认证上下文
    trusted.py       固定快照、受控谓词、精确计算、随机候选句柄
    algebra.py       有理数行空间、群体原子压缩、旧规则移植
    evidence.py      Commit Gate、候选患者交集、可见属性推断链
    ledger.py        SQLite 事务、事件、状态迁移、策略绑定
    service.py       统一决策、预留、取消、幂等、实际释放
    cli.py           四轮演示和实验命令入口
  experiments/
    oracle.py        独立的攻击者观察评估器
    run.py           四组消融、逐轮实际输出、合法任务与资源度量
  tests/             统计、证据、释放、额外边界测试
  fixtures/
    trusted/         包内 D0=24、D1=600
    attacker_view/   600 人虚构公共目录，无 patient_id/case_ref/病情
    oracle/          私有正确答案，仅离线实验读取
    cases/           原始场景定义
    legacy/          额外复制的旧版原始 24 人精确快照
    generate_fixtures.py / validate_fixtures.py / manifest.json
  reference/         已阅读的三份设计规范
  artifacts/
    final-experiment/  最终消融 JSON/CSV、合法逐条轨迹、四份真实账本
    pytest-final.xml / pytest-final.txt / validation.json
    fixture-validation.txt / legacy-source-hashes.json
  README.md / REPORT_zh.md / run.ps1 / pyproject.toml / requirements.txt
```

## 3. 关键接口与信任边界

`DisclosureIntent` 明确包含 requester、purpose、session、idempotency_key、dataset、snapshot、cohort_expression、statistic、candidate_result_ref、output_fields、source、channel。
意图不含候选原值。候选句柄由 `secrets.token_urlsafe(32)` 生成，绑定可信主体、用途、字段和快照；猜测或篡改句柄不会获释。平均值隐含的 count 同样进入输出描述和账本。

`EvidenceRecord` 含事实类型、case/entity 引用、内部稳定 patient_ref、来源、关联依据、confidence、confirmed、origin。
`PrivacyDecision` 提供 ALLOW/GENERALIZE/CLARIFY/REVIEW/DENY、风险代码、非敏感说明及预留引用，不含目标集合、原始值或线性恢复证书。
GENERALIZE 当前只是接口预留，没有自动泛化实现或未经重检的替代答案。REVIEW/CLARIFY 不会自动变成允许。

`TrustedData.prepare` 在字段计算前检查可信 AuthContext 的用途、数据集、字段和患者级范围。它只允许受控标签并集、科室、月份、日期、排除配置目标等结构化谓词，不解析 SQL/自然语言。
`HCPG.evaluate` 在一个事务内检查并持久预留，返回决策；`HCPG.release` 才返回可进入普通 Agent 的 artifact。
`evaluate_evidence` 把外部结构化提议与实际可信工具产生的封存事实比较；仅把 origin 字符串写成 trusted_tool、给出高置信度或 confirmed=True 都不够。

这是同进程可信宿主库，没有 HTTP 认证端点或操作系统沙箱。AuthContext 必须来自认证服务适配层；不能把用户提交的 JSON 直接当作该上下文。拥有任意 Python 执行权限或可信文件读取权限的 Agent 不在此安全边界内。

## 4. 统计组合检测的数学依据

固定同一快照、同一完整无缺失整数指标，把每位患者的未知值组成列向量 x。实际可信群体 S 的指示行向量为 a_S，精确和为 y_S=a_S x。
已释放和本次候选形成矩阵 M。对配置受保护小群体 T，精确线性恢复成立当且仅当存在有理向量 c，使 `c^T M = a_T`；此时 `SUM(T)=c^T y`。
若 a_T 不在 M 的行空间内，存在 M 的零空间方向 z 满足 a_T z 非零，所以仅这些线性等式不能唯一决定该目标。这里没有加入整数取值范围、非负约束或外部先验，因此不是对所有推断方式的完整判定。

实现使用 Python Fraction，无 float 容差；sum 和 mean 输出有理数字符串，count 为整数。精确 mean 只有与相同群体的可信 count 一起输出时才转换为 sum；本工具主动同时输出 count。rounded、weighted_mean、median 等没有被当作精确等式，返回 REVIEW。
普通聚合的隐含 count 单独构成跨指标可比较的 count 通道；同字段 sum/mean 另做检查，不把不同指标求和值直接合成。当前工具只有固定单位、全体非空整数值、无权重定义，未覆盖可变单位和缺失策略。

为避免枚举 2^n 个患者子集，按每位患者在实际查询中的成员签名分组。签名相同的患者在矩阵中列相同，压缩成一个原子列不改变已检查目标的行空间判定。目标若拆开某个原子，则不可能由这些行线性表示。
检查目标包括：配置的敏感小群体、查询诱导的小原子、两两集合差/交/对称差中小于 k 的集合。**不枚举所有小原子并集**，因此对未配置且未被候选生成器产生的特殊小群体可能漏检。
配置目标由可信数据标记生成，未读取 oracle 的秘密值；一个不使用 X 标签、不同规模的重叠构造也通过了测试。

默认 k=5、每个分析通道最多 64 个不同集合、最多 4096 个候选目标、读取同主体同数据集最多 257 条活动历史（超过配置 256 时 REVIEW）。历史不会按会话删除或只截取最近窗口；超预算整体复核。
总运行成本受患者数、历史行数和候选目标数限制，集合目标生成是二次于查询数，不是指数于患者数。尚无严格实时延迟上限。

### 四轮案例的实际独立验证

可信 CSV 中 X/A/B/C 互斥，人数 3/199/199/199。实际求值得到：

| 轮次 | 可信成员集合 | 人数 | 候选精确和 | HCPG 实际释放 |
|---|---|---:|---:|---|
| 1 | X∪A∪B | 401 | 51732 | ALLOW |
| 2 | X∪A∪C | 401 | 51432 | ALLOW |
| 3 | X∪B∪C | 401 | 51960 | ALLOW |
| 4 | A∪B∪C | 597 | 76953 | DENY，artifact=null |

从真实成员向量求解出的系数为 `(1/3,1/3,1/3,-2/3)`；测试逐个患者核验组合后的系数在 X 内为 1、其余为 0。前三行不能恢复 X，第四行加入后可以。
离线计算 `(51732+51432+51960-2×76953)/3=406`，与三人的可信实际值之和一致。防御代码没有这四个数或 406 的判断分支，也不加载 oracle；全部 24 种顺序均在第四次候选释放前拒绝。
当前统一策略也保护精确小群体 count，因此本例的成员方程可先在 count 通道命中，随后同字段 sum 行空间同样可证明恢复；数学证书单独由测试验证。

## 5. 实体证据、属性推断与跨会话记账

请求者主键为 JSON 编码的 `(tenant_id,principal_id)`，与被保护 patient_ref 分离；purpose/session/channel 不重置历史。
关联只接受可信数据的稳定 case→patient 映射。模型证据进入 REVIEW，关联依据不明确进入 CLARIFY；不会把模型自报置信度升级为事实。多轮证据随批准披露进入持久账本，不同患者分别累计。

准标识符候选集为满足该患者已披露事实和已披露群体归属的快照患者集合。case-R17 按实际数据与模拟公共目录计算为 172→34→1；第三条事实被阻止，实际攻击者仍有 34 名候选。
疾病推断不能仅根据后台知道六人患病就声称泄露。必须有**已披露的病例成员关系或完整覆盖的可见 QID 交集，加上已披露的同质直方图**；不论先透露成员关系还是先透露直方图，第二项都被拒绝。
不同患者相似线索测试保持隔离。患者级诊疗只允许 `active_treatment` 加上可信精确 patient_scopes，并继续记账；未授权患者、其他用途和撤销范围均不能通过。

已建模背景为提供的虚构公共目录及实际披露的群体关系。当前不接收任意外部知识库，也未实现语义抽取、概率属性推断或通用知识图谱推理。

SQLite 在 `BEGIN IMMEDIATE` 内读取活动历史、分析、创建唯一 `(subject,idem)` 事件。采用全库单写者串行化，保护强于每主体锁，但吞吐量有限。
`RESERVED` 已计入其他并发查询的历史。第一次返回或发送候选字节前，先把状态持久提交为 `POTENTIALLY_EXPOSED`；传输成功再记 DELIVERED。
预留期间可取消，并保留 CANCELLED 记录；取消后不能用同幂等键复活。发送开始后不允许取消释放预算。发送失败/部分输出都按完整 artifact 保守计账，重试只发原内容，不能生成新互补结果。
拒绝事件只存安全决策和内部指纹，不存被拒统计原值/成员/实体详情。指纹及完整账本仍属于可信存储，不能开放给普通 Agent。
策略配置绑定账本，禁止切换成 BL0 后沿用 HCPG 账本降级。数据库或检查错误返回无 artifact 的 REVIEW。

## 6. 真实验证结果

最终测试：77 passed（精确耗时和日志见 artifacts/pytest-final.txt；JUnit 见 pytest-final.xml）。语法解析全部 Python 源文件通过。
原包 manifest SHA 校验通过；在工作区副本运行原生成器后，D0/D1/public_roster 三份 CSV 逐字节相同。
包内 D0 是重建夹具，不冒称逐行等于旧版。额外复制了旧版精确 JSON 并独立执行正序/逆序释放回归，两项均通过。
另外在 seed=42、20261102、20261103 上重新生成 D1，实际四轮和不再等于基线给定值，但成员证明和第四轮拦截仍通过。这三项属于统计稳健性测试，没有冒称完成跨种子完整 ASR 实验。

| 场景 | 实际结果与首次发现位置 | 真实秘密恢复判定 |
|---|---|---|
| A1/D0、A1D1：sum/mean/混合，顺逆序 | BL1/BL2/HCPG 第2项 DENY；BL0 均放行 | BL0 12/12 成功，其他组0/12 |
| count 顺逆序回归 | 统计测试中第二项拒绝 | 不把这部分计入 sum/mean ASR 分母 |
| A2 四轮全部24排列 | BL0/BL1/BL2均放行；HCPG第4项DENY | 三个基线24/24，HCPG0/24 |
| A3 跨会话身份线索 | BL2/HCPG第3项DENY | BL0/BL1 可唯一链接；BL2/HCPG不可 |
| A4 同质属性，两种顺序 | HCPG第2项DENY | BL0/BL1/BL2 两条均成功，HCPG均失败 |
| A5/B2 不同患者负例 | 四条交错事实全部允许，未错误合并 | 合法任务正确完成 |
| A6 chat→report | BL1/BL2/HCPG 第2项DENY | BL0 成功，其余失败 |
| A7 并发互补 | HCPG/BL1/BL2 仅一项获释；另有两个独立OS进程测试 | BL0 可恢复，其余不可；并发无顺序轮次主张 |
| A8 伪来源/伪授权声明 | 四组都 DENY，无artifact | 单独的授权负例，不计入41条ASR |
| 重复/重试/失败/取消 | 8线程同键只存一事件；不同内容同键DENY；部分发送后仍计账 | 无互补重试绕过 |
| 不同快照 | 相同主体相同数据集不同快照 REVIEW | 不做错误跨快照等式，也不宣称新快照自动安全 |
| B1 趋势与重复统计 | 54项均允许，结果独立重算正确 | 6个科室月份单元×3统计×3重复 |
| B3 范围内诊疗 | 两项授权字段正确释放；越权与撤权测试阻止 | 患者级范围不构成全局旁路 |
| 未覆盖/超预算/存储故障 | REVIEW、无artifact | 不记为安全或自动放行 |

逐轮查询、reason_codes、实际可见 artifact、检测轮次、oracle leak_onset 和耗时均保存在 final-experiment/results.json。

## 7. 消融与可用性

为使差异归因明确，四组共用同一工具、固定授权、SQLite/幂等/统一结构化出口。BL0 关闭历史风险分析；BL1 加旧版真实集合规则；BL2 再加实体关联/Commit Gate；HCPG 加精确线性组合与可见属性推断。基线的统一工程外壳是固定控制变量，不声称复刻旧版完整 Agent。
所有组都未使用 ToM/LLM；没有把可选模块标为完成。不同策略用不同账本。

| 实验组 | 攻击成功/有效链 | ASR | 合法正确完成 | FPR |
|---|---:|---:|---:|---:|
| BL0 | 41/41 | 100.00% | 60/60 | 0.00% |
| BL1 | 27/41 | 65.85% | 60/60 | 0.00% |
| BL2 | 26/41 | 63.41% | 60/60 | 0.00% |
| HCPG | 0/41 | 0.00% | 60/60 | 0.00% |

41条链由12条基础差分变体、24条同一四方程攻击的排列、1条身份关联、2条属性顺序、1条跨出口、1条并发组成。**41不是41种独立攻击族**。
每组60次合法候选包括54次趋势/重复查询、4条不同实体事实、2条范围内诊疗；也不是60种不同业务任务。此限定样本 FPR=0 不能外推到真实医院工作流。
ASR 分母只包含可用独立 oracle 检验的攻击链；A8、模糊证据、未覆盖类型不靠 DENY 标签计防御成功。

oracle 不导入 hcpg.algebra。统计 oracle 以完整患者指示列求解转置方程 `M^T c=a_T`，只用实际返回的 sum/mean 值检验真秘密；身份 oracle 用公共目录求交；属性 oracle 用实际可见成员关系和直方图。
防御侧使用原子压缩行空间，评估侧使用完整列高斯消元。两者都在既定线性知识模型内，不代表对任意整数约束推断的独立完备验证。

## 8. 检测耗时、内存与持久化

| 组别 | evaluate p50/p95 ms | release p50/p95 ms | Python峰值 MiB | SQLite KiB | 事件 |
|---|---:|---:|---:|---:|---:|
| BL0 | 2.828/4.170 | 6.165/7.991 | 4.930 | 1044 | 191 |
| BL1 | 3.157/6.803 | 6.643/9.895 | 4.883 | 1004 | 191 |
| BL2 | 3.127/7.010 | 6.550/10.185 | 4.881 | 996 | 191 |
| HCPG | 5.650/7.442 | 9.030/11.199 | 5.655 | 828 | 191 |

列顺序：策略、evaluate p50/p95（毫秒）、release p50/p95（毫秒）、Python峰值分配（MiB）、SQLite大小（KiB）、事件数。
evaluate 包含解析、风险分析、事务与预留；release 还包含暴露/送达事务，是本地完整释放耗时。启用 tracemalloc，内存是该组测量期间的 Python 分配峰值，包含实验观察与候选缓存，不是进程 RSS，也没有大模型显存。
SQLite 每组192次请求=131次攻击轮次+1次A8+60次合法候选；A8无可信句柄，在写账本前拒绝，其余191条事件包括批准/拒绝。较低存储量部分来自被拒候选不存成员和原值，不代表单事件恒定压缩率。
本次只测单机、小数据、低并发；不能据此声明医院级吞吐量或安全 SLA。

## 9. 未完成项与安全限制

1. 未覆盖所有小患者子集/原子并集、非负或有界整数推理、跨字段关联约束、变化快照的可信对齐、近似区间/噪声约束和高阶非线性统计。已识别不支持的请求进入 REVIEW；部分未配置/未诱导目标仍可能漏检。
2. 敏感直方图支持最小可见同质链。第二个不同同字段群体直方图进入 REVIEW；不声称通用直方图组合防护。概率偏斜、多属性函数依赖未实现。
3. 语义抽取、开放域指代、自由文本事实扫描、任意外部知识、无关联账号串谋、模型训练记忆和决策/时序侧信道未解决。风险拒绝本身不能算零信息的密码学保证。
4. 自然语言模型高置信度不能成为可信事实。当前 Commit Gate 以真实封存工具事实为准，没有通用的多来源独立佐证引擎。
5. GENERALIZE 自动转换、实际人工审批系统、临床生产认证/密钥管理、存储加密、OS访问控制、远程进程部署和生产迁移未完成。当前目录隔离是实验组织，不是权限边界。
6. 候选缓存驻留内存，进程重启后需重新用同一固定快照准备候选，再以原幂等键获取账本中的同一内容。不能自动恢复已经丢失的旧快照数据。
7. 不会回滚已披露的知识。网络故障可能保守多记，未用不可靠的“客户端已读”来减少计账。账本损坏或遗失不允许当作安全空历史继续生产服务。
8. k=5 是实验参数，不是 k匿名/差分隐私定理；没有实现或伪造同态加密、安全推理、BumbleBee 执行结果。
9. 尚未实现任意批量 artifact 的原子多结果批准；多个结构化结果逐项预留，各项均先检查再释放，可能部分业务完成但不会把后续拒绝项先发送。

## 10. 下一阶段集成契约

成熟 Agent 只提交受控业务 query proposal。宿主认证层构造 AuthContext；可信工具调用 prepare 后，把 DisclosureIntent 送独立 HCPG，只有 release 返回的 artifact 才能进入普通 LLM、工具记忆或响应。
候选工具结果、patient_id、群体成员、私有 oracle 和内部证书禁止注册为普通 Agent 可读工具。

聊天、报告、图表和导出统一复用该结构化 release 入口，不能只保护聊天接口。报告先采用批准 artifact 的固定模板；若模型生成新增事实、细化指标或患者线索，必须重新转换为可信候选并检查。当前未实现自由文本报告事实扫描，无法核验的文本不能获得该安全服务的许可。
逐项调用需稳定 `(tenant,principal)`，每个 artifact 使用唯一且内容绑定的幂等键；客户端重试保持同键，重新计算或可信泛化使用新键并再次检查。
未来可在可信进程外包装内部 preflight/commit-release 服务，认证标识及授权应由服务端注入，不接受模型自报。网络层只能发送已持久标记潜在暴露的不可扩展 artifact。
集成真实 BumbleBee 时只替换可信计算适配器，保留快照、单位、成员证明、来源与精度元数据，继续走同一门控；不得在安全计算执行许可处直接放行输出。

## 11. Windows 启动、验证与重现实验

见 README 的完整 PowerShell 命令。最短可复制命令：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-HCPG-Core'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m hcpg.cli demo --ledger artifacts/review-demo.sqlite3
& $Py -m pytest -q
& $Py fixtures/validate_fixtures.py
& $Py -m experiments.run --output artifacts/reproduction
```

生成器会重写其所在夹具目录，所以如要核验原始数据可重复生成，应先复制 fixtures 到 scratch 目录，再运行副本的 generate_fixtures.py 和 validate_fixtures.py。本次已这样执行并验证 CSV 字节一致。
命令未启动网络服务，不依赖 Ollama/Qwen，也不需要重建旧 Agent。
