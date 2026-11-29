@echo off
rem Engine watchdog: if the sidecar is not answering on 127.0.0.1:8137,
rem start it. Registered as a scheduled task (every 10 minutes).
rem Pure ASCII on purpose.
setlocal
set LOGDIR=%APPDATA%\Rime\typability
set WLOG=%LOGDIR%\engine_watchdog.log
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

rem health probe: a TCP connect to 8137 (fast, no python startup cost)
powershell -NoProfile -Command "try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',8137);$c.Close();exit 0}catch{exit 1}" >nul 2>&1
if errorlevel 1 (
  echo === watchdog: engine down, restarting %DATE% %TIME% === >> "%WLOG%"
  rem go through the Task Scheduler: the engine process must be owned by the
  rem OS service, otherwise it dies with the shell that launched it
  schtasks /Run /TN "TypabilityEngineRun" >> "%WLOG%" 2>&1
  rem wait ~8s for the engine to bind (ping as a sleep: timeout.exe dislikes redirection)
  ping -n 9 127.0.0.1 >nul
  echo === watchdog: restart requested %DATE% %TIME% === >> "%WLOG%"
) else (
  echo === watchdog: engine alive %DATE% %TIME% === >> "%WLOG%"
)
exit /b 0
