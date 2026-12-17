@echo off
setlocal
cd /d "%~dp0"
set "LT_REALTIME1=1"
echo Realtime1 direct Japanese audio to Traditional Chinese mode
echo Requires your existing local llama-server at 127.0.0.1:18010.
echo No model will be started automatically. GPU protection must be handled by your server setup.
call "%~dp0start.bat"
endlocal
