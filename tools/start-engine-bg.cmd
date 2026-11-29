@echo off
rem Start the Typability engine sidecar headlessly (no console window).
rem
rem Uses PowerShell Start-Process -WindowStyle Hidden so the child has no
rem console at all: a console-attached process gets reaped when its parent
rem shell/job ends. (Engine kept dying that way when launched via "start /b".)
rem Pure ASCII on purpose.
setlocal
set REPO=D:\Uniability\Typability
set LOGDIR=%APPDATA%\Rime\typability
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

rem guard: do not start a second instance if the port is already serving
powershell -NoProfile -Command "try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',8137);$c.Close();exit 0}catch{exit 1}" >nul 2>&1
if not errorlevel 1 exit /b 0

powershell -NoProfile -Command "Start-Process -FilePath '%REPO%\.venv\Scripts\pythonw.exe' -ArgumentList '%REPO%\engine\server.py --port 8137 --v2 --prefix auto --ctx-len 64' -WorkingDirectory '%REPO%\training' -WindowStyle Hidden -RedirectStandardOutput '%LOGDIR%\engine.log' -RedirectStandardError '%LOGDIR%\engine.err.log'"
exit /b 0
