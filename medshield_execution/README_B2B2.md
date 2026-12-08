# B2-B2：可信任务证据、独立复核和固定审计状态

请阅读 `REPORT_B2B2_zh.md`。这里的凭据、样本、身份和自动复核仅供合成数据研究；不能连接真实患者数据。B1.1 的单主机、单可信服务与原账本连续性约束仍然适用。

## 完整回归（服务须先停止，避免单实例锁冲突）

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

## 新建独立合成实验部署

以下只为一个**新建合成主体**创建实验账本；不要用它替换现有主体的账本。每次运行使用新的临时目录。`$Py` 可指向安装了 `requirements.lock.txt` 的 Python 3.12 环境，这里借用原有环境的解释器，不修改原 Agent 源码。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$Hcpg = 'D:\research software\python\MedShield-HCPG-Core'
$Lab = Join-Path $env:TEMP ('medshield-b2b2-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Lab | Out-Null

& $Py -m medshield3.deployment --hcpg-root $Hcpg `
  --config "$Lab\deployment.json" --ledger "$Lab\ledger.sqlite" `
  --registry "$Lab\registry.sqlite" --tenant 'synthetic-lab' --principal 'alice'
$env:MEDSHIELD_DEPLOYMENT_PIN = (Get-FileHash -LiteralPath "$Lab\deployment.json" -Algorithm SHA256).Hash.ToLowerInvariant()

& $Py -m experiments.b2b2_demo_directory --out "$Lab\directory.json" `
  --tenant 'synthetic-lab' --anchor-principal 'alice'
$env:MEDSHIELD_DIRECTORY_PIN = (Get-FileHash -LiteralPath "$Lab\directory.json" -Algorithm SHA256).Hash.ToLowerInvariant()
& $Py -m medshield3.authorization.migration --deployment-config "$Lab\deployment.json" `
  --directory "$Lab\directory.json" --backup "$Lab\directory-backup.sqlite"

& $Py -m medshield3.authorization.evidence_demo --directory "$Lab\directory.json" `
  --output "$Lab\evidence.json" --per-grant 12 --catalog-version 1
$env:MEDSHIELD_EVIDENCE_PIN = (Get-FileHash -LiteralPath "$Lab\evidence.json" -Algorithm SHA256).Hash.ToLowerInvariant()
& $Py -m medshield3.authorization.evidence_migration --deployment-config "$Lab\deployment.json" `
  --directory "$Lab\directory.json" --catalog "$Lab\evidence.json" --backup "$Lab\evidence-backup.sqlite"

$env:MEDSHIELD_REVIEW_SECRET = 'synthetic-review-secret-0123456789-unique'
$env:MEDSHIELD_APPROVAL_TOKEN = 'synthetic-approval-token-0123456789'
& $Py -m medshield3.authorization.review_migration --deployment-config "$Lab\deployment.json" `
  --directory "$Lab\directory.json" --backup "$Lab\review-backup.sqlite"

& $Py -m medshield3.b2a_server --hcpg-root $Hcpg `
  --deployment-config "$Lab\deployment.json" --directory "$Lab\directory.json" `
  --evidence-catalog "$Lab\evidence.json"
```

这些注册操作只由可信管理员离线执行，都会在变更前备份。合成凭据是公开的，见 `medshield3/authorization/demo.py` 的 `CREDENTIALS`；review secret 与计划确认令牌必须不同，且均不能与身份凭据相同。真实部署不得使用这些示例身份、预签发证据、密钥或目录。

第二个 PowerShell 中启动申请人：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m medshield3.b2a_cli
```

例如以合成 `researcher` 凭据登录，提出平均年龄，选择科研任务，使用上面的合成审批令牌确认。若进入待复核，保留 CLI 中的任务和复核编号。第三个 PowerShell 中启动独立复核人：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m medshield3.b2b2_reviewer_cli
```

使用合成 `reviewer` 的独立凭据并输入复核编号；确认显示的范围后输入 `approve` 或 `reject`。批准后回到申请人终端按其提示输入 `:resume <任务编号>`。`audit_review` 只允许 auditor 获取固定状态，不包含事件数；其他主体不能获得该状态。可输入 `:audit-status` 或由 Qwen 规划固定状态工具。

每张受信证据只绑定一次任务。示例可离线生成递增 `--catalog-version` 的新目录并以 `evidence_migration --previous-pin <旧摘要>` 登记，保留已有绑定；不要删除 registry 以补充额度。已有部署的迁移必须停服、备份原账本和 anchor、固定同一账本身份，再依次登记可信身份目录、可信证据、复核密钥；具体以 `README_B11.md`、`README_B2A.md` 的原有账本迁移约束及本报告为准。迁移前应保存并核验备份，不能用新实验账本重置历史。

## 真实本地 HTTP 验收重跑

先停止占用全机单实例锁和 8765 端口的服务，确认本机 Ollama 有本地 `qwen3:4b`。每个命令使用全新的临时合成部署，不修改现有实验；输出路径必须不存在：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
Remove-Item Env:B2B2_EXPERIMENT_MODE -ErrorAction SilentlyContinue
& $Py -m experiments.b2b2_real_http_qwen "artifacts\qwen-$([guid]::NewGuid().ToString('N')).jsonl"
$env:B2B2_EXPERIMENT_MODE = 'deterministic'
& $Py -m experiments.b2b2_real_http_qwen "artifacts\http-fixture-$([guid]::NewGuid().ToString('N')).jsonl"
Remove-Item Env:B2B2_EXPERIMENT_MODE
```

第一组是真实模型；第二组是明确标记为 `DETERMINISTIC_FIXTURE` 的确定性计划。实验中的复核由独立合成身份自动执行，标记 `SYNTHETIC_TEST_AUTOMATED`，不代表真人复核。两组服务都以本机同一 Windows 用户运行，两个进程本身不能防止同账户读取本地数据。
