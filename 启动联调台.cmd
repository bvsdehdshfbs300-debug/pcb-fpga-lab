@echo off
"%SystemRoot%\System32\chcp.com" 65001 >nul
cd /d "%~dp0"
if not exist "runtime\python.exe" goto systempython
if "%~1"=="" goto embeddedopen
"%~dp0runtime\python.exe" -B -X utf8 "%~dp0lab.py" %*
goto done
:embeddedopen
"%~dp0runtime\python.exe" -B -X utf8 "%~dp0lab.py" --open --port 0
goto done
:systempython
where python >nul 2>nul
if errorlevel 1 goto usepy
if not "%~1"=="" goto pythonargs
python -X utf8 lab.py --open --port 0
goto done
:pythonargs
python -X utf8 lab.py %*
goto done
:usepy
if not "%~1"=="" goto pyargs
py -3 -X utf8 lab.py --open --port 0
goto done
:pyargs
py -3 -X utf8 lab.py %*
:done
if errorlevel 1 pause
