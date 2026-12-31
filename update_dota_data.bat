@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Python virtual environment not found. Run run_windows.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe tools\update_dota_data.py
if errorlevel 1 (
  echo Failed to refresh Dota 2 base data. The bundled Ancient Arena database remains usable.
) else (
  echo Dota 2 base data refreshed successfully.
)
pause
