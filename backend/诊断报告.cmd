@echo off
chcp 65001 >nul
rem 七星启动器 · 离线诊断：调用内置后端生成体检报告，并用记事本打开最新一份。
rem 无需另外安装 Python；报告输出到便携根 data 目录。
set HERE=%~dp0
"%HERE%resources\backend\SevenStarsBackend.exe" --diag
set RC=%ERRORLEVEL%

set LATEST=
for /f "delims=" %%F in ('dir /b /o-d "%HERE%data\diag_report_*.txt" 2^>nul') do (
  if not defined LATEST set LATEST=%HERE%data\%%F
)
if defined LATEST start notepad "%LATEST%"

echo.
pause
exit /b %RC%
