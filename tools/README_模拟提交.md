# 模拟学生提交（tools/）

给老师做课堂演示、给驾驶舱造数据用的两个脚本。全部走真实 HTTP 接口 + 真实学生账号，
产生的提交、审计日志、附件和真人在学生端点「提交」完全一样，不是直接改数据库。

## 一、准备（一次性）

1. 名单：Excel 三列 `学生姓名 / 班级 / 学号`（可直接用后台的导入模板）。
2. 任务单：老师发给学生的那份 `.docx` 原件。
3. 答案库：`data/answer_keys/<任务单名>.json`。里面是每个空的几种写法，
   由 AI 按任务单内容生成；新的一课要新写一份。

## 二、跑起来

```bat
:: 0) 先启动服务（另开一个窗口）
start.bat

:: 1) 导名单 + 建课 + 从任务单建任务并发布（第一次才需要）
.venv\Scripts\python.exe tools\simulate_students.py ^
  --admin-password 你的后台密码 --roster 六年级1班名单.xlsx --import-roster ^
  --course-name "六年级人工智能" --quota 30 ^
  --create-task "第03课_寻找智能小眼睛_学习任务单.docx"

:: 2) 随机 8 人，逐空填写任务单并提交（最常用）
.venv\Scripts\python.exe tools\simulate_students.py ^
  --admin-password 你的后台密码 --task-id 1 --count 8 --seed 7 --fill

:: 3) 全班提交 + 自动打分，让驾驶舱有数据
.venv\Scripts\python.exe tools\simulate_students.py ^
  --admin-password 你的后台密码 --task-id 1 --count 40 --fill --grade

:: 想先看文风不提交
.venv\Scripts\python.exe tools\simulate_students.py --admin-password 你的后台密码 --task-id 1 --count 2 --dry-run
```

## 三、几个要注意的点

- **学习单每份最多提交 3 次**（系统限制）。同一个学生重复跑会消耗次数，
  `--students 60101,60102` 可以精确控制谁交。
- `--seed` 固定后结果可复现：同一个学生每次都是同一种文风、同一套答案选择；
  换 seed 就是另一批。
- 学生画像（优秀/踏实/简洁/马虎）按学号散列分配，马虎型会漏一步、带错别字，
  简洁型只写两三句，优秀型有拓展思考。分数由 `--grade` 按画像区间随机打。
- 生成的学习单默认落在 `data/simulated_worksheets/`，`--out` 可改。
- 学生初始密码默认 `123456`，`--password` 可改。

## 四、文件

| 文件 | 作用 |
| --- | --- |
| `simulate_students.py` | 主脚本：选人、生成作答、登录取 token、提交、打分 |
| `worksheet_filler.py` | 把任务单 docx 逐空填好（段落填空 + 表格 + 自评打星） |
| `../data/answer_keys/*.json` | 每课的答案库 |
