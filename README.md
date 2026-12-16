# ClassAI Gateway · 课堂 AI 网关

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white">
  <img alt="SQLite" src="https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D4?logo=windows&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-2ea44f">
</p>

一台教师机 + 一个浏览器，就能把大模型接进机房上课。后端跑在教师电脑上，学生机不需要装任何东西，也不需要知道 API Key。

学生的提问、对话、作品、评价全部落在教师机本地的 SQLite 里，不出校园网。

```
学生机浏览器 ──HTTP──┐
学生机浏览器 ──HTTP──┼──▶ 教师机 ClassAI Gateway ──▶ 大模型 API
学生机浏览器 ──HTTP──┘        └── data/classai.db（本地）
```

---

## 目录

- [它解决什么问题](#它解决什么问题)
- [功能一览](#功能一览)
- [快速开始](#快速开始)
- [配置说明](#配置说明)
- [课堂使用流程](#课堂使用流程)
- [教师后台页面](#教师后台页面)
- [目录结构](#目录结构)
- [数据与备份](#数据与备份)
- [安全说明](#安全说明)
- [开发与测试](#开发与测试)
- [常见问题](#常见问题)
- [已知限制](#已知限制)
- [文档索引](#文档索引)
- [许可](#许可)

---

## 它解决什么问题

机房场景有几个硬约束：学生机不方便装软件、不能给每个学生发 API Key、上课产生的数据不宜上云。

这个项目把三件事收在一处：

1. **一把 Key，全班共用**——Key 只存在教师机的 `.env` 里，由后端统一发起模型请求，学生端永远拿不到。
2. **额度按人算，不按机器算**——学生用账号登录，换电脑登录额度不重置；IP 白名单只是接入控制，不作为身份。
3. **数据留在本地**——对话、作品、图片、评价都在 `data/` 目录，备份就是复制一个文件夹。

---

## 功能一览

### 学生端

| 功能 | 说明 |
| --- | --- |
| 账号登录 | 账号 + 密码，PBKDF2 哈希存储，支持学生自行改密 |
| 双对话模式 | 「启发式引导」默认模式（不直接给答案，逐步追问）与普通问答，历史分开保存 |
| 提问额度 | 按「学生 × 课程」计次，跨设备登录不重置；失败未生成回答时退回额度 |
| 探究任务 | 查看教师发布的探究任务与交互式学习单，围绕任务向 AI 提问 |
| 学习单与对话 | 学习单显示区与 AI 对话左右并列、等高对齐，学生可边填写学习单边向 AI 提问 |
| 作品提交 | 文字、图片、交互式学习单在线填写（沙箱 iframe 渲染）；每份学习单最多提交 3 次 |
| 反馈查看 | 查看 AI 评价、教师评价与批注，看不到同学的作品 |
| 学习成长 | 本人提问数、作品反馈、阶段性学习报告（教师内部观察记录不下发） |

### 教师端

| 功能 | 说明 |
| --- | --- |
| 模型连接检测 | 一键真实调用文本模型，明确区分 Key 未配置 / HTTP 错误 / 超时 / 网络错误 |
| 学生账号 | 手动创建、Excel 批量导入（学号自动生成账号 `xs+学号`）、停用、重置密码、删除（含影响预览） |
| 课程管理 | 建课、按班级加入学生、每人额度、结束与重新启用 |
| 设备登记 | 记录参与课程的设备 IP 与设备编号，用于审计 |
| 学习驾驶舱 | 近 7/30/90 天统计，班级报告导出 CSV |
| 学习档案 | 对话、提问、作品、评价汇总；维护优势、兴趣、教师观察；生成阶段性学习报告 |
| 教学资源库 | 上传 PDF/DOCX/PPTX/TXT/MD 与 HTML 交互式学习单；其他格式可由 AI 生成交互式学习单；独立“教师共享教学资料”上传区 |
| 交互式学习单 | 上传或 AI 生成 HTML 学习单，自动保留样式、补齐可填写输入框、内联图片；一键送入“探究任务管理”草稿，审核发布后学生可见 |
| 班级在线表单实时可视化 | 独立 H5 页面 `/forms`，3 秒自动刷新提交进度、班级统计、最新提交动态、逐题统计与提交明细 |
| 备课助手 | 根据教材正文由 AI 生成探究任务草案（学科由模型判定，教师可手动修改），教师审核后再发布 |
| 探究任务 | 任务草稿、发布、关闭、重新启用、生成学习单 docx；任务按创建时间倒序排列 |
| 评价量规 | 五维度 100 分制，默认每项 20 分，权重可调（总和必须 100） |
| 作品评价 | AI 评价 + 教师改分改评语，支持批量评价；评价中的参考答案片段自动剥离 |
| 审计日志 | 登录、账号管理、课程与安全事件入库 |

### AI 能力

- 文本与图片统一走 OpenAI 兼容的 `/chat/completions`，默认 DeepSeek（`deepseek-flash`），流式返回。
- Base URL 自动规范化，`https://api.deepseek.com` 与 `.../v1` 两种写法都能用。
- 文本作品用 `MODEL_TEXT`，带图作品用 `MODEL_VISION`，可指向不同模型。
- 学生对话框是纯文本环境，提示词会约束模型不输出 Markdown 公式与排版符号，避免公式乱码。

---

## 快速开始

### 环境要求

- Windows 10 / 11 教师机，建议 4 核 8G 以上
- Python 3.10+（推荐 3.11）
- 教师机与学生机在同一局域网，学生机能 ping 通教师机
- 一个可用的大模型 API Key

### 方式一：一键启动（推荐，Windows）

1. 把仓库下载/克隆到教师机任意目录（路径里**不要带中文和空格**更稳妥）。
2. **首次使用**：双击 `first_start.bat`，脚本会一次性完成环境准备：检测 Python ≥ 3.10 → 创建/修复 `.venv` → 安装依赖（优先阿里云镜像，失败自动回退官方 PyPI）→ 如无 `.env` 则从 `.env.example` 复制并用记事本打开 → 初始化数据库并校验导入。完成后可选择直接调用 `start.bat` 启动。
3. 在记事本里填 `LLM_API_KEY`、`ADMIN_PASSWORD`、`ADMIN_SECRET_KEY`，按自己机房改 `STUDENT_ALLOWED_IPS`，保存关闭后回到窗口按提示继续。
4. **日常使用**：直接双击 `start.bat`，服务在当前窗口前台运行（日志直接显示），不会重复安装依赖或覆盖 `.env`。关闭该窗口或按 Ctrl+C 即停止服务，无需单独的停止脚本；如端口被旧实例占用，会自动先结束旧实例再启动。
5. 教师访问 `http://127.0.0.1:8000/admin`（实时看板 `http://127.0.0.1:8000/forms`），学生访问 `http://教师机IP:8000/`。

> 依赖装不上或 `requirements.txt` 变化时，重新运行 `first_start.bat`（或 `first_start.bat force`）即可重装，不会覆盖 `.env` 与 `data/`。

### 方式二：手动

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env          # macOS/Linux: cp .env.example .env
# 编辑 .env 填入密钥与密码

python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

### 首次验证清单

1. 教师登录 `/admin`，点「立即检测模型连接」，确认返回「模型连接成功」。
2. 创建 2 个测试学生，建 1 门课、每人额度设 3 次。
3. 两名学生分别登录，确认各自显示 3 次。
4. 学生 A 提问一次 → A 剩 2 次、B 仍剩 3 次。
5. 学生 A 换到另一台白名单电脑登录 → 额度仍是 2 次。
6. 建任务 → 发布 → 学生提交作品 → 教师评价 → 学生能看到自己的反馈、看不到同学的。
7. 重启服务，确认学生、课程、额度、对话都还在。

---

## 配置说明

全部配置走 `.env`（首次启动从 `.env.example` 复制生成）。

| 变量 | 必填 | 说明 |
| --- | :---: | --- |
| `LLM_API_KEY` | ✅ | 模型服务商密钥，只填密钥本身 |
| `LLM_API_BASE` | | 接口地址，默认 `https://api.deepseek.com`，带 `/v1` 亦可 |
| `MODEL_TEXT` | | 文本模型名，默认 `deepseek-flash` |
| `MODEL_VISION` | | 视觉模型名，默认 `deepseek-flash` |
| `ADMIN_PASSWORD` | ✅ | 教师后台登录密码 |
| `ADMIN_SECRET_KEY` | ✅ | 会话签名密钥，≥32 位随机串。`python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `LISTEN_HOST` | | `0.0.0.0` 允许局域网访问，`127.0.0.1` 仅本机 |
| `LISTEN_PORT` | | 默认 8000 |
| `DB_PATH` | | 默认 `data/classai.db` |
| `STUDENT_ALLOWED_IPS` | | 逗号分隔 IP 白名单，留空不限制。按机房实网段填写 |
| `MAX_REQUEST_BODY_SIZE` | | 单请求体上限，默认 12 MB |
| `MAX_USER_TEXT_LENGTH` | | 学生单条文本上限，默认 6000 字符 |
| `COOKIE_SECURE` | | HTTPS 部署设 `true`；局域网 HTTP 保持 `false` |

`ADMIN_PASSWORD` 或 `ADMIN_SECRET_KEY` 未配置时，后台登录接口会直接返回 503，不会以默认值放行。

---

## 课堂使用流程

**教师**

1. 登录后台 → 检测模型连接。
2. 「创建学生账号」：手动加、或用 Excel 模板批量导入（列：学生姓名 / 班级 / 学号）。导入后自动下载账号清单 CSV，账号为 `xs+学号`，初始密码 `123456`。
3. 「管理首页」建课：选年级、设每人额度、按班级加入学生。
4. 可选：「AI 教学资源库」上传教材 → 生成探究任务草案 → 审核修改 → 「探究任务管理」发布。
5. 上课：「学生账号与额度」盯已用次数，「学习成长驾驶舱」看整体进度，「学生作品与评价」批改。
6. 下课：结束课程；`backup_data.bat` 备份。

**学生**

1. 浏览器打开 `http://教师机IP:8000/`，用账号密码登录。
2. 默认进入启发式引导模式，可切普通问答。
3. 在「探究任务」里看任务、点开学习单、向 AI 提问、提交文字或图片作品。
4. 教师评价后在作品页查看自己的分数、五维度批注和评语。

---

## 教师后台页面

登录后左侧导航对应独立页面，地址可直接收藏，刷新与前进/后退都保持定位：

| 地址 | 页面 |
| --- | --- |
| `/admin?view=home` | 管理首页、模型连接检测、课程管理 |
| `/admin?view=create-students` | 创建学生账号、Excel 导入 |
| `/admin?view=dashboard` | 学习成长驾驶舱 |
| `/admin?view=portfolio` | 学生学习档案（从驾驶舱进入具体档案） |
| `/admin?view=quotas` | 学生账号与本节课额度 |
| `/admin?view=devices` | 设备登记情况 |
| `/admin?view=resources` | AI 教学资源库（交互式学习单、教师共享教学资料） |
| `/admin?view=tasks` | 探究任务管理 |
| `/admin?view=rubric` | 五维度作品评价设置 |
| `/admin?view=submissions` | 学生作品与评价 |
| `/forms` | 班级在线表单实时可视化（独立 H5 页面，3 秒自动刷新） |

后端共 96 个路由，主要分为：`/api/admin/*`（教师，全部需要后台会话）、`/api/student/*`（学生）、`/api/chat/stream`（流式问答）、`/health`（健康检查，返回模型名，不含密钥）。

---

## 目录结构

```
classai-gateway/
├─ main.py                  FastAPI 应用与全部业务逻辑（路由、提示词、流式转发、评价、学习单清洗）
├─ database.py              SQLite 建表、增量迁移、PBKDF2 密码与令牌哈希
├─ static/
│  ├─ admin.html            教师后台（单页 + view 路由，含资源库/学习单工作台/任务管理）
│  ├─ student.html          学生端（任务、学习单显示区、AI 对话左右分栏）
│  ├─ live_forms.html       班级在线表单实时可视化独立 H5 页面（/forms）
│  └─ vendor/               本地打包的 Tailwind 运行时（供学习单离线样式渲染）
├─ tools/
│  ├─ start_server.py       端口旧实例清理 + 前台启动 uvicorn
│  ├─ simulate_students.py  走真实接口批量造课堂数据（演示/压测用）
│  ├─ worksheet_filler.py   学习单 docx 逐空填写
│  └─ README_模拟提交.md
├─ tests/test_smoke.py      冒烟测试（59 项，模型响应为模拟）
├─ docs/
│  ├─ DATABASE.md           数据库设计与保留策略
│  ├─ SECURITY.md           安全与跨电脑运行说明
│  ├─ CHANGELOG.md          版本变更记录（3.1 / 3.2）
│  └─ patches/              历史补丁说明（逐次修复的技术细节）
├─ data/                    运行时数据，不入库（见 data/README.txt）
├─ first_start.bat          首次一次性环境准备（建 venv + 装依赖 + 生成 .env + 迁移）
├─ start.bat                日常快速启动（前台运行，关闭窗口即停止）
├─ backup_data.bat          备份 data 到 backups/
├─ requirements.txt
├─ .env.example
├─ .gitignore
└─ LICENSE                  MIT 许可证
```

---

## 数据与备份

- 数据库 `data/classai.db`，SQLite WAL 模式，启动时自动建表并做增量字段迁移，无需手工改表。
- 图片作品在 `data/task_uploads/`，教材原件在 `data/teaching_resources/`，均为**非静态目录**，只能经鉴权接口读取。
- `backup_data.bat` 会把整个 `data/` 复制到 `backups/data-<时间戳>/`。
- 热备份时不要只复制 `.db` 而漏掉 `-wal` / `-shm`；稳妥做法是停服务再复制，或用 SQLite 在线备份。
- 长期保存学生记录时，学校应明确保存目的、访问范围、备份周期和清理流程；不建议存家庭住址、私人电话等非必要信息。

---

## 安全说明

**已经做到的**

- 学生密码 PBKDF2 哈希；会话令牌只存哈希，且与会话密钥混合后入库。
- Cookie 为 `HttpOnly` + `SameSite=Strict`，HTTPS 下可开 `Secure`。
- 只挂载 `static` 目录，项目根目录、数据库、`.env` 均不对外。
- 学生作品与图片走鉴权接口，学生之间不可互读。
- AI 评价下发给学生前会剥离参考答案片段（子句级脱敏），避免评价把答案说出去。
- 账号停用 / 重置密码会撤销该生已有会话。
- 关键操作写审计日志。

**上线前仍需补充**（本仓库未实现，请按学校要求评估）

- 登录失败限速与锁定
- CSRF / 来源校验
- 多教师账号与角色细分（当前为单一管理员密码登录）
- 正式的安全测试与备份恢复演练

**最容易犯的错**

- 把 `.env` 提交到公开仓库。一旦提交，即使后续删除，历史里依然存在 —— 请立即去服务商后台作废并重新签发 Key。
- 把含 `.env`、`.venv`、`data/` 的整个文件夹打成压缩包发给别人。
- 把 `STUDENT_ALLOWED_IPS` 留空后直接暴露到不可信网络。

---

## 开发与测试

```bash
python -m compileall -q main.py database.py   # 语法自检
pip install pytest
PYTHONPATH=. pytest -q                        # 59 项冒烟测试
```

测试用模拟的模型流式响应，不会真实调用外部 API，也不需要 Key。覆盖登录、额度隔离、跨设备、Excel 导入、作品提交、评价脱敏、账号操作等场景。

模拟课堂数据（可选，用于演示驾驶舱与评价流程）：

```bash
# 先另开窗口启动服务，再执行
.venv\Scripts\python.exe tools\simulate_students.py ^
  --admin-password 你的后台密码 --roster 名单.xlsx --import-roster ^
  --course-name "六年级人工智能" --quota 30 --create-task "第03课_学习任务单.docx"

.venv\Scripts\python.exe tools\simulate_students.py ^
  --admin-password 你的后台密码 --task-id 1 --count 8 --seed 7 --fill --grade
```

脚本走真实 HTTP 接口和真实学生账号，产生的提交与真人在学生端点提交完全一致，不是直接改数据库。详见 `tools/README_模拟提交.md`。

---

## 常见问题

**首次启动闪退或提示未初始化**
先运行 `first_start.bat` 完成一次性环境准备；如需查看详细报错，在 cmd 里进目录执行 `start.bat` 或 `first_start.bat`。常见原因是未安装 Python 3.10+、依赖未装好、或路径含特殊字符。

**依赖装失败 / 很慢**
脚本已优先用阿里云镜像并自动回落官方 PyPI。公司或校园网有代理时，先配好 `pip` 代理再试。

**学生打不开页面**
1. 教师机 `http://127.0.0.1:8000/` 能否打开（先排除程序问题）；
2. Windows 防火墙是否放行 8000 端口；
3. `STUDENT_ALLOWED_IPS` 是否漏了学生机 IP；
4. 学生机和教师机是否同一网段。

**模型检测失败**
后台检测页会给出具体分类：Key 未配置 / 401 密钥无效 / 404 地址或模型名错 / 超时。先确认 `LLM_API_BASE` 与 `MODEL_TEXT` 和服务商文档一致。

**换个电脑额度会重置吗**
不会。额度绑在「学生 × 课程」上，与设备无关。

**复制了别人的 `.venv` 启动报错**
虚拟环境不可移植。删掉 `.venv`，重新运行 `first_start.bat`（它会检测并重建无效环境）。

**忘记管理员密码**
改 `.env` 里的 `ADMIN_PASSWORD` 后重启服务，旧会话自然失效。

**学生忘记密码**
后台「学生账号与额度」里重置，或让学生用旧密码在学生端自行修改。

---

## 已知限制

- 当前为单教师管理员模式，`admin_users` 表已预留角色字段，多教师账号尚未启用。
- 目标场景是单机 + 局域网教室，未做多实例部署、Redis 会话、反向代理配置。
- 50 台电脑并发与长时间稳定性，需要在真实机房实测，仓库内没有压测结论。
- AI 评价质量依赖提示词与模型，参考答案来自教师上传的答案文件；不同学科、不同任务单效果会有差异，重要评分请教师复核。
- 教材文本提取质量受原件版式影响（扫描版 PDF 无文本层时提取为空）。

---

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/DATABASE.md](docs/DATABASE.md) | 表结构、关系约束、保留策略、迁移说明 |
| [docs/SECURITY.md](docs/SECURITY.md) | 分发安全要求、跨电脑启动、数据保护、镜像加速 |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | 3.1 / 3.2 版本变更记录 |
| [docs/patches/](docs/patches/) | 历史补丁：导航改版、评价脱敏、批注修复、驾驶舱、课堂按班加入、启动拆分与学习单/实时看板等 |
| [tools/README_模拟提交.md](tools/README_模拟提交.md) | 模拟学生提交与自动打分脚本用法 |
| [LICENSE](LICENSE) | MIT 许可证全文 |

---

## 许可

本项目采用 [MIT License](LICENSE)，Copyright (c) 2026 fengzi1013。

你可以自由使用、修改、分发，也可以用于商业目的，只需保留版权声明与许可声明。软件按“原样”提供，不附带任何担保。

> 如需改为 AGPL-3.0 等传染性更强的许可，替换 `LICENSE` 文件内容并更新本段与顶部徽章即可。

## 免责声明

本项目为教学辅助工具，AI 生成内容可能存在错误，评价结果仅供教学参考，不应作为学生正式评价的唯一依据。
