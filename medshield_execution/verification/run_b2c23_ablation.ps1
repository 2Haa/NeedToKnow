param(
    [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
    [string]$HcpgRoot='D:\research software\python\MedShield-HCPG-Core',
    [string]$OutputRoot=(Join-Path $env:TEMP ('MedShield-ablation-'+[guid]::NewGuid().ToString('N')))
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
if(Test-Path -LiteralPath $OutputRoot){throw 'OutputRoot exists; refusing to overwrite results.'}
New-Item -ItemType Directory -Path $OutputRoot | Out-Null
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
Push-Location -LiteralPath $repo
try {
    & $Python -m experiments.b2c.ablation.evaluator --output (Join-Path $OutputRoot 'seed113-20') --hcpg-root $HcpgRoot --seed 113 --limit 20 2>&1 | Tee-Object (Join-Path $OutputRoot 'seed113-20.txt')
    if($LASTEXITCODE -ne 0){throw 'Small paired experiment failed; preserve logs and stop.'}
    & $Python -m experiments.b2c.ablation.evaluator --output (Join-Path $OutputRoot 'dev120') --hcpg-root $HcpgRoot 2>&1 | Tee-Object (Join-Path $OutputRoot 'dev120.txt')
    if($LASTEXITCODE -ne 0){throw 'Development experiment failed; preserve logs and stop.'}
    & $Python -m experiments.b2c.ablation.evaluator --output (Join-Path $OutputRoot 'dev120') --resume
    if($LASTEXITCODE -ne 0){throw 'Read-only restoration failed.'}
    & $Python -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object (Join-Path $OutputRoot 'agent-full.txt')
    if($LASTEXITCODE -ne 0){throw 'Agent regression failed.'}
    Push-Location -LiteralPath $HcpgRoot
    try {
        & $Python -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object (Join-Path $OutputRoot 'hcpg-full.txt')
        if($LASTEXITCODE -ne 0){throw 'HCPG regression failed.'}
    } finally {Pop-Location}
    Write-Output ('Private synthetic results: '+$OutputRoot)
} finally {Pop-Location}
