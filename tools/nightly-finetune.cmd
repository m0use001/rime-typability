@echo off
rem Nightly personalization: aggregate logger feedback -> finetune2 with gate.
rem PURE ASCII on purpose (cmd parses batch files in the system codepage; UTF-8
rem Chinese comments break the parser). Same rule as the other .cmd files.
rem Registered: schtasks /Create /TN TypabilityNightly /SC DAILY /ST 03:30 /TR ...
rem
rem Safety rules:
rem  - publishes to a SEPARATE tag (_max320_nightly): never overwrites the ONNX
rem    files a live sidecar has mapped;
rem  - gate compares against the LIVE model prefix (_max320_int8);
rem  - only when finetune2 exits 0 (actually published) do we quantize and move
rem    the pointer file; the new model takes effect on the next engine restart;
rem  - labels come from what the user KEPT (committed), not from tentative tries.
setlocal
set REPO=D:\Uniability\Typability
set PY=%REPO%\.venv\Scripts\python.exe
set LOGDIR=%APPDATA%\Rime\typability
set PYTHONIOENCODING=utf-8
cd /d %REPO%\training

echo === nightly %DATE% %TIME% === >> "%LOGDIR%\nightly.log"
if not exist "%LOGDIR%\feedback.jsonl" goto nofeedback

rem the user may have unmounted the personalization plug (one-click off);
rem respect that -- do not retrain, do not re-mount anything.
if exist "%REPO%\engine\personalization_paused" goto paused
rem snapshot the log (logger keeps appending; aggregate a stable copy)
copy /y "%LOGDIR%\feedback.jsonl" "data\feedback_raw_snapshot.jsonl" >nul
rem stdout pipeline: train split and personal holdout split (deterministic by hash)
%PY% aggregate_real.py "data\feedback_raw_snapshot.jsonl" > data\feedback_user_v2.jsonl 2>> "%LOGDIR%\nightly.log"
%PY% aggregate_real.py "data\feedback_raw_snapshot.jsonl" --split holdout > data\feedback_user_holdout.jsonl 2>> "%LOGDIR%\nightly.log"
rem first run: seed the nightly model from the live master (fp32)
if not exist model_max320_nightly.pt copy /y model_max320.pt model_max320_nightly.pt >> "%LOGDIR%\nightly.log" 2>&1

rem finetune2 exits 0 only when it actually published (both gate axes passed)
%PY% finetune2.py --tag max320_nightly --gate-prefix _max320_int8 --feedback data\feedback_user_v2.jsonl --holdout data\feedback_user_holdout.jsonl --distill data\replay_heavy.jsonl >> "%LOGDIR%\nightly.log" 2>&1
if errorlevel 3 goto nopublish
if errorlevel 1 goto failed

%PY% quantize_onnx.py --prefix _max320_nightly >> "%LOGDIR%\nightly.log" 2>&1
echo _max320_nightly_int8> %REPO%\engine\model_active.txt
echo published new model; restarting engine to apply >> "%LOGDIR%\nightly.log"
rem MUST restart here: the live sidecar still holds the OLD onnx mapped in
rem memory -- moving the pointer file alone does nothing until the process
rem restarts and re-reads model_active.txt. Leaving it to the watchdog is not
rem enough (watchdog only acts when the port is down, not when the model is
rem stale). See memory rime-partial-selection-context / nightly design.
call %REPO%\tools\restart-engine.cmd >> "%LOGDIR%\nightly.log" 2>&1
rem materialize the new personalized model as a mountable bundle ("plug"):
rem the user can unmount it any time and still keep/share the artifact.
%REPO%\.venv\Scripts\python.exe %REPO%\tools\bundle.py capture personal >> "%LOGDIR%\nightly.log" 2>&1
rem ---- S1/S2 sleep consolidation (ROADMAP 2.8) ----
rem S1: heavy replay eval (ctx128+beam8), distillation report + replay_heavy.jsonl
%REPO%\.venv\Scripts\python.exe %REPO%\training\nightly_replay.py --prefix _max384 >> "%LOGDIR%\nightly.log" 2>&1
rem S2: lexicon mining, output to data/ (apply is manual, no user config change)
%REPO%\.venv\Scripts\python.exe %REPO%\training\mine_lexicon.py --apply >> "%LOGDIR%\nightly.log" 2>&1
rem S2.5: scenario profiles (ROADMAP 2.9) -- per-app word prefs for serving prior.
rem Reads the same stable snapshot; server.py hot-reloads data/app_profiles.json.
%REPO%\.venv\Scripts\python.exe %REPO%\training\app_profile.py "%REPO%\training\data\feedback_raw_snapshot.jsonl" --out "%REPO%\training\data\app_profiles.json" >> "%LOGDIR%\nightly.log" 2>&1
rem S2.6: kNN user memory (ROADMAP 2.2) -- input -> history selections store.
rem server.py hot-reloads data/knn_store.json the same way.
%REPO%\.venv\Scripts\python.exe %REPO%\training\knn_store.py "%REPO%\training\data\feedback_raw_snapshot.jsonl" --out "%REPO%\training\data\knn_store.json" >> "%LOGDIR%\nightly.log" 2>&1
rem S2.7: real typo distribution (ROADMAP 2.4) -- feeds dataset._aug_typo at
rem the next full training; refresh stats nightly as evidence accumulates.
%REPO%\.venv\Scripts\python.exe %REPO%\training\mine_typo.py "%REPO%\training\data\feedback_raw_snapshot.jsonl" --out "%REPO%\training\data\typo_stats.json" >> "%LOGDIR%\nightly.log" 2>&1
echo === nightly done === >> "%LOGDIR%\nightly.log"
exit /b 0

:nofeedback
echo no feedback file yet, skip >> "%LOGDIR%\nightly.log"
exit /b 0

:paused
echo personalization paused by user; nightly does nothing >> "%LOGDIR%\nightly.log"
echo === nightly done (paused) === >> "%LOGDIR%\nightly.log"
exit /b 0

:nopublish
echo gate rejected or no usable samples; active model unchanged >> "%LOGDIR%\nightly.log"
echo === nightly done (no publish) === >> "%LOGDIR%\nightly.log"
exit /b 0

:failed
echo finetune error; active model unchanged >> "%LOGDIR%\nightly.log"
echo === nightly done (error) === >> "%LOGDIR%\nightly.log"
exit /b 1
