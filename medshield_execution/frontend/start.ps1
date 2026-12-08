param(
 [Parameter(Mandatory=$true)][string]$Config,
 [int]$Port=8501
)
$ErrorActionPreference='Stop'
if($Port -notin @(8501,8502,8503)){throw 'Use an explicit local presentation port: 8501/8502/8503.'}
if(-not(Test-Path -LiteralPath $Config -PathType Leaf)){throw 'External client configuration not found.'}
$probe=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,$Port)
try {$probe.ExclusiveAddressUse=$true;$probe.Start()} finally {$probe.Stop()}
$previous=$env:MEDSHIELD_FRONTEND_CONFIG
$env:MEDSHIELD_FRONTEND_CONFIG=(Resolve-Path -LiteralPath $Config).Path
$env:PYTHONDONTWRITEBYTECODE='1'
$previousPythonPath=$env:PYTHONPATH
$env:PYTHONPATH=Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $PSScriptRoot
try { & '.\.venv\Scripts\python.exe' -m demo.ui_process --port $Port --supervise }
finally {
 if($null -eq $previous){Remove-Item Env:\MEDSHIELD_FRONTEND_CONFIG -ErrorAction SilentlyContinue}else{$env:MEDSHIELD_FRONTEND_CONFIG=$previous}
 if($null -eq $previousPythonPath){Remove-Item Env:\PYTHONPATH -ErrorAction SilentlyContinue}else{$env:PYTHONPATH=$previousPythonPath}
 Pop-Location
}
