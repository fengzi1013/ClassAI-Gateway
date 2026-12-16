@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist data (
  echo 尚无 data 数据目录，无需备份。
  pause
  exit /b 0
)
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set STAMP=%%i
if not exist backups mkdir backups
echo 正在备份 data 到 backups\data-%STAMP% ...
robocopy data "backups\data-%STAMP%" /E /COPY:DAT /R:1 /W:1
if errorlevel 8 (
  echo 备份失败，请检查磁盘空间和文件权限。
  pause
  exit /b 1
)
echo 备份完成。请同时妥善保管 .env 文件，但不要将其发送给学生或上传到公开仓库。
pause
