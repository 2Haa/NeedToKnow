> B2-B1 受控事实工具、授权范围与复现命令见 [README_B2B1.md](README_B2B1.md)。

**正式网页入口**  在 VS Code 运行“启动 MedShield Agent”，或双击项目根目录的启动脚本。运行及复现见 [Windows 使用说明](docs/RUN_zh.md)，系统与交接见 [系统说明](docs/SYSTEM_zh.md) 与 [BumbleBee 接入](docs/BUMBLEBEE_INTEGRATION_zh.md)。


> B2-A 起部署与任务授权入口见 [README_B2A.md](README_B2A.md)；旧 B1 服务入口默认禁用。

> B1.1 起旧版服务命令已停用；迁移与启动请见 [README_B11.md](README_B11.md)。

> 3.0-B1 增量功能、当前安全限制与启动命令见 [README_B1.md](README_B1.md) 和 [REPORT_B1_zh.md](REPORT_B1_zh.md)。

# MedShield-Agent 3.0-A

独立的合成数据 Agent 试验项目。使用本地 Qwen3 和 LangGraph 规划，可信服务单独进程接入 HCPG v0.2.1。详细结果及限制见 `REPORT_zh.md`。

## 准备

在 PowerShell 中：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
& $Py -m pytest -q
```

该解释器读取旧项目中已安装的依赖，不导入或修改旧业务代码。依赖直接版本见 requirements.txt，实际实验环境的完整版本快照见 requirements.lock.txt。要新建自己的环境，可执行 `$Py -m venv .venv` 后使用 `.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt`，此安装命令本次未执行。

## 可信服务首次启动

先启动本地 Ollama，确认 `ollama list` 包含 `qwen3:4b`。在可信服务终端中输入两个不同且不少于24个字符的演示令牌：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:MEDSHIELD_SERVICE_TOKEN = Read-Host '服务访问令牌'
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '独立的人工审批令牌'
& $Py -m medshield3.trusted_server --hcpg-root 'D:\research software\python\MedShield-HCPG-Core' --bootstrap-ledger
```

首次启动打印 `HCPG_LEDGER_ID=...`。将该 ID 保存在独立可信配置中；后续重启不要再传 `--bootstrap-ledger`，而应设置 `$env:MEDSHIELD_LEDGER_ID` 为保存的 ID。缺少 ID、账本丢失或 ID 不符都会失败关闭。不要通过删除账本重置历史。

在另一个终端输入相同服务令牌并启动 Agent：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:MEDSHIELD_SERVICE_TOKEN = Read-Host '服务访问令牌'
& $Py -m medshield3.cli
```

逐条检查模型列出的所有指标及筛选，再确认；CLI 随后要求人工输入独立审批令牌。审批令牌不会送给模型。可信服务和 Agent 必须是两个独立进程。演示令牌和明文 localhost HTTP 仅用于本机研究，不能当作生产认证。

## 核心边界

Agent 只持有服务客户端；HCPG、候选结果、SQLite及原始合成数据只在可信服务内使用。规划时模型只能调用提案工具，不执行统计；输出以获批结构化结果为准，模型自由文本不作为医疗事实。人工需要核对方案是否遗漏用户要求。

示例使用同一 Windows 用户运行两个进程，**没有 OS 身份、ACL、文件或内存隔离**。需要独立服务账户与ACL、身份签发和部署验证后，才能抵御同用户任意代码访问。计划及任务状态目前保存在内存，服务重启后须重新提交；披露账本跨重启持久。

