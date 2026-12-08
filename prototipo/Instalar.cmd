@echo off
setlocal
chcp 65001 >nul
if "%~1"=="" (
    "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0Ver-asistente.ps1" -Install
    if errorlevel 1 (
        pause
        exit /b 1
    )
    exit /b 0
)
"%~dp0payload\runtime\python.exe" "%~dp0instalar.py" %*
if errorlevel 1 (
    echo.
    echo No se pudo completar la instalacion.
    if "%~1"=="" pause
    exit /b 1
)
