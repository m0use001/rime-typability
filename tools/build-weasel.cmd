@echo off
rem ============================================================
rem Typability build driver: weasel frontend (x64) against our
rem own rime.dll built by build-librime.cmd.
rem
rem Rule: never modify anything inside reference/. The frontend
rem builds in thirdparty\weasel (a copy of reference\weasel with
rem librime/plum submodules excluded).
rem
rem NOTE: keep this file pure ASCII (cmd parses batch files in
rem the system codepage; UTF-8 Chinese comments break it).
rem
rem Usage (from repo root):
rem   tools\build-weasel.cmd all     stage rime artifacts + data, then msbuild x64
rem   tools\build-weasel.cmd stage   only stage rime artifacts + data
rem   tools\build-weasel.cmd build   only msbuild
rem ============================================================
setlocal enabledelayedexpansion

set REPO_ROOT=%~dp0..
set WEASEL_ROOT=%REPO_ROOT%\thirdparty\weasel
set RIME_DIST=%REPO_ROOT%\thirdparty\librime\dist
rem installed rime data (essay.txt / opencc / base schemas); plum download
rem is not usable on this network, so we reuse the installed copy
set INSTALLED_DATA=C:\Program Files\Rime\weasel-0.17.4\data
set MSBUILD=C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\MSBuild\Current\Bin\MSBuild.exe
set BOOST_ROOT=%REPO_ROOT%\thirdparty\deps\boost-1.84.0
set PLATFORM_TOOLSET=v142
set VERSION_MAJOR=0
set VERSION_MINOR=17
set VERSION_PATCH=4
set WEASEL_VERSION=0.17.4
set WEASEL_BUILD=0
set PRODUCT_VERSION=0.17.4.0
set FILE_VERSION=0.17.4.0

if "%1"=="stage" goto stage
if "%1"=="build" goto build
if "%1"=="all" goto all
echo Usage: tools\build-weasel.cmd [stage^|build^|all]
exit /b 2

:all
call :stage || exit /b 1
call :build || exit /b 1
goto :eof

:stage
echo === staging rime artifacts + data ===
if not exist "%RIME_DIST%\lib\rime.dll" (
  echo rime.dll not found; run tools\build-librime.cmd librime first
  exit /b 1
)
copy /Y "%RIME_DIST%\include\rime_*.h" "%WEASEL_ROOT%\include\" || exit /b 1
if not exist "%WEASEL_ROOT%\lib64" mkdir "%WEASEL_ROOT%\lib64"
copy /Y "%RIME_DIST%\lib\rime.lib" "%WEASEL_ROOT%\lib64\" || exit /b 1
if not exist "%WEASEL_ROOT%\output" mkdir "%WEASEL_ROOT%\output"
copy /Y "%RIME_DIST%\lib\rime.dll" "%WEASEL_ROOT%\output\" || exit /b 1
if not exist "%WEASEL_ROOT%\output\data" mkdir "%WEASEL_ROOT%\output\data"
copy /Y "%INSTALLED_DATA%\*" "%WEASEL_ROOT%\output\data\" >nul || exit /b 1
if exist "%INSTALLED_DATA%\opencc" (
  if not exist "%WEASEL_ROOT%\output\data\opencc" mkdir "%WEASEL_ROOT%\output\data\opencc"
  copy /Y "%INSTALLED_DATA%\opencc\*" "%WEASEL_ROOT%\output\data\opencc\" >nul || exit /b 1
)
echo staged.
exit /b 0

:build
echo === msbuild weasel.sln x64 ===
cd /d "%WEASEL_ROOT%"
cscript.exe //nologo render.js weasel.props BOOST_ROOT PLATFORM_TOOLSET VERSION_MAJOR VERSION_MINOR VERSION_PATCH PRODUCT_VERSION FILE_VERSION || exit /b 1
"%MSBUILD%" weasel.sln /t:Build /p:Configuration=Release /p:Platform="x64" /m
exit /b %errorlevel%
