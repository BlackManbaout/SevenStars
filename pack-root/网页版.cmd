@echo off
rem Seven Stars - Web edition: opens in Microsoft Edge (falls back to the default browser),
rem sharing the same backend data. If the backend is already running, open the page directly;
rem otherwise start it (--web opens Edge once the local port is ready).
set HERE=%~dp0
set PORT=5000
set EXE=%HERE%resources\core\SevenStarsBackend.exe

set EDGE=
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe
if not defined EDGE if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe

powershell -NoProfile -Command "try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',%PORT%);$c.Close();exit 0}catch{exit 1}"
if %ERRORLEVEL%==0 (
  if defined EDGE ( start "" "%EDGE%" "http://127.0.0.1:%PORT%/" ) else ( start "" "http://127.0.0.1:%PORT%/" )
  exit /b 0
)

if not exist "%EXE%" (
  echo Backend not found: %EXE%
  pause
  exit /b 1
)

rem The backend exe is a windowed app; --web opens Edge once the local port is ready.
start "" "%EXE%" --web
exit /b 0
