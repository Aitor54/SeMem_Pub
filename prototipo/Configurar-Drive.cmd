@echo off
setlocal
"%~dp0payload\runtime\python.exe" -X utf8 "%~dp0configurar_drive.py"
if errorlevel 1 pause
