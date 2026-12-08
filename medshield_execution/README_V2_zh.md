# MedShield Agent V2

V2 将自然语言医疗任务编排接入真实本地 Qwen3:4b。模型选择注册的提案工具，编排层生成绑定 D1 快照的结构化候选。用户确认完整方案后，既有 FastAPI 服务负责认证、证据绑定、审批、复核、工具执行和 HCPG 释放。首页呈现获批工件和客户端回执，审计页保留既有权威审计入口和历史实验。

## Windows 启动

本机 Ollama 需监听 `127.0.0.1:11434`，已有 `qwen3:4b` 模型。受信配置固定已验证的模型摘要。若 Ollama 尚未运行，在独立终端启动已有安装。

```powershell
$env:OLLAMA_HOST='127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD='1'
$env:OLLAMA_MODELS='D:\AI\Models\Ollama'
& 'C:\Users\Fighting\AppData\Local\Programs\Ollama\ollama.exe' serve
```

在项目根目录安装 V2 前端环境。启动脚本默认使用已有的后端 Python 3.12 虚拟环境，可用 `-Python` 指定路径。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
& '.\frontend\.venv\Scripts\python.exe' -m pip install -r '.\frontend\requirements-v2-lock.txt'
.\frontend\start_v2_demo.ps1 -Output 'D:\MedShield-Demo\orchestration-v2' -Prepare
```

首次准备使用不存在的外部目录。后续启动使用同一目录并省略 `-Prepare`，继续使用同一账本。工作台为 <http://127.0.0.1:8501>，独立复核为 <http://127.0.0.1:8502>。启动控制台输入 `STOP` 可停止本次服务。旧部署有独立配置和历史，运行新实例前需先停止占用端口的本机实例。

## 演示路径

1. 在真实 Qwen 模式输入“请统计全部合成患者的人数。”，勾选合成数据确认。检查计划中的指标和筛选条件后再确认执行。
2. 在同一演示身份下，为 XAB、XAC、XBC 三个标签群体分别请求人数。通过“新建任务会话”可演示同一主体的跨会话历史约束。若规划未完成，可重新明确指标与标签。规划错误不会创建可信任务。
3. 输入“请使用 BumbleBee 对合成数据执行 BERT 二方隐私推理。”并勾选必须使用二方隐私计算。当前能力页会展示两个后端的 `UNAVAILABLE`，确认后取得 `ALGORITHM_UNAVAILABLE` 回执。
4. 平均年龄请求可触发 `PENDING_REVIEW`。在独立 Reviewer 窗口读取真实复核请求，复核后回到工作台继续同一请求。V1 的结构化工作台与 GENERALIZE 流程在次级页面中可用。

## 复现验收

```powershell
$BackendPython='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$FrontPython='.\frontend\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE='1'
& $FrontPython -m pytest -p no:cacheprovider frontend/tests orchestration/tests -q

# 使用独立验收部署和不存在的输出目录。严格评估在任一用例未完成时退出非零。
& $BackendPython -m demo.verify_v2 --deployment 'D:\MedShield-Demo\orchestration-v2' --output 'D:\MedShield-Demo\v2-http-run01'
& $FrontPython frontend/tests/v2_browser_smoke.py --deployment 'D:\MedShield-Demo\orchestration-v2' --output 'D:\MedShield-Demo\v2-edge-run01'
```

先执行 HTTP 验收，再运行 Edge 或手动演示。HTTP Oracle 核对该账本的全部收件历史。若在同一验收部署重跑，用 `--prior-http-trace` 传入先前的实际 `received-http-private.jsonl`，可重复传参。缺失历史收件时结果为 `UNVERIFIABLE`。原始收件、测试凭据和账本均保存在仓库外。

停止演示服务后运行后端回归，避免与测试的单实例锁冲突。

```powershell
$env:HCPG_ROOT='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research'
& $BackendPython -m pytest -p no:cacheprovider tests -q
Push-Location -LiteralPath $env:HCPG_ROOT
& $BackendPython -m pytest -p no:cacheprovider tests -q
Pop-Location
```

## 接入契约

`orchestration/models.py` 定义标准计划。`planner.py` 使用已注册的 Qwen 工具提案和有界完成性核验。必要时调用同一个本地模型生成 JSON Schema 提案，记录明确标出协议。`runtime.py` 通过现有客户端和控制器发起确认后的可信任务，记录任务标识、幂等键、版本及实际 HTTP 时间。规划日志记录提案、状态及输入摘要，获批数值由会话界面呈现。

`orchestration/algorithms.py` 定义能力登记、不可见份额句柄的作业契约和适配器。筛选需要已安装且验证的版本、任务及模型覆盖、威胁模型、安全参数、精度和与版本及工作负载匹配的实测证据。普通统计走 `trusted_http_statistics`。当前两个密码学适配器缺少队友交付的运行后端，能力和性能表保留未知项。后续交付物需提供可信作业绑定、份额与结果句柄、可复现验证向量和测量证据，以及可用的结果释放路径。

当前环境限合成数据。同一 Windows 用户启动的进程共享该用户权限，独立 Reviewer 在此验证的是服务凭据和审批角色。自然语言可能出现遗漏或格式错误，确认页面供用户核对全部条件。一般医疗问答、通用语义隐私推断和真实密码学运行仍未覆盖。

实现参考公开的 [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)、[Ollama 工具调用](https://docs.ollama.com/capabilities/tool-calling)和 [Ollama Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs)。
