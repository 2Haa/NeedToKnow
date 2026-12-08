# HCPG v0.2.1 安全边界与集成报告

日期：2026-11-02。主项目：`D:\research software\python\MedShield-HCPG-Core`。

## 1. 基线、分支和验收

原v0.2工作树干净，HEAD `a7a7abd`，标签 `v0.1-verified`、`v0.2-verified`、`v0.2-delivery` 均存在。新建 `v0.2.0-security-baseline` 标签指向a7a7abd，并新建 `security/v0.2.1` 分支。修改前真实重跑110项全部通过；旧保留集原始记录核验为攻击成功0/120、合法326/326。旧Agent未修改，v0.2原实验保留。

最终代码验收：117项自动化测试通过；最终安全策略提交 `abff3aa` 重跑原保留集，完整HCPG实际攻击成功0/120，合法释放326/326，REVIEW=0。原110项计数保留；其中旧预览测试迁移为调用可信内部 `trusted_preview`，事实测试的可信会话显式绑定任务。这是安全语义变更，不是删除测试。

修改：`hcpg/service.py`、`facts.py`、`trusted.py`、`models.py`、`algebra.py`，新增 `hcpg/agent_api.py` 和 `tests/test_v021_security.py`，调整旧接口测试和示例；`experiments/fragmented_v021.py` 用于独立进程性能对比。包版本和账本策略标识升级到0.2.1。

## 2. 预览与对外反馈

`HCPG.preview()` 已禁用；`trusted_preview()` 是仅可信服务内部诊断，仍依赖真实数据，不能对Agent开放。受限 `AgentService.plan()` 只返回宿主确定的用途、数据集、固定工具和步骤，`release_authorized=False`。计划函数不调用数据选择、候选解析、历史风险判断或患者计算；40次参数枚举测试通过。

计划预览不授予释放权。`AgentService.submit()` 必须执行可信计算，并重新调用 `HCPG.release()` 的事务化权威检查。对外只返回 `RELEASED` 和已批准artifact，或统一 `NOT_RELEASED`；不返回内部风险代码、风险人数、线性证书、候选结果及数据库异常。

计划与提交按认证风险主体共享默认30次/60秒限流；SQLite写事务保证并发原子计数，`access_audit` 记录主体摘要、时间和动作，不记录输入或敏感值。超限与故障均不释放。身份无效时当前内层服务无法归属主体，尚需入口代理按连接/IP/设备限速并审计。

此实现没有证明零侧信道：允许/未释放本身、请求次数、耗时及系统负载仍可泄露有限信息；没有硬恒时填充、分布式限额或多账号串谋防护。审计表需要生产保留期和访问控制策略。

## 3. 可信身份和实体任务边界

`AuthContext` 的v0.2默认权限只保留给可信内部兼容路径，不能作为服务端认证依据。`AgentService.issue_session()` 是可信宿主专用：必须显式设置purposes、datasets、fields、patient_scopes，且用途、数据集和非空任务由宿主绑定。普通Agent提交的字典只能包括统计类型、字段、群体表达式、实体及精度，不能提供tenant、principal、purpose、dataset或患者授权范围；非法字段与未经授权均统一不释放。真实授权服务仍需保证所授范围最小并支持撤权。

可信宿主创建的任务令牌绑定主体、用途、数据集和任务；`TrustedData.prepare/resolve` 也将candidate句柄绑定任务。FactGateway的工具回执、TrustedFact和ReleasedArtifact绑定认证主体与宿主任命的任务，跨租户、跨主体、跨任务复用被拒绝。真实工具回执由可信侧生成，模型声明来源不能签发或修改回执。幂等键仍绑定结果、任务及渠道。

同一主体的结构化统计、实体事实、聊天/报告/导出渠道仍共享同一HCPG披露账本。报告模板只能接收真实已批准artifact；自由文本新增事实验证尚未实现，须复核或重新结构化检查。

**部署限制：本轮是API契约和进程边界设计，没有实现操作系统进程隔离、文件ACL或完整生产认证。** Python同进程中具有任意代码执行权限的普通Agent仍可访问私有属性、TrustedData.resolve、CSV、oracle、SQLite及可信证明。不能将这些对象、方法或存储挂载到低信任Agent；生产必须在独立服务身份下执行并通过OS权限隔离，只公开plan/submit。HostAuthority.issue、AgentService.issue_session、trusted_preview和原FactGateway内部方法均不得作为Agent RPC暴露。

## 4. 资源预算与性能

v0.2高碎片数据中，先生成集合关系及大量Fraction矩阵，之后才发现原子配对预算不足；10000人压力样本需数秒才返回REVIEW。v0.2.1先限制成员比较量 `len(universe)*len(sets) <= 2,000,000`，签名分组后估算小原子对数与商空间维数下界；若必然超过原有8192对或250000残差单元预算，在昂贵矩阵构造前返回REVIEW。

原有64条不同查询上限、候选目标上限和后续搜索预算仍有效。提前终止可能把本可进一步证实的DENY变成REVIEW，但不会变为ALLOW；不能把REVIEW算作已分析或证明安全。预算不等于硬墙钟中断，数据加载、签名构造、集合哈希及单次Python操作仍有可变开销。

同一固定种子、相同12个重叠群体，各版本在独立进程中测量一次：

| 人数 | v0.2 耗时 ms | v0.2.1 耗时 ms | v0.2 峰值 RSS MiB | v0.2.1 峰值 RSS MiB | 决策 |
|---:|---:|---:|---:|---:|---|
| 600 | 101.43 | 0.76 | 31.98 | 31.25 | REVIEW / REVIEW |
| 2000 | 797.68 | 3.41 | 35.37 | 32.45 | REVIEW / REVIEW |
| 10000 | 5814.11 | 15.85 | 48.07 | 42.66 | REVIEW / REVIEW |


RSS是完整进程工作集峰值，包含解释器、库和生成的成员集合，并非算法独占内存；单次测量不代表p95或生产SLA。原始进程前后RSS和每次耗时在 `artifacts/v021-fragmented-reproduction.json`。此前首次比较也保存在 `v021-fragmented-comparison.json`，未覆盖。

普通负载：24、600、2000、10000人×三种原子选择概率，每组64轮，12组共768项均ALLOW；每组8个并发幂等重试内容一致，事件仍64条。详细分历史阶段p50/p95、RSS和SQLite大小见 `artifacts/v021-performance/performance.json`。这些是合成粗原子负载，不代表所有合法复杂查询不会REVIEW。

## 5. 3.0 对接契约

```text
用户问题 → Agent受控业务请求 → 宿主认证和授权 → 可信医疗工具
→ HCPG原子检查并预留 → 标记可能披露 → 批准artifact → Agent可控输出
```

建议真实服务只开放 `plan(session, business_request)` 与 `submit(session, business_request, key, channel)`。实际token签发、固定tenant/principal/purpose/dataset/task、权限撤销、候选工具和账本都留在可信宿主；传输端不接受AuthContext。ProposedFact仍是不可信提议，TrustedFact必须来自可信工具回执；普通Agent不得拿到候选值、原始患者记录或私有oracle。

`AgentService` 是同进程契约原型，不是已部署的安全RPC。未来Agent进程与服务需要强认证传输、独立系统账户/文件ACL、凭据管理、分布式限流、完整通道接入测试以及针对输出文本的可核验事实提取。不能将低信任Agent的自由文本直接当作已审批报告。

v0.2.1与v0.2账本策略标识不同；遇到 `POLICY_LEDGER_MISMATCH` 必须停止并进行可信审计迁移，不能新建空历史继续使用。当前尚未提供自动迁移工具；生产应在可信外部配置固定expected_ledger_id，防止数据库及本地anchor一起丢失导致重新bootstrap。

## 6. 回归、限制及复现

最终全部测试：117 passed。新增测试覆盖预览40次枚举、预览后再次权威检查、授权参数伪造、并发限流与审计、跨任务/租户句柄、资源预算、账本故障去敏；老的差分、多方程、证据、跨进程、部分发送和幂等测试仍运行。最终保留集输出为 `artifacts/v021-final-holdout/results.json`，测试日志为 `artifacts/v021-final-tests.txt`。保留集只证明固定种子和背景下的结论，不是对任意重识别、非线性/跨字段推断或开放域文本的保证。

Windows PowerShell：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-HCPG-Core'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& $Py -m pytest -q
& $Py -m experiments.evaluate_v02 --split holdout --output artifacts/v021-reproduce-holdout
& $Py -m experiments.performance_v02 --output artifacts/v021-reproduce-performance
& $Py experiments/fragmented_v021.py artifacts/v021-reproduce-comparison.json
```

这些实验命令拒绝覆盖已有结果；重复运行时更换输出路径。性能对比需要本地Git中 `v0.2.0-security-baseline` 标签。旧Agent解释器只用于读取已安装依赖，未修改旧Agent业务代码或环境。
