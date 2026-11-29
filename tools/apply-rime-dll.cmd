@echo off
rem One-shot admin fix: stop WeaselServer, replace rime.dll with the
rem newly built one (contains typability_translator), start it again.
rem Pure ASCII on purpose (cmd parses batch in system codepage).
setlocal
set INSTALL_DIR=C:\Program Files\Rime\weasel-0.17.4
set NEW_DLL=D:\Uniability\Typability\thirdparty\librime\dist\lib\rime.dll

taskkill /F /IM WeaselServer.exe >nul 2>&1
rem ping as a sleep: timeout.exe needs a real console and fails when stdin is redirected
ping -n 3 127.0.0.1 >nul
copy /Y "%NEW_DLL%" "%INSTALL_DIR%\rime.dll"
if errorlevel 1 (
  echo COPY_FAILED
  pause
  exit /b 1
)
echo COPY_OK
rem Start-Process detaches handles: a bare "start" lets WeaselServer inherit the
rem caller's stdout pipe and the invoking shell hangs waiting for EOF
powershell -NoProfile -Command "Start-Process -FilePath '%INSTALL_DIR%\WeaselServer.exe' -WindowStyle Hidden"
exit /b 0
