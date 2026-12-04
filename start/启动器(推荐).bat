@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"
set "BE=%ROOT%\backend"

REM Port: override via SEVEN_STARS_PORT, default 5000 (no hard-coded install path)
set "PORT=%SEVEN_STARS_PORT%"
if not defined PORT set "PORT=5000"

REM Locate Python from PATH first, then launcher, then per-user version dirs (env-driven, no fixed username)
set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY where py >nul 2>&1 && set "PY=py"
if not defined PY (
  for %%V in (Python313 Python312 Python311 Python310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\%%V\python.exe"
  )
)
if not defined PY (
  echo [ERROR] Python not found in PATH. Please install Python 3.10+ and add it to PATH.
  pause
  exit /b 1
)

"%PY%" --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python installation is invalid.
  pause
  exit /b 1
)

"%PY%" -c "import flask" >nul 2>&1
if errorlevel 1 (
  echo Flask not found, installing...
  "%PY%" -m pip install -r "%ROOT%\requirements.txt"
)

if not exist "%BE%\templates" mkdir "%BE%\templates"
if not exist "%BE%\static\uploads" mkdir "%BE%\static\uploads"

echo Killing old Python app.py instances...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
timeout /t 1 >nul

start "" powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 60;$i++){try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',%PORT%);$c.Close();break}catch{Start-Sleep -Milliseconds 200}}; Start-Process 'http://127.0.0.1:%PORT%'"
cd /d "%BE%"
"%PY%" "%BE%\app.py"

echo.
echo [Backend stopped]
pause
