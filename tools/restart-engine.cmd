@echo off
rem Restart the Typability sidecar so it picks up a newly published model.
rem Called by nightly-finetune.cmd after a successful publish, and usable by
rem hand. Pure ASCII on purpose.
rem
rem Only kills pythonw processes whose command line runs Typability's
rem engine\server.py -- never touches other pythonw instances on this
rem machine (e.g. Routability's route.py / watchdog.py / GUI).
setlocal
set REPO=D:\Uniability\Typability
set LOGDIR=%APPDATA%\Rime\typability
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

rem 1) stop the live listener (by command-line match, not by port, so we
rem    never match an unrelated process that happens to bind 8137)
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*Typability*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >> "%LOGDIR%\engine_restart.log" 2>&1

rem 2) wait until 8137 is no longer connectable (old process fully gone)
for /l %%i in (1,1,20) do (
  powershell -NoProfile -Command "try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',8137);$c.Close();exit 0}catch{exit 1}" >nul 2>&1
  if errorlevel 1 goto portfree
  ping -n 2 127.0.0.1 >nul
)
:portfree

rem 3) start fresh (goes through Task Scheduler so the OS owns the process;
rem    start-engine-bg.cmd has its own "already up?" guard)
powershell -NoProfile -Command "Start-ScheduledTask -TaskName 'TypabilityEngineRun'"
echo === engine restart requested %DATE% %TIME% === >> "%LOGDIR%\engine_restart.log"
exit /b 0
