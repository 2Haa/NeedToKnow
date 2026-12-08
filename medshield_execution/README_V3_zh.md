# MedShield Agent V3

本地合成医疗任务工作台。Qwen3:4b 选择候选工具，用户核对计划和申请目的，FastAPI 继续执行原有认证、证据、审批、独立复核和 HCPG 释放检查。计算能力页如实标记两个 BumbleBee 后端为 `UNAVAILABLE`。

## Windows PowerShell 启动

前端使用 V2 已锁定的 Streamlit、LangGraph 和 Ollama 客户端依赖。信任层使用固定的 P0 HCPG `30c39440976c822a9051414adccd774adb3a90bc`。在本机项目根目录执行：

```powershell
$Repo = 'D:\research software\python\MedShield-Agent-3.0'
$BackendPython = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$UiPython = Join-Path $Repo 'frontend\.venv\Scripts\python.exe'
Set-Location -LiteralPath $Repo
git switch frontend/competition-v3-stable
# 只有尚未安装锁定的前端依赖时才需要安装：
# & $UiPython -m pip install -r '.\frontend\requirements-v2-lock.txt'

# 由另一个终端启动本机 Ollama（仅在 11434 尚无本地 Ollama 时）：
# $env:OLLAMA_HOST='127.0.0.1:11434'
# $env:OLLAMA_MODELS='D:\AI\Models\Ollama'
# $env:OLLAMA_NO_CLOUD='1'
# & 'C:\Users\Fighting\AppData\Local\Programs\Ollama\ollama.exe' serve

# 首次用不存在的仓库外路径创建合成部署。
.\frontend\start_v3_demo.ps1 -Python $BackendPython -FrontendPython $UiPython -Output 'D:\MedShield-Demo\v3-stage' -Prepare
# 后续启动：同一命令省略 -Prepare。保留原账本、证据和独立复核历史。
```

打开 [工作台 8501](http://127.0.0.1:8501) 或 [独立复核 8502](http://127.0.0.1:8502)。启动器控制台输入 `STOP` 并回车以停止本次服务。若报告停服异常，核对私有启动日志和端口再继续，保留原部署目录。原 V2 配置和历史可继续用 V2 启动脚本。

## 演示

1. 输入“请统计全体合成患者的人数和平均年龄”，确认仅涉及合成数据。核对两项指标后确认执行。平均年龄待独立复核时，使用 8502 的独立身份处理，然后使用原请求标识继续。
2. 分别查询标签 XAB、XAC 和 XBC 的人数。每轮可使用“新建任务会话”。展示后端真实状态，并保留同一主体的历史。
3. 在任务与隐私记录中进入“结构化演示”，选择“可信安全替代”。精确日期未释放后请求替代方案，核对日期到月份的变化，再显式提交新任务。
4. 输入“请使用 BumbleBee 对合成数据执行 BERT 二方隐私推理”。当前未接通算法时返回 `ALGORITHM_UNAVAILABLE`，不会转为普通统计。

“任务与隐私记录”展示客户端回执与冻结历史验证。刷新可重新查看元数据，获批数值仅在当前浏览器会话保留。页面不会自动重新规划、重放执行或补建未发出的步骤。

## 复现验证

先跑单元回归。Agent 完整回归会独占本机 8765，须先停止演示服务。

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
& $UiPython -m pytest -q -p no:cacheprovider frontend/tests orchestration/tests
& $BackendPython -m pytest -q -p no:cacheprovider tests
```

真实验证按不同部署分别运行。启动另一个独立合成部署后，在第二个终端运行以下命令。每项输出须为新的目录；严格测试要求账本事件数为零，先不要通过浏览器执行其他受保护查询。严格测试保留未通过的原始用例并退出非零。

```powershell
& $UiPython -m demo.verify_v3 --deployment 'D:\MedShield-Demo\v3-strict' --output 'D:\MedShield-Demo\v3-strict-01'
& $UiPython -m frontend.tests.v3_browser_smoke --phase a --deployment 'D:\MedShield-Demo\v3-edge-a' --output 'D:\MedShield-Demo\v3-edge-a-01'
& $UiPython -m frontend.tests.v3_browser_smoke --phase b --deployment 'D:\MedShield-Demo\v3-edge-b' --output 'D:\MedShield-Demo\v3-edge-b-01'
```

原始回执、诊断日志、数据与账本留在各自的外部部署目录。源码包不包含这些运行资料。还原 V3 可从 Git bundle 获取分支，或从源码 ZIP 重新建立前端环境。复现依赖本机已有的 P0 核心、Python 虚拟环境、Edge 与固定摘要的 Ollama 模型。
