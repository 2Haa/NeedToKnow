# 公开计数背景实验扩展 v1

本分支从 `v0.2.1-verified` / `14909bee4b9f450e80b10ac26d9fd2e451c1b592` 分出，原目录、分支和标签不变。仅研究受信公开总体人数引起的精确线性计数恢复，不是生产部署。

## 接口与信任

```python
from hcpg.public_counts import load_public_counts, activate_public_counts
registry = load_public_counts(data, host_catalog_path, externally_fixed_sha256)
# 新研究账本：
guard = HCPG(data, ledger, public_counts=registry)
# 已有账本必须停服并显式备份激活；不能删除账本重新初始化：
activate_public_counts(ledger, data, registry, new_backup_path)
guard = HCPG(data, ledger, public_counts=registry)
```

目录 pin 是可信宿主配置，普通 Agent/RPC 不能传入、签发、选择或降级。记录绑定 canonical tenant/principal、dataset、snapshot、来源与威胁模型。完整名册需明确知道完整性且唯一别名与该快照穷尽匹配；已知公开人数须与可信快照实际总人数相同。未知完整性、仅区域结构均不注入总体等式。外部 pin 验证、策略绑定和只读内存对象不能替代生产身份系统或 OS ACL。

## 数学依据

将实际查询集合诱导的等价原子人数记为 x，已披露计数为 Mx=y。可信公开总人数给出 ux=N，其中 u 为全 1 指示行。目标计数 t·x 在本无额外整性/非负约束的有理数模型中可精确恢复，当且仅当 t 属于 row_Q([M;u])。见 `hcpg/algebra.py` 的既有精确有理数行空间检测。

本扩展只在计数通道添加全集集合，复用原检测器及所有预算；不更改代数算法、不枚举所有患者子集、不按种子/场景/群体名匹配。sum/mean/histogram 的隐式 count 同样受保护；公开人数不作为年龄或血糖求和等式。

三个交叠集合的恒等式是 `1_XAB+1_XAC+1_XBC-2u=1_X`。只给两条时，X 与某个大原子仍有相同列，不能分离。第三条加入后小原子 X 的指示向量进入行空间，于释放前返回 DENY。若区域不互斥或不穷尽全集，不能假定该恒等式；检测器始终使用实际成员关系。

覆盖范围与原算法相同：配置目标、实际查询原子及有预算的少于 k 个患者原子并集；默认 k=5。增加一行后的成员扫描为 O(n(m+1))，消元行数增加至 m+1；继承 max_rows、目标和搜索预算。超预算 REVIEW，不静默降覆盖，不声称硬实时。

## 连续性

- 目录摘要进入 ledger policy，另有 public_count_policy_v1 标记。省略、变更或丢失策略不能静默遗忘公开先验；旧对象在策略变化后也会在 evaluate 前失败关闭。
- 激活在数据库写事务内备份原账本与 anchor，保留所有事件，不重绑定风险历史。仅支持完整 HCPG，拒绝待发/可能暴露状态。
- 如果历史在新先验下已经可恢复，激活返回 PREEXISTING_RECONSTRUCTION_RISK，保留账本；不能撤回既往秘密。
- 必须停止全部旧进程后迁移。原 v0.2.1 二进制没有新策略持续检查，本函数不能强迫未更新的并行旧进程执行新规则；不支持滚动或分布式自动升级。

普通 Agent 3.0 项目仍指向原 v0.2.1。新目录只用于实验、兼容性验证；未来集成还需受信宿主固定 pin、声明知情主体范围、权威账本 ID/注册表以及外部公开发布流程。公开事实一经知道不能通过过期或重建会话遗忘。

## 回归

原 117 项保留，新增 31 项，共 148 项。包含六种顺序、无配置小目标、跨字段隐式 count、同/跨会话任务、更换任务、并发幂等、备份激活、既往已泄露拒绝、策略丢失、降级拒绝、大群体单查询补集及正常医疗总和。

完整实验及 Agent 回归、独立 Oracle、数据与 bundle 说明见 Agent 仓库 `REPORT_B2C24_PUBLIC_COUNT_zh.md`。新 worktree 不含 Git 忽略的原私有 fixtures，重建后需要按原生成器生成或只读复制并校验原 fixtures；不能把缺失夹具的错误当作算法结果。

补充：已在现有 AgentService 进程内网关注入受信背景，通过三个不同任务令牌执行真实释放，结果为 RELEASED、RELEASED、NOT_RELEASED；第三项不含内部风险证书。该测试不代表 Agent FastAPI 已完成生产集成。
