@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto usepy
python -X utf8 lab.py --open
goto done
:usepy
py -3 -X utf8 lab.py --open
:done
if errorlevel 1 pause
