# 3.0-B1.1 运行和迁移

该版本替换 B1 的服务启动命令。先读 `REPORT_B11_zh.md`；只支持单台 Windows 的单可信服务实验，必须保护配置文件、pin、账本、注册表及其备份。旧的 `create_app` 仅为原测试保留，默认禁用，不得作为服务使用。

## 复现测试

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

## 一次性预配置：已有账本迁移

由可信管理员停止所有旧服务并备份整个旧账本及 anchor。对已有主体必须沿用其账本和先前独立保存的 ledger ID；下例路径和主体须替换成实际的可信配置。目标配置与注册表须不存在。两文件不可由普通 Agent 修改。该操作不会改写旧实验日志。

```powershell
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
& $Py -m medshield3.deployment `
  --hcpg-root 'D:\research software\python\MedShield-HCPG-Core' `
  --config 'D:\MedShieldTrusted\deployment.json' `
  --registry 'D:\MedShieldTrusted\binding.sqlite3' `
  --ledger 'D:\MedShieldTrusted\existing-ledger.sqlite3' `
  --tenant 'local-demo' --principal 'demo-researcher' `
  --adopt-existing-ledger --expected-ledger-id '<事先保存的账本ID>'
```

将打印的 `MEDSHIELD_DEPLOYMENT_PIN` 保存在受保护的宿主配置中。对全新、独立合成主体，可以省略最后一行以创建空实验账本；**不可用新账本重置已有主体的历史**。预配置由受信管理员执行，不能开放给普通 Agent 或终端用户。

## 启动可信服务

```powershell
$env:MEDSHIELD_DEPLOYMENT_PIN = Read-Host '预先保存的受信部署摘要'
$env:MEDSHIELD_SERVICE_TOKEN = Read-Host '服务访问令牌（至少24位）'
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '不同的审批令牌（至少24位）'
& $Py -m medshield3.trusted_server `
  --hcpg-root 'D:\research software\python\MedShield-HCPG-Core' `
  --deployment-config 'D:\MedShieldTrusted\deployment.json' `
  --allow-case 'case-R17' --allow-case 'case-H01'
```

第二终端用相同服务令牌执行 `& $Py -m medshield3.cli`。宿主必须限制病例范围并固定部署配置及摘要；不能让 Agent 选择账本、身份或 registry。仅允许一个服务进程；不支持跨机器多实例。

Oracle 用法和合成记录见报告。若注册表缺失、账本/检查点不一致或进程中断后启动失败，不要重新初始化；先对照受保护的审计和备份由管理员处理。没有独立接收端见证时，Oracle 只能保守判为可能交付。
