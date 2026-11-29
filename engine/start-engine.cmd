@echo off
rem Start the Typability neural engine sidecar (HTTP on 127.0.0.1:8137).
rem Keep this window open while you want [T] candidates; closing it falls
REM back to native Rime candidates (typing still works).
rem Pure ASCII on purpose.
rem --prefix auto  = read engine\model_active.txt (nightly may publish a new model)
setlocal
set REPO_ROOT=%~dp0..
cd /d "%REPO_ROOT%\training"
"%REPO_ROOT%\.venv\Scripts\python.exe" "%REPO_ROOT%\engine\server.py" --port 8137 --v2 --prefix auto --ctx-len 64
