@echo off
"%SystemRoot%\System32\chcp.com" 65001 >nul
cd /d "%~dp0"
if not exist "runtime\python.exe" goto systempython
if "%~1"=="" goto embeddedopen
"%~dp0runtime\python.exe" -B -X utf8 "%~dp0lab.py" %*
goto done
:embeddedopen
"%~dp0runtime\python.exe" -B -X utf8 "%~dp0lab.py" --open
goto done
:systempython
where python >nul 2>nul
if errorlevel 1 goto usepy
python -X utf8 lab.py --open
goto done
:usepy
py -3 -X utf8 lab.py --open
:done
if errorlevel 1 pause
