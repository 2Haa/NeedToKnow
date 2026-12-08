@echo off
setlocal
chcp 65001 >nul
set "MSH_POWERSHELL=powershell.exe"
where pwsh.exe >nul 2>nul && set "MSH_POWERSHELL=pwsh.exe"
"%MSH_POWERSHELL%" -NoLogo -NoProfile -File "%~dp0scripts\dev.ps1" -Stop
set "MSH_RESULT=%ERRORLEVEL%"
if not "%MSH_RESULT%"=="0" pause
exit /b %MSH_RESULT%
