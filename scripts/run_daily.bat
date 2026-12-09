@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONPATH=%cd%\src"
python -m majsoul_daily.cli --mode run %*
exit /b %ERRORLEVEL%
