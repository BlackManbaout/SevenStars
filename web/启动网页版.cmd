@echo off
chcp 65001 >nul
rem 七星启动器 · Web 版本地启动脚本
rem 先确保桌面端后端已在 127.0.0.1:5000 运行，再双击本脚本。
set HERE=%~dp0
cd /d "%HERE%"

where py >nul 2>&1
if %ERRORLEVEL%==0 (
  py app.py
) else (
  python app.py
)
pause
