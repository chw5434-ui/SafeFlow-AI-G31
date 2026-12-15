@echo off
cd /d "%~dp0"
set "PY=python"
where py >nul 2>&1
if %errorlevel%==0 (
  set "PY=py -3"
  py -3.13 -c "1" >nul 2>&1 && set "PY=py -3.13"
  py -3.11 -c "1" >nul 2>&1 && set "PY=py -3.11"
  py -3.12 -c "1" >nul 2>&1 && set "PY=py -3.12"
)
rem pinned pandas / scikit-learn have wheels for Python 3.11-3.13 only (failure log F15)
%PY% -c "import sys; assert (3,11) <= sys.version_info[:2] <= (3,13), 'Python 3.11-3.13 required'"
if errorlevel 1 goto fail
%PY% -m venv .venv
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" run.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or startup failed. Check Python 3.11+ and the error above.
pause
