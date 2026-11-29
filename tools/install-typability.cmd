@echo off
rem ============================================================
rem Typability controlled install: stop -> backup -> replace ->
rem deploy -> start.
rem
rem Risks (user already informed):
rem   - replaces rime.dll + weaselx64.dll, affects current typing
rem   - x64 only; 32-bit apps lose this IME
rem   - rollback: tools\restore-typability.cmd
rem
rem Run elevated (Program Files write needs admin).
rem Keep this file PURE ASCII: cmd parses batch in system codepage.
rem ============================================================
setlocal enabledelayedexpansion

set REPO_ROOT=%~dp0..
set INSTALL_DIR=C:\Program Files\Rime\weasel-0.17.4
set BUILD_DIR=%REPO_ROOT%\thirdparty\weasel\output
set BACKUP_DIR=%REPO_ROOT%\thirdparty\weasel\backup_0.17.4
set USER_RIME=%APPDATA%\Rime

echo [1/6] stop WeaselServer
taskkill /F /IM WeaselServer.exe 2>nul
taskkill /F /IM WeaselDeployer.exe 2>nul
timeout /t 1 /nobreak >nul

echo [2/6] backup original (first time only)
if not exist "%BACKUP_DIR%" (
  xcopy "%INSTALL_DIR%" "%BACKUP_DIR%" /E /I /Y /Q
)

echo [3/6] replace files
copy /Y "%BUILD_DIR%\rime.dll"        "%INSTALL_DIR%\"
copy /Y "%BUILD_DIR%\weaselx64.dll"   "%INSTALL_DIR%\"
copy /Y "%BUILD_DIR%\WeaselServer.exe" "%INSTALL_DIR%\"
copy /Y "%BUILD_DIR%\WeaselDeployer.exe" "%INSTALL_DIR%\"
copy /Y "%BUILD_DIR%\WinSparkle.dll"  "%INSTALL_DIR%\"

echo [4/6] schema patch
copy /Y "%REPO_ROOT%\engine\rime_ice.custom.yaml" "%USER_RIME%\"

echo [5/6] deploy
"%INSTALL_DIR%\WeaselDeployer.exe" /deploy

echo [6/6] start WeaselServer
start "" "%INSTALL_DIR%\WeaselServer.exe"

echo done. neural candidates show with [T] marker.
echo rollback: tools\restore-typability.cmd
