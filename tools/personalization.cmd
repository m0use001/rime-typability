@echo off
rem One-click control for the Typability personalization plug.
rem
rem   personalization.cmd on      plug the personal model back in
rem   personalization.cmd off     unplug it, back to the frozen base model
rem   personalization.cmd status  show what is mounted
rem   personalization.cmd share   export the personal bundle for sharing
rem
rem Double-click this file with no arguments = "status".
rem Pure ASCII on purpose (cmd parses batch in the system codepage).
setlocal
set REPO=D:\Uniability\Typability
set PY=%REPO%\.venv\Scripts\python.exe
set B=%REPO%\tools\bundle.py

if "%1"=="" goto status
if /i "%1"=="on" goto on
if /i "%1"=="off" goto off
if /i "%1"=="status" goto status
if /i "%1"=="share" goto share
echo Usage: personalization.cmd [on^|off^|status^|share]
exit /b 2

:on
%PY% %B% mount personal
%PY% %B% restart
%PY% %B% status
exit /b 0

:off
%PY% %B% unmount
%PY% %B% restart
%PY% %B% status
exit /b 0

:status
%PY% %B% status
%PY% %B% list
exit /b 0

:share
%PY% %B% export personal
echo.
echo The zip next to this script can be shared. The other person runs:
echo   python tools\bundle.py import bundle_personal.zip --name their-name
exit /b 0
