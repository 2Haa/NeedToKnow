# Windows 启动与开发

直接在 VS Code 打开原项目 `D:\research software\python\MedShield-Agent-3.0`。运行任务 **启动 MedShield Agent**，或双击根目录的 **启动 MedShield Agent.bat**。启动器会核对本地 Ollama 的 Qwen3:4b 与 Phi-4 Mini 固定摘要。启动后打开 [产品首页](http://127.0.0.1:8501/) 并点击进入智能工作台。[独立复核](http://127.0.0.1:8502/)在另一端口。

平时复用 `D:\MedShield-Demo\v3-stage`。也可为另一套合成部署设置 `MEDSHIELD_DEPLOYMENT` 或传入 `-Deployment`。首次找不到部署时脚本显示准确路径，输入 `YES` 后才创建。使用自己明确指定的新目录时也可以传 `-Initialize`。以后对同一目录启动时省略 `-Initialize`。外部部署中的账本、证据、审核记录、authority 及 `formal-web.key` 都需要一并保留。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
.\scripts\dev.ps1
# 修改网页源码后构建并启动
.\scripts\dev.ps1 -Build
# 在另一个终端停止受管服务
.\scripts\dev.ps1 -Stop
```

停止也可双击 **停止 MedShield Agent.bat**。启动器通过私有控制目录发送停止信号，等待自己创建的进程收尾。若 8765、8501 或 8502 已被占用，它显示端口和能查询到的 PID、程序名。旧 Streamlit V3 请从原启动终端通过 Ctrl+C 或 STOP 停止。正式 EVCG 启用后的账本继续通过上述正式入口启动。源码回退验证使用独立的历史验收环境，保留当前账本及 authority。

## 环境与新电脑初始化

- Python 3.12 与项目的 `requirements.lock.txt`。当前电脑优先使用项目根 `.venv` 或已有的后端虚拟环境。可用 `-Python` 和 `-WebPython` 指定已安装锁定依赖的环境。正式网页无需 Streamlit 环境。Edge 验收使用已有 Playwright Python 环境。
- 已运行的本地 Ollama 与锁定摘要的 Qwen3:4b。启动器在 11434 核验模型摘要，端点不可达或版本不同会给出错误。Ollama 由本机工具或原终端管理。
- 首次构建及更新网页需要 Node.js 与 pnpm。项目用 `web/pnpm-lock.yaml` 和 `web/pnpm-workspace.yaml` 锁定依赖与构建策略。安装到 `web/node_modules`。启动时已有 `web/dist` 就由本机 BFF 直接提供成品。Vite 不作为演示进程。
- P0 候选 HCPG 使用 `30c39440976c822a9051414adccd774adb3a90bc`。在新电脑还原经核验的 HCPG P0 源码，确认 `verification/P0_CORE_LOCK.json` 所列版本与文件摘要，然后用 `-CoreRoot` 指向其根目录。初始化仍走已有的受信合成数据流程。

```powershell
py -3.12 -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r '.\requirements.lock.txt'
Push-Location web
pnpm.cmd install --frozen-lockfile
pnpm.cmd run build
Pop-Location

.\scripts\dev.ps1 -Deployment 'D:\MedShield-Demo\formal-demo' -CoreRoot 'D:\MedShield-Core\HCPG-P0' -Initialize
```

控制目录默认为 `%LOCALAPPDATA%\MedShield-Agent-3.0`，独立验收可用 `-ControlRoot` 或 `MEDSHIELD_CONTROL_DIR`。启动与停止必须使用同一控制目录。服务日志位于外部部署的 `launch-logs`。开发时可在停止后运行 `pnpm.cmd --dir web run build`，然后从 VS Code 重启正式网页。

## 验收入口

```powershell
$Backend = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$EdgeTests = '.\frontend\.venv\Scripts\python.exe'
& $Backend -m pytest -q web/tests/test_bff.py
& $EdgeTests -m pytest -q frontend/tests orchestration/tests
pnpm.cmd --dir web test

# 用单独的 -Deployment 和 -ControlRoot 初始化空的合成验收环境。
& $EdgeTests -m web.tests.edge_acceptance --deployment 'D:\MedShield-Demo\web-check' --output 'D:\MedShield-Demo\web-proof\edge-live'
# 用相同部署目录正常停止再启动，然后验证同一会话与权威账本。
& $EdgeTests -m web.tests.edge_acceptance --phase restart --deployment 'D:\MedShield-Demo\web-check' --output 'D:\MedShield-Demo\web-proof\edge-restart'
```

Edge 验收输出中带 `private` 的文件含本机测试会话信息，只保存在仓库外。运行 560 项 Agent 回归前释放端口与 HCPG 单实例锁。原 HCPG 回归在对应核心目录运行 `python -m pytest -q tests`。交接只打包版本控制内的源码及公开证据。
