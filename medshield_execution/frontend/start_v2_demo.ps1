param(
 [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [Parameter(Mandatory=$true)][string]$Output,
 [switch]$Prepare
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
$env:PYTHONDONTWRITEBYTECODE='1';$env:PYTHONIOENCODING='utf-8'
Push-Location -LiteralPath $repo
try {
 if($Prepare){
  if(Test-Path -LiteralPath $Output){throw 'Output exists; preserve history. For restart omit -Prepare.'}
  & $Python -m demo.v2 prepare --output $Output
  if($LASTEXITCODE -ne 0){throw 'Trusted synthetic preparation failed.'}
 }
 & $Python -m demo.v2 run --output $Output
 if($LASTEXITCODE -ne 0){throw 'V2 stopped with an error. Preserve external launch-logs.'}
} finally {Pop-Location}
