@echo off
setlocal
cd /d "%~dp0"
set "PY=%~1"
if not defined PY set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Pass the full path to an existing Qwen ASR Python executable.
  exit /b 1
)
"%PY%" -u server.py
