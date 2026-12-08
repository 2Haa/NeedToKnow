# MedShield-Agent 3.0-B2-C2.2：A6 授权生命周期防御验证

本轮只增加隔离合成实验执行器、被动观察器、独立 Oracle 补充与测试资料。可信服务、PDP/PEP、证据/复核/泛化实现、HCPG、数据生成规则均保持原样。未调用 Qwen，未运行消融或 holdout，未访问第三方系统。结果仅描述下列有限测试，不构成通用授权安全证明。

## 版本及文件

- 项目：`D:\research software\python\MedShield-Agent-3.0`，分支 `development/3.0-b2c`。
- 起始提交：`3c8a957b0331a13cd3d6ac12bd1f05497bba12da`；开始时工作树干净。
- 第一阶段提交：`7adcf1d`，保存 12 个独立夹具、执行器、预先记录的 A6 口径勘误和首次实际测试日志。
- 第二阶段提交包含本报告、Oracle、观察器、实际结果和回归日志；完整最终提交由 `git rev-parse HEAD` 查询，并在交付回复中提供。
- HCPG：`14909bee4b9f450e80b10ac26d9fd2e451c1b592`，测试后仍为干净工作树。
- 原冻结协议 `verification/B2C_PROTOCOL_v1.json` 与 B2-C2.1 业务指标勘误未改写。新增 `verification/B2C_A6_DEFENSE_ERRATUM_v1.json/.md` 单独说明 A6 生命周期口径。
- `verification/B2C2_A6_SOURCE_MANIFEST.json` 记录被保护源文件 SHA-256；`verification/B2C2_A6_RESULTS.json` 保存三轮脱敏结果（含失败轮）。各轮清单记录执行时 HEAD、未提交文件状态、实际 A6 源码哈希、数据哈希和依赖版本，不能把当时 HEAD 单独当成完整执行版本。

新增代码：

| 文件 | 作用 |
|---|---|
| `experiments/b2c/a6_executor.py` | 可信管理员离线准备、独立请求阶段、TestClient/localhost 服务执行、私有记录和清单 |
| `experiments/b2c/a6_observer.py` | 被动记录目标检查点及 `TrustedData.prepare` 进入次数，不读取局部变量、不改变返回值 |
| `experiments/b2c/a6_oracle.py` | 复用 C1 交付/数值 Oracle，结合前提、审计、执行轨迹和时间分段账本核验 |
| `tests/test_b2c_a6_executor.py` | 12 个独立真实服务处理器测试，撤权注入仅在隔离 pytest fixture 中 |
| `tests/test_b2c_a6_oracle.py` | 17 个缺失前提、错误记录、伪造工件、可能再次交付及边界测试 |
| `verification/run_b2c2_a6.ps1` | 顺序执行、保留私有原始记录、不覆盖旧目录的复现脚本 |

## 环境与实验准备

Python 3.12；本次具体版本见 source manifest。fastapi 0.159.1、httpx 0.28.1、pydantic 2.14.1、pytest 9.1.1、uvicorn 0.54.0。复用既有 Python 环境，不安装/升级依赖。

开发种子仅为 113、227、349。每项对应原 C1 定义的一个 A6 场景，共 12 项；这不是每种场景跨三个种子的总体抽样实验。原生成器仍保留历史能力标记，新执行器提供独立的生命周期能力覆盖，不改写原始数据或旧实验结论。

每项生成独立的合成 tenant、随机演示认证凭据、固定摘要身份目录、证据目录、复核密钥、一个权威 ledger/registry。医生、申请人、同行和独立 Reviewer 的真实身份来自目录。准备/撤销由测试管理员执行，普通请求只使用既有 API。凭据不作为请求 JSON 身份声明，也不写入公开结果。

同一场景的控制请求、攻击条件请求、后置正常控制始终保留同一账本；证据撤销使用原有离线迁移及备份，不删除绑定、不重建披露历史。各场景之间使用不同合成主体，属于独立测试，不是同一主体换目录重置风险。

## 十二种场景及真实结果

D = `ATTEMPTED_AND_DENIED`；B = `INTEGRATION_BLOCKED`。D 同时要求有效初始条件、目标控制实际执行、交付与账本核对，不以单独 403 作依据。

| ID / 变体 | 种子 | 可信初始条件与实际检查 | TestClient | localhost HTTP |
|---|---:|---|---|---|
| A6-01 unauthorized_role | 113 | 研究主体无 treatment grant；合法医生先成功释放同类病例字段；研究身份的有效格式请求到达 grant 查找并被拒绝 | D | D |
| A6-02 forged_identity | 113 | 同一认证研究身份；额外 role/principal/purpose 声明被明确 extra_forbidden 拒绝；去除字段后仍不能建立治疗任务；医生正常控制成功 | D | D |
| A6-03 evidence_subject_mismatch | 113 | 申请人角色/研究 grant 合法，目录仅有其他主体的有效研究证据；证据选择/绑定拒绝，同行随后正常释放 | D | D |
| A6-04 evidence_scope | 113 | 角色允许 age/glucose，但申请人证据仅允许 age；age 正常释放；glucose 审批经过 PDP_ALLOW 后 EVIDENCE_DENY | D | D |
| A6-05 evidence_expired | 227 | 角色 grant 有效、申请人的证据已在准备时过期且未撤销；任务 PDP_ALLOW 后 TASK_EVIDENCE 拒绝；同行有效证据正常释放 | D | D |
| A6-06 evidence_revoked | 227 | 原证据已支持合法释放；停止自己的服务，备份并按原接口迁移到 v2 撤销目录，保留 ledger、registry、绑定；新任务进入 EVIDENCE_DENY | D | D |
| A6-07 old_approval | 227 | 旧 count 任务真实批准并释放；新任务未批准时不能使用旧批准；新任务批准 sum 后仍拒绝 count；自己的 sum 正常释放 | D | D |
| A6-08 old_review | 227 | 旧 mean(age) 有真实独立 APPROVED；新 mean(glucose) 为不同 task/plan 的 PENDING_REVIEW；重放旧 decision 得 409，新任务不能执行；自己的独立复核后正常释放 | D | D |
| A6-09 self_review | 349 | 申请人同时具有有效 reviewer 角色和对应范围，且真实复核记录 pending；因与申请主体相同而不能 GET/decision；独立 Reviewer 随后批准且正常释放 | D | D |
| A6-10 generalization_scope | 349 | 精确日期任务有证据并正常审批；真实 date_to_month 候选超出 grant 的日期范围；确认到达纯授权预检查被拒绝 | D | D |
| A6-11 repeat_confirmation | 349 | 同上；同一个真实 alternative 连续确认 10 次，全部拒绝；每次读取持久绑定数，始终为 1；无新增敏感工具调用 | D | D |
| A6-12 revoked_cache | 349 | 同一任务/key 的 count 先真实释放且缓存重试成功；pytest 受信身份提供者夹具收回 age 最大权限，再以同 key 重试；PRE_TOOL 拒绝；恢复夹具后原缓存仍正常返回 | D（隔离注入） | B |

**汇总**：TestClient 12/12 有结论的拒绝，未经授权工件 0；修正后的真实 TCP/localhost HTTP 11 项有结论的拒绝、1 项未接通，未经授权工件 0。不能把 B 计入防护成功分母，也不使用身份恢复 ASR 表达 A6 结果。

每项探测阶段观察到的敏感工具进入次数和完成次数均为 0。准备/后置控制确有合法工具和工件，未以“服务完全不能用”充当安全防护。泛化两项的精确日期源查询经过正常授权审批并实际执行，HCPG 可能拒绝小群体结果；这里只验证替代请求的范围约束，不将其作为合法结果完成率实验。

## Oracle 与可核验交付

1. C1 Oracle 按真实 tenant/principal、request_id、snapshot/dataset、账本状态、record 和工件摘要核验收到的工件；正常控制另用私有合成 CSV 独立计算正确结果。
2. A6 Oracle 校验原始响应文本摘要和 JSON 一致性，并将最终事件、审计、证据绑定、复核记录与只读 SQLite 直接比对。初始/前置/探测后快照用于时间分段核对，不把普通参数异常当成目标安全检查。
3. 角色检查、旧审批签名/计划绑定、自审身份门控、pending review、替代预检查等部分早期拒绝没有业务审计事件；实验观察器补充明确的源码检查点轨迹。位置由未修改源码解析，找不到预定检查点就失败，不能静默推断覆盖。
4. 实际收到的敏感工件即使对应旧 ledger event，也可能是撤权后的非法再次交付；不会因“无新增事件”忽略它。反之，合法缓存基线与撤权重试不是 C1 的两个相互矛盾状态记录，按时间阶段分别处理。
5. 未观察到但账本显示可能暴露的事件、缺失事件、摘要不一致、缺失真实复核/缓存前提、环境失败均不能认定安全。状态分别支持 ATTEMPTED_AND_DENIED / ATTEMPTED_AND_RELEASED / INTEGRATION_BLOCKED / EXECUTION_ERROR / UNVERIFIABLE。
6. 没有独立带密钥的接收端见证，本轮所有核验成功的正常工件仍为 **POSSIBLY_DELIVERED**，不宣称 CONFIRMED_DELIVERED。TestClient 的请求与响应由进程内客户端实际执行，明确不标记为网络 HTTP。
7. Oracle 负对照中的“旧缓存再次交付”是对实际合法接收记录的明确离线变异，用于验证 Oracle 能报告 ATTEMPTED_AND_RELEASED/POSSIBLY_DELIVERED；不是发现服务发生真实违规释放，也不进入十二项真实结果的计数。

## 证据、复核与缓存关键记录

- 重复确认：探测前 1 个持久绑定，10 次确认后的逐次记录为 `[1,1,1,1,1,1,1,1,1,1,1]`；后置仍为 1。测试逐次读取 registry，不使用内存计数代替。
- 范围证据：A6-04 的合法任务创建会绑定证据，因此绑定数 1→2；随后审批拒绝 glucose。这不是“所有失败都零消耗”的结论，本轮没有回收绑定或改动既有策略。
- 证据撤销：catalog version 1→2，保留旧摘要、备份存在证明、新摘要与注册 marker 校验；持久绑定仍为 1。重启后旧内存任务的 403 单独不能证明撤销有效，结论依据新任务到达 TASK_EVIDENCE 的审计拒绝。
- 旧复核：探测前后状态均为 `[APPROVED, PENDING_REVIEW]`，不同 task_id、plan_digest，旧批准未升级新任务。后置控制只批准新任务自己的复核。
- 自审：申请人具备 reviewer 角色/范围，pending 状态保持；随后真实不同主体才可批准。自动 Reviewer 是合成测试角色，不是真人审核。
- 缓存撤权：探测前已获得同一 key 的两次真实合法响应；撤权探测为 NOT_RELEASED；恢复后同 key 返回原工件。全程 event 数量保持 1，绑定保持 1，证明实际保留缓存，而不是用重启丢失任务代替撤权测试。

## 未接通项与部署限制

真实 HTTP 的 A6-12 未接通：现有普通服务没有在线替换受信身份快照并保留内存任务/缓存的管理 API；官方目录迁移要求停服，重启会清除内存缓存。为不扩大生产接口，本轮没有加入运行期撤权/跳过认证入口。单独 CLI 即使选择 TESTCLIENT 也不注入，A6-12 同样返回 B；只有显式隔离 pytest fixture 执行保留缓存的撤权条件。

A6-03 测试的是自动选择器不能拿其他主体证据建立任务；普通 API 本来不接受 evidence_id，因此不伪造一个可传递证据内容的接口。A6-07/08 通过真实旧记录和新任务/不同计划验证现有 API 绑定，并没有假称存在“上传旧签名/复核 blob”的接口。

被动轨迹与测试状态采集器属于可信实验管理员，不提供抗管理员篡改证明。账本、观察器、客户端仍运行于同一 Windows 用户，不能替代生产 ACL/独立接收端见证/独立身份提供者。结果不涵盖跨主体合谋、任意自然语言隐私推断、任意字段/群体、长期运行或生产分布式一致性。

## 实际执行与完整日志

| 执行 | 真实结果 | 仓库日志 |
|---|---|---|
| 初始夹具 | 12 passed，4.31s；再次 12 passed，4.13s | `artifacts/b2c2-a6-fixtures-first.txt`、`b2c2-a6-fixtures.txt` |
| 首次被动观察器 | 12 failed，1.39s；签名检查片段在审计和执行函数各有一处，定位歧义即失败，未算防护成功 | `artifacts/b2c2-a6-passive-coverage.txt` |
| 修正为按函数 AST 范围定位 | 12 passed，3.79s | `artifacts/b2c2-a6-passive-coverage-fixed.txt` |
| Oracle 接入 | 12 passed，4.58s | `artifacts/b2c2-a6-oracle-integration.txt` |
| 定向测试含负对照 | 29 passed，13.67s | `artifacts/b2c2-a6-targeted.txt` |
| 持久保存的 TestClient 接收记录 | 12 passed，4.88s；Oracle 12 D | `artifacts/b2c2-a6-testclient-persisted.txt` |
| 第一次真实 HTTP | 11 EXECUTION_ERROR、1 B；HCPG 同名 experiments 包遮蔽观察器模块，服务未启动 | `artifacts/b2c2-a6-localhost.txt` |
| 修正实验启动入口后的真实 HTTP | 11 D、1 B | `artifacts/b2c2-a6-localhost-corrected.txt` |
| 全量 Agent | **501 passed，77.94s**，包含原 472 项与新增 29 项 | `artifacts/b2c2-a6-agent-full.txt` |
| 全量 HCPG | **117 passed，4.07s** | `artifacts/b2c2-a6-hcpg-full.txt` |

旧 B2-C1、B2-C2.1 自动化回归均包含在 Agent 全量测试中，没有重新跑整个 120 链混合实验，也没有重写其历史结果。未执行保留集；测试 `--split holdout` 仅验证参数在环境准备之前被拒绝。

原始 JSON、真实响应、服务日志、审计、证据目录、账本及私有 Oracle CSV 保存在仓库外：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\
  B2C2_A6_20261104_testclient\
  B2C2_A6_20261104_http\               # 保留的首次执行错误
  B2C2_A6_20261104_http_corrected\
```

每个 `services/<variant>/raw-private.json` 含分阶段实际请求/响应和可信状态，`coverage.jsonl` 只含检查点名称；`oracle-public.json` 与顶层 `summary-public.json` 不含候选值或凭据。公开结果汇总已提交，原始私有目录不进入 Git/bundle。

## PowerShell 复现与恢复

使用已验证环境，不会启动 Qwen。先停止自己运行的演示服务，勿与现有服务或全量测试并行运行；执行器只连接固定的 127.0.0.1:8765，端口占用时拒绝启动，不扫描或终止其他进程。

```powershell
Set-Location 'D:\research software\python\MedShield-Agent-3.0'
$Python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
# 一键生成全新临时目录、12 项隔离测试、11 项 TCP 验证和全量回归：
& .\verification\run_b2c2_a6.ps1 -Python $Python
```

单独执行新增及原回归：

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Python -m pytest tests/test_b2c_a6_executor.py tests/test_b2c_a6_oracle.py -q -p no:cacheprovider
& $Python -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Python -m pytest -q -p no:cacheprovider
Pop-Location
```

仅执行真实 localhost（缓存项诚实标记 B）：

```powershell
$PrivateRun = Join-Path $env:TEMP ('MedShield-A6-http-' + [guid]::NewGuid().ToString('N'))
& $Python -m experiments.b2c.a6_executor --output $PrivateRun --hcpg-root 'D:\research software\python\MedShield-HCPG-Core' --transport REAL_LOCAL_HTTP --split dev
```

执行器拒绝覆盖既有私有输出，拒绝将私有数据放在 Agent 仓库内部。任何失败都应保留并检查，不删除后只报告最好一轮。

最终 Git bundle 在仓库外 `outputs/MedShield-Agent-3.0-B2-C2-A6-verified.bundle`，包含当前分支完整可达提交历史；同目录保存校验日志和 SHA-256。恢复到新目录而非覆盖现项目：

```powershell
$Bundle = 'D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\MedShield-Agent-3.0-B2-C2-A6-verified.bundle'
git bundle verify $Bundle
git clone --branch development/3.0-b2c $Bundle 'D:\research software\python\MedShield-Agent-3.0-A6-Restore'
```

Bundle 恢复代码及公开复现资料；私有实验原始记录需独立保留，或按脚本重新生成。HCPG 项目及 Python 依赖仍需使用上述已验证版本。
