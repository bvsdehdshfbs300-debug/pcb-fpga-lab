@echo off
"%SystemRoot%\System32\chcp.com" 65001 >nul
call "%~dp0启动联调台.cmd" %*
exit /b %errorlevel%
