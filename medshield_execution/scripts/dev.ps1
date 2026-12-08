param(
    [string]$Deployment = $env:MEDSHIELD_DEPLOYMENT,
    [string]$ControlRoot = $env:MEDSHIELD_CONTROL_DIR,
    [string]$Python = $env:MEDSHIELD_PYTHON,
    [string]$WebPython = $env:MEDSHIELD_WEB_PYTHON,
    [string]$CoreRoot = $env:MEDSHIELD_P0_CORE,
    [switch]$Initialize,
    [switch]$Build,
    [switch]$NoBrowser,
    [switch]$Stop
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $PSScriptRoot

function Select-Python([string]$Requested, [string[]]$Candidates) {
    if ($Requested) {
        $Resolved = Get-Command $Requested -ErrorAction SilentlyContinue
        if ($Resolved -and $Resolved.CommandType -eq 'Application') { return $Resolved.Source }
        if (Test-Path -LiteralPath $Requested -PathType Leaf) { return (Resolve-Path -LiteralPath $Requested).Path }
        throw '找不到指定的 Python 环境。'
    }
    foreach ($Candidate in $Candidates) {
        if (Test-Path -LiteralPath $Candidate -PathType Leaf) { return $Candidate }
    }
    throw '找不到 Python 3.12 虚拟环境。请查看 docs/RUN_zh.md。'
}

Push-Location -LiteralPath $Repo
try {
    $env:PYTHONIOENCODING = 'utf-8'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    if (-not $ControlRoot) { $ControlRoot = Join-Path $env:LOCALAPPDATA 'MedShield-Agent-3.0' }
    $Python = Select-Python $Python @(
        (Join-Path $Repo '.venv/Scripts/python.exe'),
        (Join-Path (Split-Path -Parent $Repo) 'MedShield-Agent-2.0/.venv/Scripts/python.exe'),
        (Join-Path $Repo 'frontend/.venv/Scripts/python.exe')
    )
    if ($Stop) {
        & $Python -m web.launcher stop --control $ControlRoot
        exit $LASTEXITCODE
    }
    $WebPython = Select-Python $WebPython @($Python)
    & $Python -c "import sys,fastapi,uvicorn,httpx; sys.exit(sys.version_info[:2] != (3,12))"
    if ($LASTEXITCODE -ne 0) { throw '可信服务需要已有的 Python 3.12 与锁定依赖。' }
    & $WebPython -c "import sys,fastapi,uvicorn,langgraph,langchain_ollama; sys.exit(sys.version_info[:2] != (3,12))"
    if ($LASTEXITCODE -ne 0) { throw 'Agent 网页环境缺少 Python 3.12 或 LangGraph 依赖。' }

    if (-not $Deployment) { $Deployment = Join-Path ([IO.Path]::GetPathRoot($Repo)) 'MedShield-Demo/v3-stage' }
    if (Test-Path -LiteralPath $Deployment) {
        if ($Initialize) { throw '部署目录已存在。请去掉 -Initialize 以保留历史并重新启动。' }
    } elseif (-not $Initialize) {
        Write-Host '将创建新的合成 P0 部署，后续启动会使用同一目录。'
        Write-Host $Deployment
        if ((Read-Host '输入 YES 明确确认初始化') -cne 'YES') { exit 1 }
        $Initialize = $true
    }

    if ($Build -or -not (Test-Path -LiteralPath 'web/dist/index.html' -PathType Leaf)) {
        $Pnpm = Get-Command pnpm.cmd -ErrorAction SilentlyContinue
        if (-not $Pnpm) { throw '首次构建需要 Node.js 和 pnpm。请查看 docs/RUN_zh.md。' }
        if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) { throw '缺少 Node.js。' }
        Push-Location web
        try {
            & $Pnpm.Source install --frozen-lockfile
            if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败。' }
            & $Pnpm.Source run build
            if ($LASTEXITCODE -ne 0) { throw '前端构建失败。' }
        } finally { Pop-Location }
    }
    $LaunchArgs = @('-m', 'web.launcher', 'run', '--control', $ControlRoot,
                    '--deployment', $Deployment, '--web-python', $WebPython)
    if ($Initialize) { $LaunchArgs += '--prepare' }
    if ($CoreRoot) { $LaunchArgs += @('--core', $CoreRoot) }
    if ($NoBrowser -or $env:MEDSHIELD_NO_BROWSER -eq '1') { $LaunchArgs += '--no-browser' }
    & $Python @LaunchArgs
    exit $LASTEXITCODE
} catch {
    Write-Host $_.Exception.Message -ForegroundColor DarkRed
    exit 1
} finally { Pop-Location }
