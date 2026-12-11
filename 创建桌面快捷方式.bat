@echo off
setlocal
powershell -ExecutionPolicy Bypass -File "%~dp0scripts\create_shortcut.ps1"
pause
