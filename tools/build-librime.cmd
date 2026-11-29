@echo off
rem ============================================================
rem Typability build driver: build librime to produce rime.dll
rem
rem Rule: never modify anything inside reference/.
rem All env vars and extra CMake switches live here.
rem
rem NOTE: keep this file pure ASCII. cmd parses batch files in
rem the system codepage (GBK); UTF-8 Chinese comments break it.
rem
rem Usage (from repo root):
rem   tools\build-librime.cmd deps      build glog/leveldb/yaml-cpp/gtest/marisa/opencc
rem   tools\build-librime.cmd librime   build rime.dll (skip lm_ranker plugin)
rem   tools\build-librime.cmd all       both of the above
rem
rem Key decisions:
rem   - RIME_PLUGINS=@   plugins/CMakeLists parses this into an
rem     empty plugin list, so lm_ranker is skipped entirely
rem     (it needs ONNX Runtime; our model runs in a separate
rem     process, the plugin does not need ORT).
rem   - ENABLE_EXTERNAL_PLUGINS=ON  allows loading our adapter
rem     DLL at runtime from a plugin directory, so we do not
rem     have to rebuild rime.dll for every adapter iteration.
rem ============================================================
setlocal enabledelayedexpansion

set REPO_ROOT=%~dp0..
rem our own fork of librime: reference/ stays pristine (see AGENTS.md)
set RIME_ROOT=%REPO_ROOT%\thirdparty\librime
set BOOST_ROOT=%REPO_ROOT%\thirdparty\deps\boost-1.84.0
rem CMake 4 removed compatibility with cmake_minimum_required < 3.5;
rem several bundled deps (yaml-cpp, ...) still declare old minimums
set CMAKE_POLICY_VERSION_MINIMUM=3.5
set ARCH=x64
set PLATFORM_TOOLSET=v142
rem value must carry its own quotes: librime build.bat pastes it
rem behind -G without adding quotes itself
set CMAKE_GENERATOR="Visual Studio 16 2019"

if "%1"=="deps" goto deps
if "%1"=="librime" goto librime
if "%1"=="all" goto all
echo Usage: tools\build-librime.cmd [deps^|librime^|all]
exit /b 2

:all
call :deps || exit /b 1
call :librime || exit /b 1
goto :eof

:deps
echo === [1/2] building librime deps ===
powershell -NoProfile -ExecutionPolicy Bypass -File "%REPO_ROOT%\tools\patch-opencc-marisa.ps1" || exit /b 1
cd /d "%RIME_ROOT%"
call build.bat deps
exit /b %errorlevel%

:librime
echo === [2/2] building rime.dll ===
cd /d "%RIME_ROOT%"
rem plugins/ in our thirdparty copy has lm_ranker removed, so the GLOB
rem in plugins/CMakeLists.txt finds only plugins\typability -- a junction
rem to our git-tracked engine\typability adapter (merged into rime.dll,
rem same path RubikZero uses; ENABLE_EXTERNAL_PLUGINS is Linux-only: it
rem links dlfcn, so it stays OFF on Windows).
cmake . -Bbuild -G%CMAKE_GENERATOR% -A%ARCH% -T%PLATFORM_TOOLSET% ^
  -DCMAKE_CONFIGURATION_TYPES:STRING="Release" ^
  -DCMAKE_BUILD_TYPE:STRING="Release" ^
  -DCMAKE_USER_MAKE_RULES_OVERRIDE:PATH="%RIME_ROOT%\cmake\c_flag_overrides.cmake" ^
  -DCMAKE_USER_MAKE_RULES_OVERRIDE_CXX:PATH="%RIME_ROOT%\cmake\cxx_flag_overrides.cmake" ^
  -DCMAKE_EXE_LINKER_FLAGS_INIT:STRING="-llibcmt" ^
  -DCMAKE_MSVC_RUNTIME_LIBRARY="MultiThreaded$<$<CONFIG:Debug>:Debug>" ^
  -DBUILD_STATIC=ON ^
  -DBUILD_SHARED_LIBS=ON ^
  -DBUILD_TEST=OFF ^
  -DENABLE_LOGGING=ON ^
  -DCMAKE_PREFIX_PATH:PATH="%RIME_ROOT%" ^
  -DCMAKE_INSTALL_PREFIX:PATH="%RIME_ROOT%\dist"
if errorlevel 1 exit /b 1
cmake --build build --config Release --target install
exit /b %errorlevel%
