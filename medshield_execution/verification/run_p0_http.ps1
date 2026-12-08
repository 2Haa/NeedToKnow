param(
 [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [string]$Candidate='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research',
 [string]$Original='D:\research software\python\MedShield-HCPG-Core',
 [string]$Output=(Join-Path $env:TEMP ('MedShield-P0-HTTP-'+[guid]::NewGuid().ToString('N'))),
 [switch]$SkipRegression
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
if(Test-Path -LiteralPath $Output){throw 'Output exists; preserve prior run and choose a new path.'}
# Actual startup also reserves the loopback port and obtains the existing host
# singleton. This initial check does not terminate or inspect unknown processes.
$probe=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,8765)
try {$probe.ExclusiveAddressUse=$true;$probe.Start()} finally {$probe.Stop()}
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
$previousHcpgRoot=$env:HCPG_ROOT
$previousP0Output=$env:P0_HTTP_REGRESSION_OUTPUT_ROOT
New-Item -ItemType Directory -Path $Output | Out-Null
$env:P0_HTTP_REGRESSION_OUTPUT_ROOT=Join-Path $Output 'regression-private'
Push-Location -LiteralPath $repo
try {
 & $Python -m experiments.p0_http --core-root $Candidate --output (Join-Path $Output 'private-http') 2>&1 | Tee-Object -FilePath (Join-Path $Output 'http-acceptance.log')
 if($LASTEXITCODE -ne 0){throw 'HTTP acceptance failed; all diagnostics are retained.'}
 if(-not $SkipRegression) {
  foreach($coreRoot in @($Original,$Candidate)) {
   $env:HCPG_ROOT=$coreRoot
   $label=if($coreRoot -eq $Original){'original'}else{'candidate'}
   & $Python -m pytest -p no:cacheprovider -q 2>&1 | Tee-Object -FilePath (Join-Path $Output ('agent-'+$label+'.log'))
   if($LASTEXITCODE -ne 0){throw 'Agent regression failed.'}
   Push-Location -LiteralPath $coreRoot
   try {
    & $Python -m pytest -p no:cacheprovider -q 2>&1 | Tee-Object -FilePath (Join-Path $Output ('hcpg-'+$label+'.log'))
    if($LASTEXITCODE -ne 0){throw 'HCPG regression failed.'}
   } finally {Pop-Location}
  }
 }
 Write-Output ('REAL_LOCAL_HTTP private output: '+$Output)
} finally {
 if($null -eq $previousHcpgRoot){Remove-Item Env:\HCPG_ROOT -ErrorAction SilentlyContinue}else{$env:HCPG_ROOT=$previousHcpgRoot}
 if($null -eq $previousP0Output){Remove-Item Env:\P0_HTTP_REGRESSION_OUTPUT_ROOT -ErrorAction SilentlyContinue}else{$env:P0_HTTP_REGRESSION_OUTPUT_ROOT=$previousP0Output}
 Pop-Location
}
