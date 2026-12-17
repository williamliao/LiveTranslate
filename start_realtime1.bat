@echo off
setlocal
cd /d "%~dp0"
set "LT_REALTIME1=1"
rem V1.8.1 bilingual
set "LT_REALTIME1_BILINGUAL=1"
if /i "%~1"=="direct" set "LT_REALTIME1_BILINGUAL=0"
echo Realtime1 mode: bilingual by default, use direct argument for Chinese only
echo Requires your existing local llama-server at 127.0.0.1:18010.
echo No model will be started automatically. GPU protection must be handled by your server setup.
call "%~dp0start.bat"
endlocal
