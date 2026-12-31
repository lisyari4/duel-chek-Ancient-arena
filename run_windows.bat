@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Ancient Arena AI

if exist ".venv\Scripts\python.exe" goto venv_ready
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 -m venv .venv
if errorlevel 1 goto venv_error
goto venv_ready

:use_python
where python >nul 2>nul
if errorlevel 1 goto python_missing
python -m venv .venv
if errorlevel 1 goto venv_error

:venv_ready
if not exist ".venv\Scripts\python.exe" goto venv_error
call ".venv\Scripts\activate.bat"
".venv\Scripts\python.exe" -c "import hashlib;print(hashlib.sha256(open('requirements.txt','rb').read()).hexdigest())" > ".venv\requirements_hash.tmp"
set NEED_INSTALL=1
if exist ".venv\requirements_hash.txt" (
  fc /b ".venv\requirements_hash.tmp" ".venv\requirements_hash.txt" >nul
  if not errorlevel 1 set NEED_INSTALL=0
)
if "%NEED_INSTALL%"=="1" goto install_requirements
goto update_base_data

:install_requirements
echo Installing required Python packages. This may take a few minutes.
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto install_error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto install_error
copy /y ".venv\requirements_hash.tmp" ".venv\requirements_hash.txt" >nul

:update_base_data
if not exist "data\dota2_base\manifest.json" (
  echo Downloading Dota 2 base data for ability and item analysis...
  ".venv\Scripts\python.exe" tools\update_dota_data.py
  if errorlevel 1 echo Base data download failed. The app will continue with the bundled Ancient Arena data.
)
if not exist "data\wiki_catalog\manifest.json" (
  echo Downloading the official Ancient Arena Wiki icon catalog. This first-run step may take a few minutes...
  ".venv\Scripts\python.exe" tools\update_ancientarena_wiki.py --details
  if errorlevel 1 echo Wiki icon download failed. The app will continue with the bundled reference images.
)

echo Starting Ancient Arena AI...
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto app_error
goto finished

:python_missing
echo Python was not found. Install Python 3.11 or newer and enable Add Python to PATH.
echo Download: https://www.python.org/downloads/windows/
pause
exit /b 1

:venv_error
echo Could not create the Python virtual environment.
echo Check that Python 3.11 or newer is installed correctly.
pause
exit /b 1

:install_error
echo Could not install required packages. Check your internet connection and try again.
pause
exit /b 1

:app_error
echo The application stopped with an error. See the message above.
pause

:finished
endlocal
