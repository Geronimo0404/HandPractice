@echo off
cd /d "%~dp0"
if exist runtime\python.exe (
  runtime\python.exe -B -X utf8 server.py
) else (
  python -B -X utf8 server.py
)
if errorlevel 1 pause
