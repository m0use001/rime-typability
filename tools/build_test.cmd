@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
cl /nologo /utf-8 /EHsc /W3 /Fe:http_test.exe http_test.cpp
if errorlevel 1 exit /b 1
http_test.exe
