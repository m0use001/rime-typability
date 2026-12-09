@echo off
rem Restart ghproxy (admin needed to kill the elevated python) -- pure ASCII.
setlocal
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8899" ^| findstr LISTENING') do taskkill /F /PID %%p >nul 2>&1
ping -n 2 127.0.0.1 >nul
start "" /b "D:\Uniability\Typability\.venv\Scripts\python.exe" "D:\Uniability\pa-osprep\ghproxy.py" 8899
