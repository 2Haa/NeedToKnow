# B2-B2 阶段报告（未完成）

B2-B1 基线 `fe379bf74265d22740ad0c4f14fada110abb5a56` 已冻结为 `v3.0-b2b1-verified`。本分支保留原测试及实验，未修改 HCPG 核心或旧 Agent 业务代码。

已实现：

- `medshield3/authorization/evidence.py` 提供固定摘要的受信任务证据目录、主体／任务／字段／患者／群体范围和有效期校验，以及持久单任务绑定。该组件有 22 项独立测试，**尚未接入**任务创建、审批、执行或缓存重试。当前服务仍使用 B2-B1 的 necessity_ref，不能声称缺失真实任务证据的请求均被拒绝。
- `medshield3/authorization/review.py` 提供 HMAC 保护的 SQLite 复核状态原语，支持 PENDING_REVIEW、APPROVED、REJECTED、EXPIRED、CANCELLED、CONSUMED、自审拒绝及单次消费。该组件有 16 项独立测试，但**没有**独立复核人员认证、Reviewer CLI、可信 PDP 触发或服务执行链集成。它不执行工具、不释放数据，不能覆盖 HCPG。SQLite 整体回滚不能由该组件检测；重启后的旧任务不能安全恢复执行。
- `medshield3/authorization/audit.py` 及 `/v2/tasks/{tid}/audit-summary` 实现固定非医疗状态摘要：只返回策略版本、固定范围和授权检查状态；经身份、已批准 audit_review 计划、PDP、连续性及持久限流检查。事件数量、时间窗口和任意查询不开放；请求参数不受支持时返回 NOT_RELEASED。它不伪装成 HCPG 医疗数据工件。CLI 输入 `:audit-status` 可在确认方案后请求该固定摘要。该审计状态不证明所有系统安全属性或提供事件计数。

实际验证：原 B2-B1 Agent 基线 232 项、HCPG 117 项通过；新增证据 22 项、复核 16 项、审计原语 16 项及审计服务集成 3 项，完整 Agent 共 289 项通过。日志 `artifacts/b2b2-agent-tests-final.txt` 和 `artifacts/b2b2-hcpg-tests.txt`。本机真实 Qwen3 仅进行一条规划探测：模型调用 MeanAge 和 FinalizePlan；记录 `artifacts/b2b2-qwen-probe.json`。它没有验证证据或复核闭环，不可算作完整验收。

未完成：可信证据必须经宿主登记并在任务创建、审批、工具执行及缓存重试时强制校验；需解决证据选择与一次性绑定、目录 pin 更新和旧数据迁移后才能安全集成。独立复核还需可信身份目录、真实 PDP REVIEW 触发、完整方案绑定、服务接口与重启安全、再次 PDP 和 HCPG 检查；尚未运行复核后 HCPG 不可覆盖实验及真实 Qwen A–H 验收。不能把现有共享审批令牌冒充独立复核身份。事件数审计及差分保护尚未实现，当前仅发布固定状态。

系统仍依赖单机受信配置和 Windows 用户权限，不能抵御同用户直接读取数据或同时回滚账本和注册表。审计限流密钥绑定审批令牌，改变令牌需要受信迁移；固定摘要有限流，但没有提供事件查询。

复现：在 Agent 目录运行 `python -m pytest -q -p no:cacheprovider`；在 HCPG 目录运行相同测试。完整 Windows 命令见 `README_B2B2.md`。本报告不声明任务证据和人工复核已上线。
