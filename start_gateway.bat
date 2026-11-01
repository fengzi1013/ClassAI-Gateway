@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM ---------- 0. 自动申请管理员权限（80端口需要） ----------
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo 正在申请管理员权限（监听80端口需要）...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

echo ============================================
echo   机房内网AI助教网关 - 启动脚本
echo ============================================
echo.

REM ---------- 1. 检测 Python ----------
set "PY=python"
python --version >nul 2>&1
if errorlevel 1 (
    py --version >nul 2>&1
    if errorlevel 1 (
        echo [错误] 未检测到 Python，请先安装 Python 3.9+ 并勾选 "Add to PATH"
        echo        下载地址：https://www.python.org/downloads/
        echo.
        pause
        exit /b 1
    ) else (
        set "PY=py"
    )
)
echo [1/3] 已找到 Python 解释器
%PY% --version

REM ---------- 2. 检测并安装依赖 ----------
echo.
echo [2/3] 检查依赖...
%PY% -c "import fastapi, uvicorn, httpx, dotenv" >nul 2>&1
if errorlevel 1 (
    echo       首次运行，正在安装依赖，请稍候...
    %PY% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络或手动执行：
        echo        %PY% -m pip install -r requirements.txt
        echo.
        pause
        exit /b 1
    )
) else (
    echo       依赖已就绪
)

REM ---------- 3. 检查 .env 配置 ----------
echo.
echo [3/3] 检查配置...
if not exist ".env" (
    echo [警告] 未找到 .env 配置文件，服务将以默认配置启动
    echo        如需使用大模型，请补充 .env 中的 LLM_API_KEY 等配置
)

echo.
echo 启动服务中... 学生浏览器访问 http://本机IP （无需端口号）
echo 按 Ctrl+C 停止服务
echo ============================================
echo.
%PY% main.py

pause
