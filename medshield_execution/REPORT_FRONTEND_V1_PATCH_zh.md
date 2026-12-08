# 前端 V1 四项维护补丁

起点：`frontend/3.0-competition-v1` / `49f5a1397253a6808c573a7392b4c1158e6e3653`。本轮只修改前端及其测试/验收资料。可信后端、HCPG、授权、证据、复核、GENERALIZE、Oracle 和原实验源码均未修改，旧截图与结果没有覆盖。

## 修改

1. **受控传输异常**：`client.py` 在保留 TIMEOUT/OFFLINE 分类后捕获其余 `httpx.RequestError`，包括 RemoteProtocolError、LocalProtocolError。抛出固定 REQUEST_ERROR 文案并隐藏原异常链。`controller.py` 将其记为 UNCERTAIN；执行阶段保留原 task_id、request_id 和 pending_stage。没有自动新建任务或自动重试；显式核对仍使用原幂等键。创建阶段交付未知也不能重复创建。
2. **只读元数据访问**：`journal.py` 的 operations()/export() 使用只读事务，保留同一线程锁、Windows 跨进程字节范围锁、scope 验证和快照复制，不创建或替换 JSON，不改变其 mtime。写事务仍使用临时文件、fsync 和原子 replace。协调用的目录及 `.lock` 文件可以创建，不属于医疗缓存/JSON 写入。
3. **小分布静态显示**：至多8个标签的获批 histogram 使用原生静态 `st.table`，更大的分布保留原 dataframe。只调小表格单元格间距，未改变标签、顺序或获批人数，也未重新设计主题。
4. **真实三轮截图**：工作台增加同一 chain_id 的实际回执小表，直接读取客户端已记录的状态。没有固定第三轮拒绝规则；单元负例验证第三轮 UNCERTAIN 仍原样显示。新增两种分辨率的组合阻断和完整六行分布截图，置于 `frontend/screenshots/v1-patch/`。

并发测试发现旧锁代码还会在取得锁前写初始化字节：新锁文件可能已有另一进程锁住该区域，写入会出现 PermissionError。Windows 允许锁定 EOF 后的范围，因此去掉无必要的初始化写入，直接获取相同字节范围锁；未移除或放宽互斥。

## 本轮真实结果

| 范围 | 结果 |
|---|---|
| 首次定向复现（FIXTURE） | 9 failed / 4 passed；原始日志保留 |
| 修复后首次全前端（FIXTURE） | 1 failed / 33 passed；发现上述初始化锁竞争，日志保留 |
| 最终前端单元/AppTest | **35 passed，4.20 s**：原20项保留，新增15项 |
| Agent 原全量回归（P0核心） | **560 passed，101.63 s** |
| P0 HCPG 全量 | **182 passed，6.39 s**；核心仍为 `30c39440976c822a9051414adccd774adb3a90bc` |
| REAL_LOCAL_HTTP 适配器冒烟 | **PASS**；7个获批医疗工件语义/真值正确，UNVERIFIABLE=0 |
| 独立 Oracle（同次 HTTP） | 实际获批信息与公开 N 不能恢复组合目标；工件按 POSSIBLY_DELIVERED 计入 |
| REAL_LOCAL_BROWSER_AND_HTTP / Edge | **PASS**；完整流程、两种分辨率、六行静态分布、三轮回执与拒绝均可见 |

15项新增回归包含协议/通用 RequestError、异常文本抑制、执行及创建的不确定性、原幂等键显式重试、缺失文件只读、mtime/字节不变、scope/损坏拒绝、线程读写、并发纯读、3个独立进程竞争同一操作、静态小分布与原值保留、不同查询链隔离。原子写入和幂等行为未退化。

真实 HTTP 继续经过既有任务创建、证据绑定、审批/PDP/HCPG，包括合法 count/sum/mean、角色拒绝、自我复核拒绝与独立复核批准、显式 GENERALIZE 新任务、422/503 最小反馈。没有使用 TestClient 冒充网络 HTTP，没有调用 Qwen 或运行保留集。

Edge 最终 `edge-05` 实际观察 `RELEASED → RELEASED → NOT_RELEASED`，并逐个检查表格和拒绝提示位于1366×768、1920×1080视口内。六行 histogram 均在单一视口可见、无内部滚动；刷新不重放医疗结果，下载无医疗值，页面及接收帧未检测到演示凭据。独立复核自动操作标记 SYNTHETIC_TEST_AUTOMATED。

结束独立测试服务后，已使用同一原 `presentation-ready` 配置恢复展示服务，没有重新准备数据或账本。真实浏览器再次访问首页、审计页和刷新后，原客户端 JSON 的 mtime 与字节摘要均不变；未发起医疗任务。申请者8501、独立复核8502可继续使用。

## 失败记录与来源

所有运行保存在新外部目录，不覆盖原 V1/P0：

```text
D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\Frontend-V1-Patch-20261105
  logs/                     首次失败、中间失败、最终回归与冒烟
  real-http-01/             独立真实HTTP部署、真实收件及原Oracle核验
  browser-deployment/       浏览器全过程同一部署/账本，失败后没有清空
  edge-01 ... edge-05/      每次独立输出；前四次失败记录及最终完整通过
```

Edge-01 保留了提交后原表单滚动位置，检查到回执/提示未同时在视口；仅通过正常滚动复查。Edge-02 折叠面板的可见性检查存在异步切换竞争；Edge-03 将 combobox 的 value 错当文本；Edge-04 定位到了嵌套 summary。最终按实际控件值、直接子元素和正常滚动定位后完整重跑通过。这些自动化失败没有计作安全阻断。所有重跑沿用原浏览器实验 ledger/authority，未删除披露历史。

公开汇总为 `verification/FRONTEND_V1_PATCH_RESULTS.json`，通过与失败日志为 `verification/FRONTEND_V1_PATCH_LOGS/`。日志中的测试凭据字符串仅为明确的 MockTransport/AppTest fixture；真实运行凭据、SQLite、authority、原始工件仍在仓库外。

## PowerShell 复现

先在现有展示启动控制台输入 STOP，避免端口/单实例竞争。使用独立新输出目录，不重用冻结实验目录。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
$Py='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:HCPG_ROOT='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research'
.\frontend\test.ps1
& $Py -m pytest -p no:cacheprovider tests -q
Push-Location -LiteralPath $env:HCPG_ROOT
& $Py -m pytest -p no:cacheprovider tests -q
Pop-Location
& $Py -m demo.smoke --output 'D:\MedShield-Demo\v1-patch-http-01'
# 独立控制台启动浏览器实验服务；目录必须为新目录。
.\frontend\start_demo.ps1 -Output 'D:\MedShield-Demo\v1-patch-browser-01' -Prepare
# 另一控制台执行（输出目录也必须不存在）。
& .\frontend\.venv\Scripts\python.exe frontend/tests/browser_smoke.py --deployment 'D:\MedShield-Demo\v1-patch-browser-01' --output 'D:\MedShield-Demo\v1-patch-edge-01'
```

恢复旧展示部署时省略 `-Prepare`；源码回滚不回滚或删除任何 ledger/registry/authority。原 `competition-frontend-v1-verified` 标签保持不变。

本轮前端细节已收口。仍为结构化演示，不冒充 Qwen 规划；同 Windows 用户及本地两个凭据窗口仍非生产登录/ACL隔离。真实 Qwen 规划集成属于下一阶段，本次没有开始。
