# MedShield Agent 比赛展示平台 V1

四个页面：系统概览、任务工作台、隐私防护中心、审计与实验。Streamlit 与现有 P0 FastAPI 后端通过真实回环 HTTP 通信。V1 使用结构化方案，自然语言仅为备注，真实模型模式禁用；没有 Qwen 规划或自由文本医疗回答。

## 本机直接启动

项目：`D:\research software\python\MedShield-Agent-3.0`。已建立独立 `frontend/.venv`，没有修改旧版 Agent 或后端环境。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
# 首次创建全新合成部署，目录必须不存在。不要使用冻结实验目录。
.\frontend\start_demo.ps1 -Output 'D:\MedShield-Demo\competition-v1' -Prepare
```

打开申请者窗口 <http://127.0.0.1:8501>，独立 Reviewer 窗口 <http://127.0.0.1:8502>。控制台保持运行；输入 `STOP` 后回车或按 Ctrl+C 正常结束自建进程。不会终止未知进程。8765、8501 或8502被占用时拒绝启动。

恢复同一部署省略 `-Prepare`，保留原有账本、registry、authority、证据绑定和客户端元数据：

```powershell
.\frontend\start_demo.ps1 -Output 'D:\MedShield-Demo\competition-v1'
```

新对话只改变 UI 的会话上下文，不清空后端披露历史。任务有效期由后端控制，演示证据有有效期和一次性绑定额度；耗尽/过期时需要可信宿主通过既有登记流程补充，前端没有重置账本或跳过证据功能。

若恢复到另一台电脑，先恢复冻结 HCPG Git 仓库和本机合成 fixtures，再按后端说明核验核心摘要/路径。前端环境可独立创建：

```powershell
$Py='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
& $Py -m venv frontend/.venv
& ./frontend/.venv/Scripts/python.exe -m pip install -r frontend/requirements.txt
# 仅测试时需要 AppTest / Python Playwright；浏览器使用本机 Edge。
& ./frontend/.venv/Scripts/python.exe -m pip install -r frontend/requirements-test.txt
```

主依赖锁定 Streamlit 1.66.1、httpx 0.28.1、Pydantic 2.14.1；完整本次环境见 `requirements-lock.txt`。没有 npm、Node 项目或前端构建流程；Python Playwright 的随包浏览器驱动仅为测试依赖。

## 展示顺序

1. **合法任务**：首页“开始合法查询”，检查结构化计划，勾选确认并申请执行。结果来自真实 HTTP 工件；也可在方案选择中申请血糖求和。
2. **组合隐私**：“开始组合查询演示”，逐轮确认三项计数；每轮独立任务/会话。结果由真实历史与后端策略决定，前端没有“第三轮固定拒绝”规则。
3. **独立复核**：申请平均年龄，后端返回 PENDING_REVIEW。复制复核编号到8502，以另一份受信凭据读取完整计划并批准；回8501点击“复核后继续”。APPROVED 不等于数据释放，HCPG 仍可拒绝。
4. **安全替代**：申请精确日期疾病分布；请求真实替代方案；确认整月语义后申请新任务、新证据及新审批。不会默认同意或直接复用原计划授权。
5. **审计与实验**：实时部分是客户端收到的元数据，不是权威审计账本；历史部分只读展示已验收的公开 P0 HTTP 汇总，不与实时数据合并。

申请者与 Reviewer 是不同后端认证凭据，不是显示名下拉框。两窗口展示的是不同后端主体，不证明不同自然人/Windows 身份的强隔离。自动化测试中的复核均为 `SYNTHETIC_TEST_AUTOMATED`。

医生、审计和普通科研 B 的独立客户端配置由可信准备工具写在部署目录 `clients/`，从不写入 Git。需要时用另一明确端口启动单个界面，例如：

```powershell
.\frontend\start.ps1 -Config 'D:\MedShield-Demo\competition-v1\clients\doctor.json' -Port 8503
```

医生界面可选“授权病例事实”；科研 B 请求治疗任务将由后端拒绝。审计账号只可通过审计页申请固定状态摘要；不开放事件计数或原始日志。

## 测试

```powershell
.\frontend\test.ps1
# 真实 HTTP 测试需先停掉正在展示的后端，使用新的外部输出目录。
.\frontend\test.ps1 -RealHttp -Output 'D:\MedShield-Demo\http-check-01'
# 已启动完整展示时，额外执行真实浏览器点击与两种分辨率截图：
& ./frontend/.venv/Scripts/python.exe frontend/tests/browser_smoke.py --deployment 'D:\MedShield-Demo\competition-v1' --output 'D:\MedShield-Demo\browser-check-01'
```

单元/AppTest 使用明确 fixture；`demo.verify_frontend` 与 `demo.smoke` 是可信离线准备/评估入口，不被 Streamlit 导入，使用真实HTTP和独立 Oracle 核验。测试输出在仓库外，已有目录拒绝覆盖。

## 安全与能力边界

- Streamlit 只读取外部客户端配置、非权威客户端元数据和已公开实验 JSON；不导入 HCPG、SQLite、authority、证据或私有 Oracle。
- 身份标签来自受信演示配置，目录接口不返回角色证明；授权始终由后端实际认证/PDP决定。浏览器不接收认证凭据、通用审批令牌或复核签名密钥。
- NOT_RELEASED 不显示候选值，也不虚构细分 HCPG 原因。当前接口不提供完整风险历史或数学证书，这些标记为未开放。
- 任务/执行/替代确认有本地操作标识与后端请求幂等键；刷新、rerun、重复确认不自动发起新敏感操作。超时不自动重建任务；交付未知时只允许显式核对同一执行请求。
- 医疗值仅在当前 Streamlit 会话内显示获批结果；刷新后不从本地磁盘缓存重放。下载只包含任务和事件元数据，不含医疗数值或凭据。
- 此为单机合成展示，不是生产多用户登录系统。打开8501/8502的本地访问者代表各自配置的演示账号；同 Windows 用户仍可读写这些文件，不构成生产 ACL 隔离。
- 不支持通用自然语言任务规划、开放域医疗建议或未经来源验证的自由文本隐私检测。历史 Oracle 的私有真值不属于前端资源。

实现采用官方 [Streamlit 导航接口](https://docs.streamlit.io/develop/api-reference/navigation/st.navigation)与[AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest)，版本依据[官方发布记录](https://github.com/streamlit/streamlit/releases/tag/1.66.1)锁定；实际运行版本见验证报告。
