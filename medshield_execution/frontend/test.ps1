param(
 [string]$BackendPython='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [switch]$RealHttp,
 [string]$Output=(Join-Path $env:TEMP ('MedShield-Frontend-Test-'+[guid]::NewGuid().ToString('N')))
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$env:PYTHONDONTWRITEBYTECODE='1';$env:PYTHONIOENCODING='utf-8'
Push-Location -LiteralPath $repo
try {
 & './frontend/.venv/Scripts/python.exe' -m pytest -p no:cacheprovider frontend/tests -q
 if($LASTEXITCODE -ne 0){throw 'Frontend tests failed.'}
 if($RealHttp) {
  & $BackendPython -m demo.smoke --output $Output
  if($LASTEXITCODE -ne 0){throw 'Real HTTP smoke failed. Preserve the external output and diagnostics.'}
 }
} finally {Pop-Location}
