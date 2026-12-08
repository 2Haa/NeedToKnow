# MedShield Agent 3.0 正式网页

```mermaid
flowchart LR
    Browser[React 工作台 8501] --> BFF[同源 BFF]
    BFF --> Planner[本地 Qwen 与 LangGraph]
    Planner --> Check[计划 Schema 与明确要求检查]
    Check --> Confirm[用户确认]
    Confirm --> BFF
    BFF --> Trusted[可信 FastAPI 8765]
    Review[独立 Reviewer 8502] --> Trusted
    Trusted --> Policy[PDP/PEP 证据与复核]
    Policy --> HCPG[HCPG 与权威披露历史]
    HCPG --> Result[获批工件或安全状态]
    Result --> BFF
```

`web/src` 提供工作台、历史、能力中心和复核页。`web/server.py` 负责浏览器会话、同源检查、输入白名单和回执映射。它调用原 `Orchestrator`、`Controller` 与可信 HTTP 客户端。模型只提出任务计划，计划受快照、明确操作范围、用途及最低安全要求约束。服务按固定配置认证申请者和独立 Reviewer。

规划可先浏览。用户确认后才创建可信任务。步骤获准和实际交付分别记账。待复核步骤用原任务和请求标识继续。安全替代必须从可信服务取得新范围，用户重新确认后单独申请。指定二方计算时，由现有调度器筛选能力并保持安全要求。两个 BumbleBee Adapter 当前待接入。

历史页展示与浏览器会话绑定的任务回执和当前身份的旧工作台元数据。授权、复核与隐私检查的权威状态由可信服务保存。BFF 将获批值只返回给本次动作调用方，网页只在组件内存中展示。历史读取和刷新不重发任务。会话签名密钥位于外部部署目录，浏览器使用 HttpOnly、SameSite Cookie 和本机 CSRF 校验。会话有效期为 8 小时。更换浏览器会话时可见范围随之变化，HCPG 继续按受信主体保留披露历史。

此部署为本机合成演示。同一操作系统用户能打开本地独立 Reviewer 窗口，两个窗口证明服务端使用不同受信凭据。生产使用还需要真实用户认证、系统账户或设备隔离、受保护的密钥存储与部署审计。模型语义仍受现有可验证任务范围限制。可信审计访问保留给相应角色，任务回执和历史实验各自标注来源。

运行、复现和恢复见 [RUN_zh.md](RUN_zh.md)，算法交接见 [BUMBLEBEE_INTEGRATION_zh.md](BUMBLEBEE_INTEGRATION_zh.md)。
