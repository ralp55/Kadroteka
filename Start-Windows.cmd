@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
".\runtime\win64\python.exe" -I -B -S -X utf8 ".\app\main.py" %*
set "app_result=%errorlevel%"
popd
if not "%app_result%"=="0" pause
exit /b %app_result%
