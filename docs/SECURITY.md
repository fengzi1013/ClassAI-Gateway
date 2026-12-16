# ClassAI-Gateway 3.2 安全与跨电脑运行说明

## 分发前安全要求
- 分发 ZIP 不包含 `.env`、`.venv`、数据库或学生上传文件。
- 首次启动会从 `.env.example` 创建本机 `.env`，由本机教师填写自己的 API Key 和管理员密码。
- `.env` 仅保存在教师电脑本地。不要发送给学生、同事或上传到公开网盘、代码仓库。
- 如曾将真实 API Key 放入共享 ZIP、群聊或公开仓库，应立即在模型服务商后台撤销并重新生成。

## 跨电脑启动
- 不要复制旧电脑的 `.venv`。Python 虚拟环境包含创建时的解释器路径，不保证可移植。
- 本发行包不带 `.venv`。新电脑上先双击 `first_start.bat` 完成一次性环境准备：检测 Python 3.10+、创建本机虚拟环境、安装 `requirements.txt` 依赖、从 `.env.example` 生成 `.env`、初始化数据库并校验导入。
- 日常启动只需双击 `start.bat`：服务直接在当前窗口前台运行，关闭窗口或按 Ctrl+C 即停止服务，无需单独的停止脚本；重复运行会先检测并结束占用端口的旧实例。
- 需要联网安装依赖。若没有 Python 3.10+，请先安装 Python 3.11+，安装时启用 Python Launcher 或 PATH；`requirements.txt` 变化后重新执行 `first_start.bat`（或传 `force` 参数）即可重装依赖，现有 `.env` 与 `data` 不会被覆盖。

## 数据保护
- 数据库和上传文件位于 `data`，更新程序时应备份并保留该目录。
- `.env` 含 API Key 和管理员凭据，应限制本机账户访问并纳入备份保护；不要把 `.env` 加入分发包。
- 学生端不应获得 API Key；模型请求由教师电脑后端发起。


## 依赖安装加速（Aliyun PyPI）

首次启动或运行 `first_start.bat` 时，安装脚本优先使用阿里云 PyPI 镜像：
`https://mirrors.aliyun.com/pypi/simple/`。

如果阿里云镜像不可用，脚本会自动切换到官方 PyPI：
`https://pypi.org/simple`。

该设置只用于下载 Python 开源依赖，不会把教师的大模型 API Key 上传到阿里云，也不需要阿里云账号或 AccessKey。模型 API Key 仍只由本机后端从本机 `.env` 读取。

说明：这是联网安装加速，不是离线依赖包；首次安装仍需网络连接。
