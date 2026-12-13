rem HOST, PORT, LIMIT_CONCURRENCY: .env, else 127.0.0.1:9000, 20.
cd /d "%~dp0"
set "HOST=127.0.0.1"
set "PORT=9000"
set "LIMIT_CONCURRENCY=20"
if exist .env for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do set "%%a=%%b"
if exist .venv\Scripts\uvicorn.exe set "PATH=%~dp0.venv\Scripts;%PATH%"
uvicorn deposits_server:app --host %HOST% --port %PORT% --limit-concurrency %LIMIT_CONCURRENCY%
