@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
echo 正在启动 JLC-PreFlight 本地可视化审板工作台...
python -m jlc_preflight.cli ui --port 8765
pause
