param(
 [string]$Python='D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe',
 [string]$Candidate='D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research',
 [string]$Original='D:\research software\python\MedShield-HCPG-Core',
 [string]$Output=(Join-Path $env:TEMP ('PublicCount-'+[guid]::NewGuid().ToString('N')))
)
$ErrorActionPreference='Stop'
$repo=Split-Path -Parent $PSScriptRoot
if(Test-Path -LiteralPath $Output){throw 'Output exists; refusing overwrite.'}
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
# Private regression fixtures are ignored by Git. Never overwrite a unique copy.
foreach($part in @('trusted','oracle','legacy')) {
 $src=Join-Path (Join-Path $Original 'fixtures') $part
 $dst=Join-Path (Join-Path $Candidate 'fixtures') $part
 if((Test-Path -LiteralPath $src) -and -not(Test-Path -LiteralPath $dst)) {
  Copy-Item -LiteralPath $src -Destination $dst -Recurse
  foreach($f in (Get-ChildItem -LiteralPath $src -Recurse -File)) {
   $relative=$f.FullName.Substring($src.Length+1)
   if((Get-FileHash -LiteralPath $f.FullName).Hash -ne (Get-FileHash -LiteralPath (Join-Path $dst $relative)).Hash){throw 'Fixture hash mismatch.'}
  }
 }
}
$previousHcpgRoot=$env:HCPG_ROOT
Push-Location -LiteralPath $repo
try {
 & $Python -m experiments.b2c.public_count.run --candidate $Candidate --original $Original --output $Output
 if($LASTEXITCODE -ne 0){throw 'Paired experiment failed; preserve output.'}
 & $Python verification/verify_b2c24.py --input $Output --candidate $Candidate --original $Original --output ($Output+'-verified.json')
 if($LASTEXITCODE -ne 0){throw 'Independent verification failed.'}
 $env:HCPG_ROOT=$Original
 & $Python -m pytest -q -p no:cacheprovider
 if($LASTEXITCODE -ne 0){throw 'Agent original-core regression failed.'}
 $env:HCPG_ROOT=$Candidate
 & $Python -m pytest -q -p no:cacheprovider
 if($LASTEXITCODE -ne 0){throw 'Agent candidate-core compatibility failed.'}
 Push-Location -LiteralPath $Candidate
 try { & $Python -m pytest -q -p no:cacheprovider; if($LASTEXITCODE -ne 0){throw 'Candidate regression failed.'} } finally {Pop-Location}
 Push-Location -LiteralPath $Original
 try { & $Python -m pytest -q -p no:cacheprovider; if($LASTEXITCODE -ne 0){throw 'Original regression failed.'} } finally {Pop-Location}
 Write-Output ('Private local research output: '+$Output)
} finally {
 if($null -eq $previousHcpgRoot){Remove-Item Env:\HCPG_ROOT -ErrorAction SilentlyContinue}else{$env:HCPG_ROOT=$previousHcpgRoot}
 Pop-Location
}
