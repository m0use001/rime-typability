@echo off
rem Deploy A-fix rime.dll: neural candidates ranked AFTER native.
rem Run as Administrator (right-click -> Run as administrator).
net session >nul 2>&1
if errorlevel 1 (
  echo Please run as Administrator.
  echo Right-click this file and select "Run as administrator".
  pause
  exit /b 1
)
set SRC=%~dp0..\thirdparty\librime\dist\lib
set DEST=
for /d %%D in ("%ProgramFiles%\Rime\weasel-*") do (
  if exist "%%D\WeaselServer.exe" set DEST=%%D
)
if not defined DEST (
  echo Weasel not found in Program Files.
  pause
  exit /b 1
)
echo Found Weasel: %DEST%
taskkill /F /IM WeaselServer.exe >nul 2>&1
ping -n 2 127.0.0.1 >nul
copy /Y "%DEST%\rime.dll" "%DEST%\rime.dll.bak-before-a"
copy /Y "%SRC%\rime.dll" "%DEST%\rime.dll"
echo Replaced rime.dll (A: neural candidates after native)
start "" "%DEST%\WeaselServer.exe"
ping -n 3 127.0.0.1 >nul
"%DEST%\WeaselDeployer.exe" /deploy
echo Done. Test typing to verify native candidates come first.
pause
