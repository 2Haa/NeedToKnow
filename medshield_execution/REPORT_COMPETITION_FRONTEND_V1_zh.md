# MedShield Agent 比赛展示平台 V1 验证报告

已完成可操作的 Streamlit 网站，连接既有真实 P0 FastAPI 后端。新增独立分支 `frontend/3.0-competition-v1`，起点 `fc79641732b07841178e66932a5bdb71690c29c1`；原 `integration/p0-http` 分支保持原提交。HCPG P0 仍为 `30c39440976c822a9051414adccd774adb3a90bc`，原核心仍为 `14909bee4b9f450e80b10ac26d9fd2e451c1b592`。

没有修改 HCPG、PDP/PEP、证据/审批、ReviewStore、GENERALIZE、Oracle、原实验或原测试。新增代码位于 `frontend/` 与可信演示/测试工具 `demo/`，验收资料另存新的 verification 文件。没有 Qwen 调用、holdout、BumbleBee 或真实患者系统访问。

## 页面与实际能力

| 页面 | 已接通的内容 |
|---|---|
| 系统概览 | 实际认证目录连接检查、配置声明的合成运行模式、四个演示入口、真实客户端最近记录；无记录时为空 |
| 任务工作台 | 结构化人数、血糖求和、平均年龄复核、组合计数、日期分布与授权病例字段；确认后通过真实任务/审批/执行 API |
| 隐私防护中心 | 本客户端收到的状态、跨任务/会话元数据、真实 NOT_RELEASED、替代方案请求与显式确认 |
| 审计与实验 | 实时客户端元数据、审计账号的固定状态摘要、只读的公开历史 P0 HTTP 汇总，分别标明来源 |
| 独立复核窗口 | 另一份凭据的独立 Streamlit 进程；读取后端真实计划、明确批准/拒绝；不接收通用审批令牌和复核签名密钥 |

界面采用白色/浅灰背景、深青绿主色、统一圆角、静态 SVG 标志和少量 CSS。工作台约70%任务与结果、30%上下文。结果前置，参数/时间线折叠。真实模型模式禁用；自然语言输入仅作为未持久化备注，不改变结构化方案，也不冒充 Qwen 理解。

前端不使用不存在的 API。复用 `/v2/catalog`、`/v2/tasks`、`approve`、`execute`、`alternatives`、替代确认、独立 `reviews` 与固定 `audit-summary`。后端没有 `/me`、完整账本或细分风险解释接口，故身份角色标签明确注明来自宿主配置，NOT_RELEASED 不虚构内部原因、候选人数或数学证书。

## 源码结构

```text
frontend/
  app.py                  四页界面与独立复核视图
  config.py               外部客户端配置，SecretStr，不接受后台签名密钥
  client.py               固定回环 HTTP 适配、最小错误、获批载荷白名单
  controller.py           显式任务/执行/替代动作与幂等请求标识
  journal.py              非权威客户端元数据；不缓存医疗结果
  scenarios.py            受控结构化方案，无自然语言匹配器
  assets/                 theme.css、静态 SVG 标志
  .streamlit/config.toml  浅色主题、回环监听、XSRF/CORS保留
  start_demo.ps1 / start.ps1 / test.ps1
  tests/                  单元、AppTest、真实浏览器冒烟
  screenshots/            10张真实截图
  README_zh.md            简明操作说明
demo/
  competition.py          可信宿主准备新合成部署、管理自建进程
  ui_process.py           官方 Streamlit CLI 与宿主停止标记
  verify_frontend.py      可信测试侧真实 HTTP 与原独立 Oracle 对账
  smoke.py                创建独立测试部署、执行、正常停服、保留证据
```

`demo/` 是受信管理/评估命令，不是普通 Agent 工具，不被 Streamlit 应用导入。UI运行模块的静态导入测试禁止 HCPG、SQLite、私有实验/Oracle及子进程控制。全部运行配置、凭据、authority、ledger、registry、证据与原始工件位于仓库外。

## 安全交互与真实流程

普通 UI 只提交业务 template/proposal/session/request_id，不发送 role、principal、权限或账本位置。实际身份和权限由原服务注入/核验。浏览器不取得认证凭据、通用审批令牌或 Review 签名密钥；配置仅由 Streamlit 服务进程读取，Reviewer 配置禁止通用审批令牌。

任务计划来自结构化方案。创建成功、审批 APPROVED/PENDING_REVIEW、执行 RELEASED/NOT_RELEASED 各由真实响应记录；没有生成模型思维链。证据与细分 PDP/HCPG 事件未对外开放，时间线将它们标为后端执行链/客户端回执，未冒充权威审计。

本地 JSON 日志仅保存计划、任务/会话/请求标识、状态、时间和获批工件摘要。医疗值只在当前页面内存展示；刷新不从磁盘取回或重放结果。下载不含医疗数值或凭据。NOT_RELEASED 即使收到错误附带载荷也丢弃。输出字段、操作、实体、分布及数值类型须符合当前申请契约。

任务创建和替代确认在发送前占用持久操作标识；并发/重复动作不会反复创建任务或消耗证据。执行有原请求幂等键；超时不自动重建任务，只提供明确动作核对同一执行请求。断开/503/422均有最小错误提示。新对话只改变UI上下文，不删除任何后端披露历史。

GENERALIZE 先请求真实方案，再由用户勾选语义变化确认，服务创建新任务/证据/审批；没有默认同意。复核必须在8502用不同认证凭据处理，8501再显式继续执行；复核 APPROVED 不计作数据释放。

## 真实测试结果

| 测试 | 真实结果 |
|---|---|
| 前端单元与 Streamlit AppTest | **20 passed，1.07 s**；明确 fixture，不作为真实 HTTP 结论 |
| 完整既有 Agent 回归（P0核心） | **560 passed，79.71 s**；原560项未删除/放宽 |
| HCPG P0 全量 | **182 passed，6.15 s** |
| 原 HCPG | **117 passed，3.57 s** |
| 真实前端 HTTP 适配器 + 独立 Oracle | **PASS**；7个医疗工件语义/数值正确，UNVERIFIABLE=0 |
| 真实 Edge 浏览器全流程 | **PASS**；合法查询、三轮组合、独立复核、显式替代、刷新、真实下载、凭据检查 |
| 真正离线后端的浏览器界面 | **PASS**；连接未通过、执行按钮禁用，没有备用服务 |
| 启动/停服 | **PASS**；双窗口真实页面；STOP后8765/8501/8502可重新独占绑定；单窗口8503也验证 |
| 最终干净展示环境 | **PASS**；启动器等待双窗口健康检查200，浏览器验证真实认证连接及两种分辨率；医疗任务记录为0 |

真实适配器请求通过完整任务创建、独立证据绑定、审批、PDP/PEP和原HCPG。观测结果包括：

- 合法 count、血糖sum、复核后的mean、授权医生病例字段与月份分布返回真实正确值。
- 同主体三轮组合查询使用不同会话，实际为 RELEASED、RELEASED、NOT_RELEASED。Oracle 纳入该主体实际获批的全部数值结果的计数信息及可信公开 N，目标不可恢复，不按 DENY 直接计分。
- 普通科研身份请求治疗任务为实际403，未执行医疗工具。自我复核为实际403；独立 Reviewer 真实批准后再执行成功。
- 替代方案列表不创建新证据绑定；显式确认新增一个绑定和新任务；重复确认不增加绑定。
- 审计账号取得固定状态，科研账号拒绝；未开放原始日志。
- 无效 schema 为真实422；受信测试管理员在私有目录暂时改变固定配置时为真实503，恢复原文件后连接重新通过，未删除历史。
- 没有独立接收签名，工件按 **POSSIBLY_DELIVERED** 保守纳入信息；未将网络/执行错误计为防御成功。全部自动复核标记 **SYNTHETIC_TEST_AUTOMATED**。

真实浏览器分别检查1366×768、1920×1080，无页面横向溢出。截图展示获批值、未释放、独立复核、替代结果、隐私中心、历史HTTP汇总和离线状态；不是静态设计稿。实际下载文件检查没有医疗载荷。渲染页面和浏览器接收消息中未检测到本次演示凭据。

详细公开结果为 `verification/COMPETITION_FRONTEND_V1_RESULTS.json`，通过日志为 `verification/COMPETITION_FRONTEND_V1_LOGS/`。私有原始证据根：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\Competition-V1-20261105
```

该目录与旧 P0 冻结目录不同，旧实验没有覆盖。

## 失败和修复记录

保留各次运行与截图目录。浏览器首轮自动化点击了 React Aria 的隐藏输入，随后改为用户实际可点击的标签；第二轮用列布局中的序号定位选错场景，改为唯一按钮名称；第三轮复核编号尚未提交导致读取按钮不可用，UI改为真正表单提交。全流程在修复后完整重跑通过，不只挑选成功响应。

视觉检查修复了图标字体被全局CSS覆盖、主结果在表单下方、复核技术JSON过度展开的问题。Windows停服测试保留了失败日志：早期控制键转发/关闭尝试留下了自建UI占用，新启动按预期拒绝，未杀未知进程。中途尝试的内部Server封装未通过健康检查，已废弃。最终只运行官方Streamlit CLI，用宿主独有的本地停止标记触发该UI自身的退出信号；没有taskkill、后台管理HTTP接口或安全关闭开关。最终停服端口释放已实际核验。

交付前再次启动未执行医疗任务的 `presentation-ready` 部署。最终检查首次因在线徽标出现两处、第二次因空记录提示含解释文字而发生自动化定位断言错误，均未发起医疗操作；调整定位后完整通过。原失败记录与最终 `lifecycle-check/final-ready.json` 均保留，未计作安全阻断。

## 操作与交付

完整说明见 [frontend/README_zh.md](frontend/README_zh.md)。本机独立前端环境已安装，Streamlit1.66.1/httpx0.28.1/Pydantic2.14.1，pip check无冲突，旧环境未安装新依赖。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
# 新部署：目录必须不存在，不要指定任何冻结实验目录。
.\frontend\start_demo.ps1 -Output 'D:\MedShield-Demo\competition-v1' -Prepare
# 停服后恢复同一部署：不清空历史，不再使用 -Prepare。
.\frontend\start_demo.ps1 -Output 'D:\MedShield-Demo\competition-v1'
# UI单元测试及独立真实HTTP冒烟（先停止展示服务，指定新目录）。
.\frontend\test.ps1 -RealHttp -Output 'D:\MedShield-Demo\http-test-01'
```

打开申请者 <http://127.0.0.1:8501> 与独立复核 <http://127.0.0.1:8502>。输入 `STOP` 回车停止本轮自建进程。所有服务仅绑定回环。默认不连接真实医院、不启动备用后端；未知端口占用会拒绝。演示证据有效期/额度到期由后端失败关闭，前端不能刷新权限或清零账本。

源码和截图已提交；bundle/源码ZIP、SHA-256与恢复校验置于工作区 `outputs/Competition-V1-Release-20261105`。源码包不包含虚拟环境或任何运行凭据/私有工件；恢复依赖按锁文件安装，冻结核心/fixtures仍按既有说明核验。回退仅切回独立源码工作树，不能回滚或删除已披露历史。

## 明确未接通和局限

V1没有真实Qwen规划、开放域医疗问答或自由文本事实核验。模型按钮禁用，备注不触发语义解析。前端不显示细分风险原因/候选集合/数学证明，后端接口未开放这些内容。客户端回执不是权威总账，不能覆盖其他客户端或设备的完整历史；连接状态为最近实际检查结果，带时间，不是持续安全证明。

本地网站没有生产多用户登录。访问8501/8502分别代表其已配置的演示账号；双窗口证明不同后端认证主体，不证明两名自然人或OS身份强隔离。同Windows用户能读取私有目录，不能宣传为生产ACL、医院RBAC或双人强认证。服务重启后旧任务可能失效，但历史披露仍由同一权威账本保留。客户端页面刷新后不再显示磁盘缓存的旧医疗值，这是有意的边界。

本轮不新增隐私算法，不宣称通用推断安全。Streamlit使用[官方导航接口](https://docs.streamlit.io/develop/api-reference/navigation/st.navigation)和[AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest)，所有主要运行结论来自本地真实代码与HTTP/浏览器执行。
