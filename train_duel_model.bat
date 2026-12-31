@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Run run_windows.bat first and wait for setup to finish.
  pause
  exit /b 1
)

echo ============================================================
echo Ancient Arena AI - collect match history and train duel model
echo ============================================================
echo Downloading public Season 4 match history.
echo The app will not place bets or control the game.
echo.

".venv\Scripts\python.exe" -u tools\collect_duel_history.py --pages 200 --matches 500 --workers 4
if errorlevel 1 (
  echo ERROR: History collection failed. Check your internet connection and collector_report.json.
  pause
  exit /b 1
)

echo.
echo Checking and training the duel model...
".venv\Scripts\python.exe" -u tools\train_duel_model.py
if errorlevel 1 (
  echo Model training did not pass validation. No win percentages will be displayed.
  pause
  exit /b 2
)

echo.
echo Model training completed and the model was saved.
pause
endlocal
