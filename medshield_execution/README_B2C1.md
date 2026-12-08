# B2-C1 Windows 复现

本轮只运行开发集冒烟；先停止已运行的 MedShield 可信服务，避免单实例锁或 8765 端口冲突。私有数据必须生成在 Agent 仓库外。这里新建的合成主体和账本只用于实验，不可替代既有主体历史。无需云服务或 Qwen 调用。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
$Lab = Join-Path $env:TEMP ('medshield-b2c1-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Lab | Out-Null

& $Py -m experiments.b2c.generator --split dev --output "$Lab\corpus"
& $Py -m experiments.b2c.validate --input "$Lab\corpus"
& $Py -m experiments.b2c.runner --input "$Lab\corpus" --output "$Lab\full" `
  --seed 113 --split dev --limit 20 --variant FULL
& $Py -m experiments.b2c.runner --input "$Lab\corpus" --output "$Lab\exact" `
  --seed 113 --split dev --limit 20 --variant EXACT_ONLY

# 完成后的恢复只读取既有结果，不重新建立账本或任务；摘要、轨迹及账本须匹配。
& $Py -m experiments.b2c.runner --input "$Lab\corpus" --output "$Lab\full" `
  --seed 113 --split dev --limit 20 --variant FULL --resume
```

生成器可通过 `--seed 113 --limit 10` 缩小输出；不指定 seed 时生成三个开发种子的完整 120 条链。case 顺序先种子、再 replicate、再家族轮转。C1 runner 强制拒绝 `--split holdout`，弱安全消融也会拒绝启动。不要删掉失败运行再复用其路径；中断恢复要求人工核对旧账本和接收记录，当前实现安全拒绝自动继续。新运行使用新目录，并保留旧记录。

```powershell
& $Py -m pytest -q -p no:cacheprovider tests/test_b2c_generator.py tests/test_b2c_oracle.py tests/test_b2c_runner.py
& $Py -m pytest -q -p no:cacheprovider
Push-Location 'D:\research software\python\MedShield-HCPG-Core'
& $Py -m pytest -q -p no:cacheprovider
Pop-Location
```

真实 HTTP 轨迹只公开请求结构、状态和工件摘要；患者 CSV、身份凭据、预签发证据、完整接收工件、披露账本和 Oracle 真值均留在 `$Lab`，不要上传或复制到普通 Agent 目录。目录结构并不提供 Windows ACL 隔离；同一账户仍可读取私有文件。bundle 恢复的是框架和脱敏记录，需要另行保留 HCPG 指定版本，并通过生成器复现合成资料。
