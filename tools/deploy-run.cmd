@echo off
rem A-fix deploy (no pause, writes result to temp file for automation).
net session >nul 2>&1
if errorlevel 1 (
  echo NOT_ADMIN > "%TEMP%\typability_deploy.txt"
  exit /b 1
)
set DEST=
for /d %%D in ("%ProgramFiles%\Rime\weasel-*") do (
  if exist "%%D\WeaselServer.exe" set DEST=%%D
)
if not defined DEST (
  echo NO_WEASEL > "%TEMP%\typability_deploy.txt"
  exit /b 1
)
taskkill /F /IM WeaselServer.exe >nul 2>&1
ping -n 2 127.0.0.1 >nul
copy /Y "%DEST%\rime.dll" "%DEST%\rime.dll.bak-before-a" >nul
copy /Y "D:\Uniability\Typability\thirdparty\librime\dist\lib\rime.dll" "%DEST%\rime.dll" >nul
start "" "%DEST%\WeaselServer.exe"
ping -n 3 127.0.0.1 >nul
"%DEST%\WeaselDeployer.exe" /deploy
echo DONE > "%TEMP%\typability_deploy.txt"
