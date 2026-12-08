param(
    [ValidateSet('Demo','Test','Experiment','Validate')][string]$Action='Demo',
    [string]$PythonPath=''
)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
if (-not $PythonPath) {
    $localPython=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $localPython) { $PythonPath=$localPython }
    else { $PythonPath='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe' }
}
switch ($Action) {
    'Demo' { & $PythonPath -m hcpg.cli demo }
    'Test' { & $PythonPath -m pytest -q }
    'Experiment' { & $PythonPath -m experiments.run --output artifacts/reproduction }
    'Validate' { & $PythonPath fixtures/validate_fixtures.py }
}
exit $LASTEXITCODE
