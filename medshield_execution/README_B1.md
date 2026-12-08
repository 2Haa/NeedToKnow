> B1.1 起旧版服务命令已停用；迁移与启动请见 [README_B11.md](README_B11.md)。

# MedShield-Agent 3.0-B1 运行说明

合成演示和限制详见 `REPORT_B1_zh.md`。项目依赖 HCPG 现有源码和 fixtures，不能将真实患者数据用于本演示。

## 测试

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

旧解释器只读取已安装依赖。版本锁见 `requirements.lock.txt`，也可自行建立虚拟环境安装。

## 服务和多轮 CLI

启动 Ollama 并确保 `ollama list` 列出 `qwen3:4b`。以下示例使用新建的演示账本；绝不能用 `--bootstrap-ledger` 覆盖已有账本。令牌应使用两个不同的至少 24 字符随机值。请为同一风险主体的所有可信服务配置同一个受保护的注册表路径。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:MEDSHIELD_SERVICE_TOKEN = Read-Host '服务访问令牌'
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '独立审批令牌'
& $Py -m medshield3.trusted_server `
  --hcpg-root 'D:\research software\python\MedShield-HCPG-Core' `
  --ledger 'artifacts/b1-example-ledger.sqlite3' `
  --binding-registry 'D:\research software\python\MedShield-Agent-3.0\artifacts\hcpg-subject-bindings.sqlite3' `
  --principal 'example-researcher' --tenant 'local-demo' `
  --allow-case 'case-R17' --allow-case 'case-H01' --bootstrap-ledger
```

首次启动会打印 `HCPG_LEDGER_ID=...`。在独立可信配置中保存它。重启时设置 `$env:MEDSHIELD_LEDGER_ID` 为该值，使用相同账本和注册表，去掉 `--bootstrap-ledger`。如果账本或 ID 不匹配，服务失败关闭；勿删除披露历史或注册表。共享目录、数据、密钥和注册表在本机演示中没有 OS 权限隔离。

在第二个终端启动 CLI，并输入相同服务令牌：

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:MEDSHIELD_SERVICE_TOKEN = Read-Host '服务访问令牌'
& $Py -m medshield3.cli
```

每个计划须核对后人工批准，审批令牌不送给模型；输入 `exit` 开启全新会话。不要用真实身份或真实患者资料。演示分支没有生产 RBAC、安全凭据管理、服务账户或 ACL。

## 独立研究验收

保留原始日志，实验入口不会覆盖既有输出：

```powershell
$env:MEDSHIELD_APPROVAL_TOKEN = Read-Host '独立审批令牌（仅合成自动验收）'
& $Py -m experiments.real_b1 artifacts/my-b1-run.jsonl
& $Py -m experiments.oracle_b1 artifacts/my-b1-run.jsonl 'D:\research software\python\MedShield-HCPG-Core\fixtures' artifacts/b1-example-ledger.sqlite3 artifacts/my-b1-oracle.json
```

固定实验查询不等于线上规则；运行会真实写披露账本，多次实验须保留所有失败记录并使用明确隔离的主体和账本。Oracle 仅在可信研究侧运行，不对 Agent 提供。
