@echo off
rem Rollback to original Weasel 0.17.4. Run elevated.
setlocal
set REPO_ROOT=%~dp0..
set INSTALL_DIR=C:\Program Files\Rime\weasel-0.17.4
set BACKUP_DIR=%REPO_ROOT%\thirdparty\weasel\backup_0.17.4
set USER_RIME=%APPDATA%\Rime

taskkill /F /IM WeaselServer.exe 2>nul
taskkill /F /IM WeaselDeployer.exe 2>nul
timeout /t 1 /nobreak >nul

if not exist "%BACKUP_DIR%" (
  echo no backup at %BACKUP_DIR%, cannot rollback
  exit /b 1
)

xcopy "%BACKUP_DIR%" "%INSTALL_DIR%" /E /Y /Q
del /Q "%USER_RIME%\rime_ice.custom.yaml" 2>nul
"%INSTALL_DIR%\WeaselDeployer.exe" /deploy
start "" "%INSTALL_DIR%\WeaselServer.exe"
echo rolled back to original.
