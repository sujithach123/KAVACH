@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or 3.12 and add it to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
if not exist ".venv\kavach_dependencies_installed" (
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
  if errorlevel 1 goto failed
  echo installed > ".venv\kavach_dependencies_installed"
)
set "KAVACH_ENV=development"
set "DATABASE_URL=sqlite:///kavach-dev.sqlite3"
set "PUBLIC_ORIGIN=http://127.0.0.1:8000"
set "OTP_DELIVERY=console"
if not exist ".kavach-secret" ".venv\Scripts\python.exe" -c "import secrets; from pathlib import Path; Path('.kavach-secret').write_text(secrets.token_hex(32))"
set /p KAVACH_SECRET=<.kavach-secret
".venv\Scripts\python.exe" -m backend.manage migrate
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from backend.config import Settings; from backend.db import DB; d=DB(Settings.from_env().database_url); c=d.connect(); r=c.execute('SELECT id FROM users WHERE role=?',('admin',)).fetchone(); c.close(); raise SystemExit(0 if r else 1)"
if errorlevel 1 (
  set /p "ADMIN_EMAIL=Enter the local administrator email: "
  call :bootstrap
  if errorlevel 1 goto failed
)
echo.
echo Open http://127.0.0.1:8000
echo Local development only. OTP codes will appear in this terminal.
".venv\Scripts\python.exe" -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
pause
exit /b
:bootstrap
".venv\Scripts\python.exe" -m backend.manage bootstrap-admin --email "%ADMIN_EMAIL%"
exit /b %errorlevel%
:failed
echo Setup failed. See the error above and START_HERE.md.
pause
exit /b 1
