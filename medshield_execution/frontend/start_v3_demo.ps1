param(
 [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [string]$FrontendPython=(Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
 [Parameter(Mandatory=$true)][string]$Output,
 [switch]$Prepare
)
$ErrorActionPreference='Stop'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
 if($Prepare){
  if(Test-Path -LiteralPath $Output){throw 'Output exists; omit -Prepare to preserve history.'}
  & $Python -m demo.v2 prepare --output $Output
  if($LASTEXITCODE -ne 0){throw 'Synthetic preparation failed. Preserve diagnostics.'}
 }
 & $Python -m demo.v2 run --ui v3 --frontend-python $FrontendPython --output $Output
 if($LASTEXITCODE -ne 0){throw 'V3 stopped with an error. Check external launch-logs.'}
} finally {Pop-Location}
