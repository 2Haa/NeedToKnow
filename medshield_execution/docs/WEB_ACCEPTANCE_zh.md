# 正式网页交付验收

源码已写入原 `D:\research software\python\MedShield-Agent-3.0`，从 `df9cda74adea22c995afab745dd9a5e49854d6ab` 增量提交。原分支继续作为日常工作目录。

| 内容 | 原项目路径 |
| --- | --- |
| 正式 React 工作台、记录、能力中心、独立复核 | `web/src/` |
| 同源 BFF 与回执白名单 | `web/server.py`、`web/presentation.py` |
| Windows 监督进程与启动 | `web/launcher.py`、`scripts/dev.ps1`、根目录启动和停止 BAT |
| VS Code 启动入口 | `.vscode/tasks.json` |
| 算法接入契约 | `orchestration/adapter_contract.py`、`docs/BUMBLEBEE_INTEGRATION_zh.md` |
| 正式网页 E2E 与复现 | `web/tests/edge_acceptance.py`、`docs/RUN_zh.md` |

## 已完成验证

| 检查 | 本轮结果 |
| --- | --- |
| pnpm 锁定构建、TypeScript、Vite | 正式成品成功构建 |
| 浏览器请求层 | 3 项通过 |
| BFF | 8 项通过，覆盖 Host、Origin、Cookie、CSRF、请求体限制、跨任务和跨浏览器拒绝、并发确认、角色隔离及无降级 |
| Windows 启动控制与算法契约 | 2 项控制标记测试和 4 项算法契约/向量测试通过 |
| V3 前端和编排 | 原 75 项通过 |
| HCPG P0 | 原 182 项通过 |
| 真实 Edge | 1366×768、1920×1080，以及任务记录空状态、能力中心、真实 Qwen 双指标方案均通过 |
| BAT 占用端口安全行为 | 真实脚本报告端口 8765、PID 33932、python.exe 并拒绝启动。停止脚本在独立控制目录识别没有受管服务 |

真实 Edge 截图和摘要位于 `verification/formal-web/`。本次布局与规划验证使用回环 8511 的临时测试入口，由原项目的成品和 BFF 提供页面。它仅调用在运可信服务的目录探测以及本地 Qwen，使用仓库外的隔离客户端记录。Qwen 返回人数和平均年龄两步方案，浏览器停在待确认状态。截图没有采用静态替代页面或伪造回执。

## 待独占环境完成的验收

原 V3 当前占用 8765、8501、8502，可信核心的单实例锁在其进程中。Agent 全量回归的首次运行因此出现单实例冲突，未计为通过。独立正式部署的真实执行、跨会话阻断、真实复核、GENERALIZE、离线与重启也尚未重新验证。既有 V3 的严格验收继续按原标准保留 9/10。释放原服务后，按运行说明初始化独立部署，运行 Edge 脚本的 `live` 与 `restart` 两阶段，并在停服状态重跑 560 项 Agent 测试。

本轮交付保留 Streamlit V3 入口以及封版安全模块。两个 BumbleBee 仅完成能力显示、契约和接入文档。算法实际执行、可信作业分发与结果验证需算法交付后联调。生产身份隔离的范围见系统说明。
