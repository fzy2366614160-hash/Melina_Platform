@echo off
cd /d "%~dp0"
echo 正在启动 Melina，请看下面的文字。出错时这个窗口会停住。
py -3 run.py
echo.
echo 程序已退出。上面如果有报错，看完再关窗口。
pause
