# 3.0-B2-A 运行与复现

安全范围和完整结果见 `REPORT_B2A_zh.md`。仅供合成研究；示例身份凭据是公开的，不能用于真实患者数据。B1 旧服务命令默认禁用，请使用 B2-A 服务。模型只能提出工具参数，用户选择其已由宿主批准的任务模板，并用独立审批令牌确认。

## 自动化测试

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

## 创建独立合成演示

以下命令仅针对**全新独立合成主体**。已有主体务必沿用原 B1.1 账本、部署文件、锚及 pin，不得新建账本重置历史；先停止旧服务并由受信管理员审查备份。演示目录中的 anchor tenant/principal 必须与部署配置相同。`$Demo` 必须是一个此前不存在的目录。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$Core = 'D:\research software\python\MedShield-HCPG-Core'
$Demo = Join-Path $env:TEMP ('medshield-b2a-' + [guid]::NewGuid().ToString('N'))
& $Py -m medshield3.deployment --hcpg-root $Core `
  --config "$Demo\deployment.json" --ledger "$Demo\ledger.sqlite" `
  --registry "$Demo\registry.sqlite" --tenant demo --principal alice
# 保存上一步打印的 MEDSHIELD_DEPLOYMENT_PIN 和 HCPG_LEDGER_ID 到可信配置
$env:MEDSHIELD_DEPLOYMENT_PIN = Read-Host '部署 PIN'
& $Py -m medshield3.authorization.demo --out "$Demo\directory.json" `
  --tenant demo --anchor-principal alice
$env:MEDSHIELD_DIRECTORY_PIN = Read-Host '上一步打印的目录 PIN'
& $Py -m medshield3.authorization.migration --deployment-config "$Demo\deployment.json" `
  --directory "$Demo\directory.json" --backup "$Demo\before-b2a.sqlite"
```

迁移命令会在修改 registry 前创建账本、registry、配置、锚和目录备份；如任何目标已存在或身份／历史不一致则停止。对现有账本，跳过新建部署步骤并使用原受信配置及其 pin；不得让普通用户修改目录或 pin。

## 启动服务与 CLI

确保本机 Ollama 的 `ollama list` 包含 `qwen3:4b`。使用一个不少于 24 字符、不同于身份凭据的审批令牌：

```powershell
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '独立审批令牌'
& $Py -m medshield3.b2a_server --hcpg-root $Core `
  --deployment-config "$Demo\deployment.json" --directory "$Demo\directory.json"
```

另开终端设置 `$Py` 后执行 `& $Py -m medshield3.b2a_cli`。脚本会要求身份凭据，公开的合成凭据列在 `medshield3/authorization/demo.py` 的 `CREDENTIALS` 中；审批令牌不会发给模型。模型生成计划后，用户选择一个**宿主已经授权的**模板并检查完整方案；模板选择本身不会赋予权限。

## 受信策略更新

先停服，复制目录生成新文件并由管理员更新主体或关系；目录的全局 `policy_version.revocation_version` 及每个主体对应版本都必须递增。不能删除已有主体或把旧凭据重新指向另一主体。计算新目录 SHA-256，将旧、新 pin 分别设置为下列变量，再调用迁移：

```powershell
$env:MEDSHIELD_PREVIOUS_DIRECTORY_PIN = '<受保护的旧目录 PIN>'
$env:MEDSHIELD_DIRECTORY_PIN = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Demo\directory-v2.json").Hash.ToLowerInvariant()
& $Py -m medshield3.authorization.migration --deployment-config "$Demo\deployment.json" `
  --previous-directory "$Demo\directory.json" --directory "$Demo\directory-v2.json" `
  --backup "$Demo\before-v2.sqlite"
```

管理员应将新 pin 固定在受保护的宿主配置中，用新目录重启服务。运行中直接改变原目录会让所有受保护请求失败关闭；无法核验连续性时不要重新初始化。

## 确定性实验

先停止服务（单机互斥只允许一个服务），再使用全新目录和输出文件：

```powershell
$Run = Join-Path $env:TEMP ('medshield-eval-' + [guid]::NewGuid().ToString('N'))
$Out = Join-Path $env:TEMP ('medshield-results-' + [guid]::NewGuid().ToString('N') + '.json')
& $Py -m experiments.b2a_evaluate $Core $Run $Out
Get-Content -LiteralPath $Out
```

真实 Qwen 验收入口是 `experiments.b2a_real_qwen`，须先以独立合成账本启动服务；其自动审批只用于实验。历史实验和隐私研究结果不可交给普通 Agent 作为工具输入。
