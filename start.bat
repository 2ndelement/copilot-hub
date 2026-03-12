@echo off
chcp 65001 >nul
echo ========================================
echo   Copilot Hub - Windows 启动
echo ========================================
echo.

cd /d "%~dp0"

:: 检查 uv
where uv >nul 2>&1
if errorlevel 1 (
    echo [提示] 未找到 uv，正在安装...
    powershell -Command "irm https://astral.sh/uv/install.ps1 | iex"
)

:: 安装依赖
echo [1/3] 安装后端依赖...
call uv sync --quiet

echo [2/3] 安装前端依赖...
cd frontend
call npm install --prefer-offline --silent
call npm run build
cd ..

echo [3/3] 启动服务...
echo 访问地址: http://localhost:8000
echo.

call uv run uvicorn main:app --host 0.0.0.0 --port 8000 --loop uvloop

pause
