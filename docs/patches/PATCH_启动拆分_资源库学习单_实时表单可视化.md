# 启动脚本拆分 / 资源库 HTML 学习单 / 学生端左右分栏 / 班级在线表单实时可视化

本次改动保持原有教学、评价、任务、资料库流程兼容，均向后兼容旧库（启动时自动补列/建表）。

## 1. 一键启动拆分为「首次初始化」与「日常快速启动」

- `first_start.bat`（新增）：只负责一次性环境准备
  - 检查/修复/创建 `.venv`（要求 Python ≥ 3.10，优先 `py -3`，再回退 `python`）。
  - 依赖安装：按 `requirements.txt` 的 SHA-256 前 16 位写入 `.venv\.classai_ready` 戳记；戳记一致时跳过 `pip install`。安装优先阿里云镜像，失败自动回退官方 PyPI；传 `force` 或 `reinstall` 可强制重装。
  - `.env`：不存在时由 `.env.example` 复制并用记事本打开让用户填写；**已存在则原样保留**。
  - 创建 `data`、`data\logs`，执行 `import main` 触发建表/迁移并校验依赖导入。
  - 完成后可选择立即调用 `start.bat`。
- `start.bat`（重写）：不再包含任何 `pip install`、`venv`、`.env` 模板生成、迁移或 uvicorn 启动逻辑；只检查 `main.py`、`.venv\Scripts\python.exe`、`.venv\.classai_ready`、`.env`、`tools\background_start.py` 是否存在，环境未准备则提示运行 `first_start.bat`，否则交给 `tools/background_start.py` 后台启动。
- `start.bat` 窗口提示：启动过程中显示检查/等待提示；结束时固定输出 `RESULT: ClassAI-Gateway is RUNNING.` 或失败/未初始化结论，并 `pause` 等待按键后关闭窗口，双击打开后能明确知道是否正在运行（传入 `nopause` 参数可跳过按键）。
- `tools/background_start.py`（新增）：后台启动器
  - 读取 `.env` 的 `LISTEN_HOST`/`LISTEN_PORT`，先探测 `/health`：已健康则直接输出访问地址，**不重复启动第二实例**。
  - PID 存活但尚未健康时等待；用 `data\server.start.lock` 防止并发双击；以 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP` 分离拉起 `main.py`，输出追加到 `data\logs\server.log`（超过 5MB 自动轮转），PID 写入 `data\server.pid`。
  - 最多等待 25 秒健康检查，失败时打印日志末尾便于排查。
- `stop.bat`（新增）：按 `data\server.pid` 结束进程并清理 PID 文件。

## 2. AI 教学资源库与备课助手：HTML 交互式学习单 + 其他格式 AI 生成

- `teaching_resources` 新增 `resource_kind`（`material` / `html_worksheet`）、`worksheet_html`、`worksheet_updated_at`；新增 `form_submissions` 表记录学生在线表单作答（含 `attempts`、首次/最近提交时间，唯一键 `resource_id + student_id`）。
- 上传 `.html/.htm`：解码后经 `_clean_worksheet_html(strict=False)` 清洗，落盘为 `.html`，标记为 `html_worksheet`；学生可在线打开并提交，下载时强制 `text/plain` 防止直接渲染执行。
- 上传其他格式（PDF/DOCX/PPTX/TXT/MD）：复用任务管理的 `WORKSHEET_HTML_SYSTEM` 提示词生成交互式学习单，新增教师端接口：
  - `POST /api/admin/resources/{id}/worksheet-html/generate`
  - `GET/PUT/DELETE /api/admin/resources/{id}/worksheet-html`
  - 编辑保存也会同步更新 `html_worksheet` 资源落盘文件。
- 迁移「探究任务管理」交互式任务单能力到资源库后：
  - 后台「教学资源库」页面新增「交互式学习单工作台」（选择资源、AI 生成/预览/编辑源码/清除）。
  - 后台「探究任务管理」仅保留任务基础字段（标题、学科、目标）与任务表格操作，移除原任务表单里的学习单上传/预览/生成布局；旧任务已保存的 `worksheet_html` 仍可用，并自动回退使用来源资源的 `worksheet_html`。
- 学生端新增资源学习单接口：`GET /api/student/resources/{id}/worksheet-html`、`POST /api/student/resources/{id}/submit-worksheet-html`；资源列表显示学习单徽标与「打开/继续填写在线学习单」，并显示本人已提交次数。

## 3. 学生端「任务/学习单」与「问答」左右并列

- `static/student.html` 主区域改为两栏 Grid（≤960px 自动上下堆叠）：
  - 左栏：任务列表 + 内联学习单模块（iframe，sandbox 仅 `allow-scripts allow-forms`，CSP `default-src 'none'`）+ 学习资料列表。
  - 右栏：AI 对话（模式切换、新对话、消息流、图片上传、输入框、额度）。
- 学习单从全屏遮罩改为左栏内联卡片：打开后右侧对话始终可用；父页面仅接受来自当前 iframe `contentWindow` 的 `classai:answers` 消息，提交时按当前模式走任务接口或资源接口。

## 4. 教师端「班级在线表单实时可视化」

- 后台新增导航与页面 `forms`（`/admin?view=forms`），参考 quickform.cn 的交互：
  - 表单选择、班级筛选、手动刷新、自动刷新开关（3 秒轮询，数据未变化不重绘）。
  - 总进度环形图 + KPI 卡片（已提交、未提交、应交人数、平均填答、累计提交次数、最近提交）。
  - 班级筛选筹码（带各自进度条）、学生花名册状态点（已提交/未提交）。
  - 最新提交动态流；逐题可视化（单选/多选/下拉/滑块选项占比条与人数百分比，文本题展示回答列表）；提交明细表可展开查看完整答案。
- 新增接口：`GET /api/admin/forms`、`GET /api/admin/forms/{resource_id}/live?class_name=...`；新增 `_WorksheetSchemaParser` 解析表单字段并用 `_form_question_stats` 聚合统计；前端全部用 `textContent` 安全构建节点。

## 验证

- `pytest`：56 passed（含新增测试，覆盖资源 HTML 上传/学生提交/实时统计、其他格式 AI 生成编辑清除、后台页面归属、学生端左右布局、启动脚本拆分规则、学习单自动发布到探究任务管理及任务提交同步实时看板）。
- 批处理实测：`first_start.bat` 第二次运行跳过 pip、保留 `.env`；`start.bat` 第一次启动并输出 RUNNING 结果提示、第二次运行提示已在运行且不重复拉起；`stop.bat` 正常停止。

## 后续调整（2026-12-16）

### 5. 交互式学习单生成后发布到“探究任务管理”

- `teaching_resources` 新增 `published_task_id`，记录由学习单发布的关联探究任务。
- `POST /api/admin/resources/{id}/worksheet-html/generate` 生成后自动在“探究任务管理”创建/更新并**发布**一条探究任务（需存在进行中的课程），同时把资源置为已发布；生成结果返回 `published_task`。无进行中课程时只生成学习单并提示手动发布。
- 新增 `POST /api/admin/resources/{id}/worksheet-html/publish-task`：手动/重复发布复用同一任务，不重复创建；`GET .../worksheet-html` 返回 `published_task` 状态；资源列表返回 `published_task_status/published_task_title`。
- 关联任务自身不保存 HTML（`source_resource_id` 回退读取资源最新 `worksheet_html`），因此后续重新生成或手改 HTML 会立即同步给学生，无需重新发布。
- 资源撤回发布时关联任务自动关闭；重新发布自动恢复。清除学习单时若关联任务无学生提交则一并移除任务，有提交时返回 409 保护数据。
- 学生通过探究任务提交学习单（`/api/student/tasks/{id}/submit-worksheet-html`，仍保留最多 3 次）时同步写入 `form_submissions`，教师端“班级在线表单实时可视化”与 `form_submission_count` 照常实时统计。
- 后台资源库新增“发布到探究任务管理”按钮与状态提示（`wsTaskStatus`），资源列表提供“发布到探究任务/已发布到任务”快捷按钮，任务列表为交互式学习单任务显示徽标；上传 HTML 学习单同样可通过该按钮发布到任务管理。

### 6. 学生端左右互换并新增“学习单显示区域”

- 左右列互换：**左侧 = AI 对话**（模式、新对话、消息流、图片上传、输入框、额度），**右侧 = 本节课探究任务 + 学习单显示区域 + 教师共享教学资料**。
- 右列新增独立“学习单显示区域”（`#worksheetStage`）：未打开时显示占位说明（`#worksheetEmpty`）；点击任务中的“打开在线任务单/打开在线学习单”后，在该区域内显示内联 iframe 学习单（`#worksheetOverlay`，仍为 `sandbox="allow-scripts allow-forms"` + CSP `default-src 'none'`），关闭后恢复占位。
- 文案同步改为“左侧 AI 对话可继续使用/提问”，提交后仍可在左侧继续对话；原全屏遮罩逻辑已移除。

## 追加调整（2026-12-16 晚）
- 教师端「探究任务管理」：列表明确按创建时间倒序（后生成的排前面），后端 `ORDER BY COALESCE(t.created_at,0) DESC,t.id DESC`，前端再次按 `created_at`/`id` 倒序防护，并新增「创建时间」列；学习单重新生成/重新发布到任务时会刷新该任务的 `created_at`，使其回到最前。
- 学生端布局对调：左侧为「本节课探究任务 + 学习单显示区域 + 教师共享教学资料」，右侧为 AI 对话（右栏 sticky）。
- 学习单显示区域放大：左栏加宽为 `1.45fr`（右栏 `0.85fr`），iframe 高度改为 `clamp(560px,74vh,920px)`，空态区域 `min-height:300px`，打开学习单时自动滚动到显示区域；文案统一改为“右侧 AI 对话”。
- 测试 57 passed（含新增任务排序测试）；JS 语法检查通过。

## 学生端页面重新布局（2026-12-16 晚）
- 结构改为三段：顶部全宽「本节课探究任务」（卡片自适应多列网格）；中部 `.learning-layout` 两栏——左侧「学习单显示区域」、右侧「AI 对话」；底部全宽「教师共享教学资料」。
- 学习单区域与 AI 对话使用统一高度变量 `--study-h: clamp(600px, 72vh, 880px)`，同一网格行内等高、顶部对齐；学习单 iframe 自动撑满卡片，对话消息区内部滚动，输入框和按钮固定在底部，方便边填学习单边查询 AI。
- 学习单区域宽度 `1.55fr`，AI 对话 `0.95fr`（最小 320px）；任务卡片按 340px 自适应网格排列，窄屏（≤960px）自动单栏堆叠。
- 测试 57 passed；学生端内联 JS 语法检查通过。

## 学生端布局微调 + 启动脚本合并（2026-12-16 晚 2）
- 学生端：把「教师共享教学资料」从页面底部移入顶部右侧空白位——新增 `.top-layout` 两栏（`minmax(0,1.55fr) minmax(320px,0.95fr)`，与下方学习单/AI 对话两栏列宽一致）：左「本节课探究任务」、右「教师共享教学资料」（资料多时卡片内滚动 `max-height:min(560px,var(--study-h))`）；中部学习单显示区域 + AI 对话保持不变并上下对齐。
- 启动脚本合并：`start.bat` 同时承担启动/停止（`start.bat` 前台在当前窗口运行服务，关闭窗口或 Ctrl+C 即停止服务；`start.bat stop` / `stop.bat` 可停止其他窗口中的实例）。`stop.bat` 精简为转发 `start.bat stop`。`tools/background_start.py` 改为前台 `run` / `check` 模式：子进程与 start.bat 共享同一控制台（不再 `DETACHED_PROCESS`/`CREATE_NO_WINDOW` 脱离），日志直接显示在启动窗口；PID 写入 `data/server.pid`，`data/server.stopping` 标记用于区分“被 stop 停止”与“异常退出”（避免误报 FAILED）。重复双击时若已在其他窗口运行会提示并给出地址，不会重复启动。
- 验证：pytest 57 passed；实测 start.bat 前台启动/健康检查/stop.bat 停止（输出 `RESULT: ClassAI-Gateway has stopped.`，退出码 0）；通过 GetConsoleProcessList 确认 cmd、helper 与服务子进程共享同一控制台，关闭窗口即一并终止。

## 第三轮调整（2026-12-16 晚 3）
- 学生端左栏任务卡铺满：`.task-section #taskList` 由 `auto-fill` 改为 `auto-fit`，只有一个任务时卡片自动撑满左栏宽度，不再在右侧留出空白轨道。
- 教师端上传静态 HTML 任务单：`_clean_worksheet_html` 增加 `_autofill_worksheet_html`：
  - 保留 `<head>` 内的 `<style>`（去掉 `@import`），外链脚本仍删除；
  - 把空白的 `td/div/span` 作答区（`blank`、`blank2`、`fill` 等类）自动转为 `<input>`/`<textarea>`（带 `ws-blank` 样式与 `data-q` 题目标签，标签从表格同行前单元格/紧邻前文推断）；
  - 所有缺少 `name` 的 input/textarea/select 自动补唯一 name（q1、q2…），checkboxes 也可收集；`_WorksheetSchemaParser` 支持 `data-q` 作为标签；`_worksheet_doc` 增加空白控件默认样式。
- `start.bat` 精简为直接前台启动（参考 `start - 副本.bat`）：不再依赖 `tools/background_start.py` / `stop.bat`（两者已删除）；新增 `tools/start_server.py`：若端口上已有旧的 ClassAI-Gateway 实例会先自动停止（读 `data/server.pid` + `netstat` 查监听 PID 并 taskkill），再以 `uvicorn.run` 在当前窗口启动；等待时间最短；关闭窗口或 Ctrl+C 即停止服务；`first_start.bat` 仅保留首次环境初始化，调用 `start.bat nopause`。
- 验证：pytest 58 passed；用真实 20KB 静态 HTML 任务单测试：54 个字段自动生成、样式保留、外链脚本移除、标签可读；实测 8091 端口旧实例被新 start.bat 自动替换；旧 8000 服务未动。
