@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0Ver-asistente.ps1" %*
if errorlevel 1 (
    if "%~1"=="" pause
    exit /b 1
)
