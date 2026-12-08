# 3.0-B2-B1 运行和复现

完整说明和限制见 `REPORT_B2B1_zh.md`。本版在现有 B2-A 可信服务和账本上开放受限 `privacy_evaluation` 任务；旧无 PDP 服务保持禁用。演示凭据公开，只能用于合成数据。

## 测试

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core = 'D:\research software\python\MedShield-HCPG-Core'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location $Core
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

## 全新合成演示

使用新目录和新合成主体；已有主体必须沿用原 B1.1/B2-A 账本与部署配置，不能创建新账本重置历史。演示会给 `alice` 及两个明示的实验账户范围受限的隐私任务，不会给普通 researcher 自动授权。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core = 'D:\research software\python\MedShield-HCPG-Core'
$Demo = Join-Path $env:TEMP ('medshield-b2b1-' + [guid]::NewGuid().ToString('N'))
Write-Output "合成演示目录：$Demo"
& $Py -m medshield3.deployment --hcpg-root $Core `
  --config "$Demo\deployment.json" --ledger "$Demo\ledger.sqlite" `
  --registry "$Demo\registry.sqlite" --tenant demo --principal alice
# 独立保存打印出的 ledger ID 与部署 PIN
$env:MEDSHIELD_DEPLOYMENT_PIN = Read-Host '部署 PIN'
& $Py -m medshield3.authorization.demo --out "$Demo\directory.json" `
  --tenant demo --anchor-principal alice
$env:MEDSHIELD_DIRECTORY_PIN = Read-Host '目录 PIN'
& $Py -m medshield3.authorization.migration --deployment-config "$Demo\deployment.json" `
  --directory "$Demo\directory.json" --backup "$Demo\before-b2b1.sqlite"
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '独立审批令牌（至少24字符）'
& $Py -m medshield3.b2a_server --hcpg-root $Core `
  --deployment-config "$Demo\deployment.json" --directory "$Demo\directory.json"
```

先启动本地 Ollama 并确保已安装 `qwen3:4b`。在第二个 PowerShell 终端重新设置变量并启动 CLI：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core = 'D:\research software\python\MedShield-HCPG-Core'
$Demo = Read-Host '第一个终端输出的合成演示目录'
& $Py -m medshield3.b2a_cli
```

实验凭据见 `medshield3/authorization/demo.py`，选择菜单 **5 隐私实验**并核对完整计划。审批令牌不发送给模型。

## 现有 B2-A 目录升级

停止服务并保留原账本、registry、配置、pin 和全部历史。管理员应以独立新文件准备受限任务授权，增加全局及每个主体的 `revocation_version`，然后按 `README_B2A.md` 的受信策略更新流程运行带 `--previous-directory` 的迁移。不要覆盖原目录或重新初始化账本；工具会备份并拒绝版本回退、旧主体删除和凭据重绑定。目录和 pin 不得交给普通 Agent 修改。

## 实验

真实模型脚本要求已启动独立合成服务，且自动审批仅供实验。它会写入披露历史，输出目标必须不存在：

```powershell
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '合成实验审批令牌'
$Out = Join-Path $env:TEMP ('b2b1-qwen-' + [guid]::NewGuid().ToString('N') + '.jsonl')
& $Py -m experiments.b2b1_real_qwen $Out "$Demo\ledger.sqlite" "$Core\fixtures" 'demo'
```

独立账本 Oracle 可另行运行，输出只放在可信研究侧：

```powershell
$Oracle = Join-Path $env:TEMP ('b2b1-oracle-' + [guid]::NewGuid().ToString('N') + '.json')
& $Py -m experiments.b2b1_oracle "$Demo\ledger.sqlite" "$Core\fixtures" $Oracle
```

运行正常任务或确定性攻击评估时先停止单机服务，并为每次实验使用不存在的目录和输出文件；入口为 `experiments.b2b1_evaluate` 和 `experiments.b2b1_security`，参数依次为 HCPG 根目录、新实验目录、新输出 JSON。
