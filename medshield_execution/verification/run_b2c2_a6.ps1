param(
    [string]$Python = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
    [string]$HcpgRoot = 'D:\research software\python\MedShield-HCPG-Core',
    [string]$OutputRoot = (Join-Path $env:TEMP ('MedShield-A6-' + [guid]::NewGuid().ToString('N')))
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (Test-Path -LiteralPath $OutputRoot) { throw 'OutputRoot must be a new directory; prior results are never overwritten.' }
New-Item -ItemType Directory -Path $OutputRoot | Out-Null
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
Push-Location -LiteralPath $repo
try {
    $tc = Join-Path $OutputRoot 'testclient'
    $env:MEDSHIELD_A6_RESULTS_DIR = $tc
    try {
        & $Python -m pytest tests/test_b2c_a6_executor.py -q -p no:cacheprovider 2>&1 | Tee-Object -FilePath (Join-Path $OutputRoot 'testclient.txt')
        if ($LASTEXITCODE -ne 0) { throw 'TestClient verification failed; preserve logs.' }
    } finally { Remove-Item Env:\MEDSHIELD_A6_RESULTS_DIR -ErrorAction SilentlyContinue }
    & $Python -c "import sys; from experiments.b2c.a6_executor import collect_existing; print(collect_existing(sys.argv[1])['counts'])" $tc
    if ($LASTEXITCODE -ne 0) { throw 'TestClient Oracle verification failed.' }
    # Uses only the preconfigured localhost port 8765. Refuses an occupied port.
    & $Python -m experiments.b2c.a6_executor --output (Join-Path $OutputRoot 'http') --hcpg-root $HcpgRoot --transport REAL_LOCAL_HTTP --split dev 2>&1 | Tee-Object -FilePath (Join-Path $OutputRoot 'http.txt')
    if ($LASTEXITCODE -ne 0) { throw 'HTTP execution or Oracle verification failed; preserve logs.' }
    # HTTP revoked_cache remains INTEGRATION_BLOCKED: no runtime revocation RPC.
    & $Python -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object -FilePath (Join-Path $OutputRoot 'agent-full.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Agent regression failed.' }
    Push-Location -LiteralPath $HcpgRoot
    try {
        & $Python -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object -FilePath (Join-Path $OutputRoot 'hcpg-full.txt')
        if ($LASTEXITCODE -ne 0) { throw 'HCPG regression failed.' }
    } finally { Pop-Location }
    Write-Output ('Private synthetic receipts and ledgers: ' + $OutputRoot)
} finally { Pop-Location }
