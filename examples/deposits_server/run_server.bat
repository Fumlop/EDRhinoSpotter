rem Change below port number to match your config.yml used by cloudflared.exe
cd /d "%~dp0"
if exist .venv\Scripts\uvicorn.exe set "PATH=%~dp0.venv\Scripts;%PATH%"
uvicorn deposits_server:app --host 127.0.0.1 --port 9000 --limit-concurrency 20
