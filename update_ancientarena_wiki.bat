@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Сначала запусти run_windows.bat.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" tools\update_ancientarena_wiki.py --details
if errorlevel 1 (
  echo Не удалось полностью обновить Wiki. Уже скачанные иконки сохранены.
) else (
  echo Каталог Ancient Arena Wiki обновлён.
)
pause
endlocal
