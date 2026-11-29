@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop-eden.ps1" %*
set "EDEN_EXIT_CODE=%ERRORLEVEL%"
if not "%EDEN_EXIT_CODE%"=="0" (
  echo.
  echo Project Eden 未能完全停止，请查看上方提示。
  pause
)
exit /b %EDEN_EXIT_CODE%
