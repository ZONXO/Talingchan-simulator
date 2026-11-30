@echo off
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" "%~dp0app\launcher.py"
if errorlevel 1 pause
