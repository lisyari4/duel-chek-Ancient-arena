@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Сначала запусти run_windows.bat и дождись установки программы.
  pause
  exit /b 1
)
echo Загружаю эталонные иконки способностей и предметов Dota 2...
".venv\Scripts\python.exe" tools\build_icon_library.py
if errorlevel 1 (
  echo Не удалось собрать библиотеку. Проверь подключение к интернету.
  pause
  exit /b 1
)
echo Готово. Перезапусти Ancient Arena AI.
pause
