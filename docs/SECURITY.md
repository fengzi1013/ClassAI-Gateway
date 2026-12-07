# 安全与跨电脑运行说明

## 分发与克隆前的检查
- 仓库中不应出现 `.env`、`.venv`、数据库或学生上传文件；这些已由 `.gitignore` 排除，但仍需自行确认 `git status`。
- 首次启动会从 `.env.example` 创建本机 `.env`，由本机教师填写自己的 API Key 和管理员密码。
- `.env` 仅保存在教师电脑本地。不要发送给学生、同事，或上传到公开网盘、代码仓库。
- 如曾将真实 API Key 放入共享压缩包、群聊或公开仓库，应立即在模型服务商后台撤销并重新生成（提交历史里的密钥等于已泄露）。

## 跨电脑启动
- 不要复制旧电脑的 `.venv`。Python 虚拟环境包含创建时的解释器路径，不保证可移植。
- 本仓库不带 `.venv`。`start.bat` 会在新电脑上检测 Python 3.10+，并创建本机虚拟环境；检测到无效环境会自动重建。
- 需要联网安装 `requirements.txt` 中的依赖。若没有 Python 3.10+，请先安装 Python 3.11+，安装时启用 Python Launcher 或 PATH。

## 数据保护
- 数据库和上传文件位于 `data`，更新程序时应备份并保留该目录。
- `.env` 含 API Key 和管理员凭据，应限制本机账户访问并纳入备份保护；不要把 `.env` 加入分发包。
- 学生端不应获得 API Key；模型请求由教师电脑后端发起。


## 依赖安装加速（Aliyun PyPI）

首次启动或运行 `install_gateway.bat` 时，安装脚本优先使用阿里云 PyPI 镜像：
`https://mirrors.aliyun.com/pypi/simple/`。

如果阿里云镜像不可用，脚本会自动切换到官方 PyPI：
`https://pypi.org/simple`。

该设置只用于下载 Python 开源依赖，不会把教师的大模型 API Key 上传到阿里云，也不需要阿里云账号或 AccessKey。模型 API Key 仍只由本机后端从本机 `.env` 读取。

说明：这是联网安装加速，不是离线依赖包；首次安装仍需网络连接。
