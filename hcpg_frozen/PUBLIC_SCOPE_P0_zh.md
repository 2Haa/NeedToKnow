# 公开背景主体覆盖 P0 补丁

研究基线 `09a5d94f23bfbf2a87d1567a28528725bb31703c`；分支 `security/public-count-p0-scope`。原 `security/v0.2.1` / `14909bee4b9f450e80b10ac26d9fd2e451c1b592` 不变。补丁只改变受信背景作用域和连续性，不改变 `algebra.py`、实体/属性风险算法、Agent PDP 或正式服务。

## 受信目录契约

旧 `PUBLIC_COUNT_THREAT_v1` 明确保留主体专属语义，不能用于宣称公开 N 的数据集已覆盖所有主体。新 `PUBLIC_COUNT_SCOPE_v2` 由受信宿主固定文件摘要并加载，普通请求没有设置、关闭或重绑定它的接口。

- `scope=DATASET` 且 `model=KNOWN_PUBLIC_TOTAL`，或已核验完整性的 `COMPLETE_ROSTER_KNOWN`：数据集和快照级公开方程。对所有获现有权限访问的主体生效，包括登记遗漏和之后加入的主体，且不扩大资源授权。全局记录的 `subject` 必须为空。
- `scope=SUBJECT`：绑定规范 tenant/principal；没有全局声明时不会传播给其他主体。
- `ROSTER_UNKNOWN_COMPLETENESS`、`REGION_STRUCTURE_ONLY`：不引入总人数；主体上的未知条目不能覆盖全局已知方程。
- `public_counts=None`：原有显式兼容配置。不能在已启用背景的同一账本上省略背景重启。

v2 头要求 `global_datasets` 与已知 DATASET 记录精确一致；声明但缺记录、错误 N、旧快照、未知版本、摘要错误均拒绝加载。v2 同时绑定宿主的 `authority_root`、`authority_id`、`ledger_id` 和绝对 `ledger_path`。先由宿主创建/打开唯一账本和独立 authority，再固定目录 SHA-256。没有请求 JSON 能声明“不知道 N”。

## 历史与迁移

数据集级公开全集向量对每个主体的计数通道加入，仍复用原行空间检查：`t ∈ row_Q([M;u])`。对 X/A/B/C 互斥且穷尽全集，`1_XAB+1_XAC+1_XBC−2u=1_X`。只给实际允许的结果加公开 N 供独立 Oracle 计算。不会将 N 当成年龄或血糖总和。

v2 的外部连续性状态位于账本目录之外，宿主固定 authority ID；其摘要覆盖策略、背景描述、所有事件和状态转换。SQLite 事务串行检查该状态，先持久推进外部状态，再提交 SQLite；中途崩溃可能导致失配并停服，不能降级为空历史。这是失败关闭的本地连续性保护，没有跨文件原子提交或高可用承诺。每次事务校验为 O(账本历史大小)，未提供硬实时界限。

离线停掉全部写入者；使用 `activate_public_counts(..., previous_registry=已验证旧目录)` 从旧模式/v1 原地启用 v2。迁移首先备份完整 SQLite 和原 ID；逐主体检查全部已交付历史。已可恢复时抛出 `PREEXISTING_RECONSTRUCTION_RISK`，保留原历史和备份，不能“补丁后重置”来消除已泄露信息。安全迁移保留所有 event ID 和原账本。反复或并发激活只会有一次成功。

本补丁不支持修改已经激活的 v2 目录、信任根、账本路径或快照；明确拒绝重新激活，等待单独审查的迁移方案。新快照必须核验新 N，但仅核验新 N 不足以授权清空旧快照历史。恢复旧数据库、丢失外部状态、删除策略、改变账本目录均停止释放。

## 回归与恢复

新增 `tests/test_p0_public_scope.py`，保留旧 v1 漏登记反例；检查 A/B/C、不同知识模型、真实账本/工件、独立 Oracle、迁移/重启/快照/错误配置/并发/崩溃、正常 count/sum/mean 与 D1 身份/属性保护。完整运行记录及中文交付报告位于 Agent 研究分支的 `verification/PUBLIC_SCOPE_P0_*` 和 `REPORT_PUBLIC_SCOPE_P0_zh.md`。

代码可从旧提交或 bundle 恢复到独立工作树。业务账本不可通过恢复旧备份重置风险历史；authority 不应与旧数据库一起回滚。如果 continuity 失配，停止受保护释放，保留最新数据库、外部状态和失败日志，可信管理员只能在核对实际交付并补齐历史后前向恢复。禁止自动重建 authority 或重绑 ledger。

必须由宿主/部署保护固定 pin、authority ID/path 和 ledger 绑定。恶意可信管理员同时回滚全部数据库、authority 和外部配置不在本地摘要模型内；同 Windows 用户可读写这些文件仍不是生产隔离。旧二进制也不会遵守新保护，迁移必须停用它们。主体间私有信息串通、未知外部背景和开放域推断仍未覆盖。共享 SQLite 不等于多机构一致性服务。候选未替换正式 Agent；后续 localhost 集成单独验收。
