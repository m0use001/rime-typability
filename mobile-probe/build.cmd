@echo off
rem Build TyProbe APK (pure ASCII on purpose).
setlocal
set JAVA_HOME=D:\code\ANDROID_STUDIO\jbr
cd /d %~dp0
if not exist gradle\wrapper\gradle-wrapper.jar (
  echo no gradle wrapper; generating...
  gradle wrapper --gradle-version 8.9 2>nul || echo need system gradle
)
call gradle.bat assembleDebug %*
exit /b %errorlevel%
