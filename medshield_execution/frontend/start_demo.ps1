param(
 [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [Parameter(Mandatory=$true)][string]$Output,
 [switch]$Prepare
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
Push-Location -LiteralPath $repo
try {
 if($Prepare) {
  if(Test-Path -LiteralPath $Output){throw 'Output exists; preserve history. For restart omit -Prepare.'}
  & $Python -m demo.competition prepare --output $Output
  if($LASTEXITCODE -ne 0){throw 'Trusted synthetic preparation failed; preserve diagnostics.'}
 }
 & $Python -m demo.competition run --output $Output
 if($LASTEXITCODE -ne 0){throw 'Demo stopped with an error; check external launch-logs.'}
} finally {Pop-Location}
