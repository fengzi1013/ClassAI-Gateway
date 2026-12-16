#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模拟学生批量提交（用于课堂演示、驾驶舱造数据、提交链路压测）。

它做的事：用真实的学生账号走真实 HTTP 接口提交，产生的记录、审计日志、
学习单附件与真人在学生端点"提交"完全一致——不是直接写数据库。

常用姿势
--------
# 1) 先导名单、建课、发布任务（也可在网页里做完再跑这一步）
python tools/simulate_students.py --base http://127.0.0.1:8000 --admin-password 你的后台密码 \
    --roster 六年级1班名单.xlsx --import-roster --course-name "六年级人工智能" --quota 30

# 2) 抽查 8 个学生，纯文字提交
python tools/simulate_students.py --base http://127.0.0.1:8000 --admin-password 你的后台密码 \
    --task-id 3 --count 8 --seed 7

# 3) 全班提交，同时上传"填好的学习任务单"docx，并顺手打分让驾驶舱有数据
python tools/simulate_students.py --admin-password 你的后台密码 --task-id 3 \
    --count 40 --mode both --template "第03课_寻找智能小眼睛_学习任务单.docx" --grade

参数速查见 --help。所有随机行为都由 --seed 固定，可复现。
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

import httpx

# ---------------------------------------------------------------- 学生画像

PROFILES = {
    "excellent": dict(label="优秀型", length="long", score=(90, 98)),
    "steady": dict(label="踏实型", length="mid", score=(78, 88)),
    "concise": dict(label="简洁型", length="short", score=(72, 82)),
    "careless": dict(label="马虎型", length="mid", score=(55, 70)),
}

GUESS = [
    "我猜{kw}和{mv}有关系，{mv}越大，结果越明显。",
    "我觉得应该是{mv}在起作用，因为上次做实验的时候就有这种感觉。",
    "我的猜想是：只要控制好{mv}，{kw}就会稳定下来。",
    "我猜{kw}会随着时间慢慢变化，前快后慢。",
    "我认为{kw}主要受{mv}影响，其他条件影响不大。",
]

PROCESS = [
    "第一步，我先把实验材料按顺序摆好，确认{mv}是唯一改变的条件。",
    "然后我用秒表计时，每{sec}秒记录一次数据，一共记了{n}组。",
    "接着我改变{mv}，其他条件保持不变，再重复一遍刚才的步骤。",
    "我把两次的数据并排写在本子上，用不同颜色标出差别最大的地方。",
    "中途我发现读数总是晚一点，于是我让同桌帮忙看表，我负责读数。",
    "最后我把数据整理成表格，又画了一个简单的折线图。",
]

FINDING = [
    "从数据看，{mv}越大，{kw}变化越明显，说明我的猜想基本是对的。",
    "实验做完我发现，{kw}并不是一直变大，到一定程度就不太变了。",
    "对比两组数据，改变{mv}之后结果差别很明显，所以{mv}确实会影响{kw}。",
    "我原来的猜想只对了一半：{kw}确实会变，但变化没有我想的那么快。",
]

TROUBLE = [
    "第一次读数的时候手抖了一下，数据偏大，我又重新测了一遍。",
    "刚开始没控制好变量，两个条件一起变了，只好重做。",
    "表格画小了，写不下，我用铅笔在旁边补了一列。",
    "有一步没看懂，问了老师才知道要先把{mv}调到最小再开始。",
    "时间不够，最后一组数据只记了一半。",
]

EXTRA = [
    "我还想知道，如果换一种材料，结论会不会一样。",
    "下次我想把{mv}的变化范围再拉大一点，看看会不会出现新的情况。",
    "我打算回家用手机再拍一次过程，和同学对比一下。",
]

FILLERS = ["然后", "接着", "后来", "结果", "所以"]
TYPOS = [("因为", "因位"), ("已经", "以经"), ("实验", "实检"), ("观察", "关察")]


def _kw(task: dict) -> str:
    """从任务里抽一个"研究对象"关键词，让生成的答案贴着任务本身。"""
    text = " ".join(
        str(task.get(k) or "") for k in ("title", "inquiry_question", "learning_objectives")
    )
    text = re.sub(r"第\s*\d+\s*课|学习任务单|任务单|教案|【.*?】|\(.*?\)|（.*?）", " ", text)
    words = [w for w in re.split(r"[^\u4e00-\u9fa5A-Za-z0-9]+", text) if 2 <= len(w) <= 8]
    return random.choice(words) if words else "实验结果"


def _mv(rng: random.Random) -> str:
    return rng.choice(["光照强度", "距离", "温度", "角度", "时间", "材料", "颜色", "速度"])


def build_text(task: dict, rng: random.Random, profile: str, student: dict) -> str:
    meta = PROFILES[profile]
    length = meta["length"]
    kw, mv = _kw(task), _mv(rng)
    steps = [str(s) for s in (task.get("guidance") or []) if str(s).strip()]
    n_fill = {"long": 4, "mid": 3, "short": 1}[length]

    guess = rng.choice(GUESS).format(kw=kw, mv=mv)
    blocks: list[str] = []

    if length == "short":
        blocks.append(f"【我的猜想】{guess}")
        blocks.append(
            "【探究过程】我按老师给的步骤做了实验，把{mv}改变了一次又一次，"
            "每次都把看到的现象记下来。".format(mv=mv)
        )
        blocks.append("【我的发现】" + rng.choice(FINDING).format(kw=kw, mv=mv))
        return "\n\n".join(blocks)

    blocks.append(f"【我的猜想】{guess}")

    lines = ["【探究过程记录】"]
    for i in range(n_fill):
        if steps and i < len(steps):
            step = steps[i]
            lead = rng.choice(["围绕「%s」这一步，" % step[:28], "在「%s」时，" % step[:28], ""])
            lines.append(f"{i + 1}. {lead}" + rng.choice(PROCESS).format(mv=mv, sec=rng.choice([10, 15, 20, 30]), n=rng.choice([3, 4, 5, 6])))
        else:
            lines.append(f"{i + 1}. " + rng.choice(PROCESS).format(mv=mv, sec=15, n=4))
    if profile == "careless" and len(lines) > 2:
        lines.pop()  # 马虎的孩子总会漏一步
    blocks.append("\n".join(lines))

    rows = rng.sample(range(3, 9), rng.choice([3, 4, 4, 5]))
    table = ["【我的数据记录】", "次数 | {mv} | 我观察到的现象".format(mv=mv)]
    for idx, val in enumerate(rows, start=1):
        table.append(f"{idx} | {val} | " + rng.choice(["变化明显", "变化较小", "几乎没有变化", "先变大后稳定"]))
    blocks.append("\n".join(table))

    blocks.append("【我的结论】" + rng.choice(FINDING).format(kw=kw, mv=mv))
    blocks.append("【遇到的问题】" + rng.choice(TROUBLE).format(mv=mv))
    if length == "long":
        blocks.append("【还想继续研究】" + rng.choice(EXTRA).format(mv=mv))

    text = "\n\n".join(blocks)
    if profile == "careless":
        for wrong, right in TYPOS:
            if rng.random() < 0.5 and wrong in text:
                text = text.replace(wrong, right, 1)
        text += "\n\n（老师，我时间有点紧，最后一步没做完。）"
    return text


# ---------------------------------------------------------------- docx 学习单

def build_worksheet_docx(task: dict, student: dict, answer: str, out_dir: Path, template: Path | None) -> Path:
    from docx import Document
    from docx.shared import Pt

    doc = Document() if template is None or not template.exists() else Document(str(template))
    if template is not None and template.exists():
        doc.add_page_break()

    doc.add_heading("我的作答", level=1)
    info = doc.add_paragraph()
    info.add_run(
        f"姓名：{student.get('display_name', '')}    班级：{student.get('class_name', '')}    "
        f"学号：{student.get('student_no', '')}    提交时间：{time.strftime('%Y-%m-%d %H:%M')}"
    ).font.size = Pt(10.5)

    for block in answer.split("\n\n"):
        para = doc.add_paragraph()
        head = re.match(r"^【(.+?)】(.*)$", block, re.S)
        if head:
            para.add_run(f"【{head.group(1)}】").bold = True
            para.add_run(head.group(2))
        else:
            para.add_run(block)

    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{student.get('student_no', 'x')}_{student.get('display_name', 'student')}_学习单.docx"
    path = out_dir / re.sub(r'[\\/:*?"<>|]', "_", name)
    doc.save(str(path))
    return path


# ---------------------------------------------------------------- HTTP 客户端

class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.http = httpx.Client(base_url=self.base, timeout=30.0, follow_redirects=True)

    def _check(self, r: httpx.Response, what: str) -> dict:
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except Exception:
                detail = r.text[:200]
            raise SystemExit(f"✗ {what} 失败：HTTP {r.status_code} {detail}")
        return r.json() if r.content else {}

    def admin_login(self, password: str):
        return self._check(self.http.post("/api/admin/login", json={"password": password}), "教师登录")

    def create_course(self, name: str, grade: str, quota: int) -> int:
        data = self._check(self.http.post("/api/admin/courses", json={"name": name, "grade": grade, "quota": quota}), "创建课程")
        return data["course_id"]

    def import_roster(self, path: Path, password: str) -> dict:
        with path.open("rb") as fh:
            r = self.http.post("/api/admin/students/import-excel", files={"file": (path.name, fh)}, data={"password": password})
        return self._check(r, "导入名单")

    def list_students(self) -> list[dict]:
        return self._check(self.http.get("/api/admin/students"), "读取学生名单")["students"]

    def list_tasks(self) -> list[dict]:
        return self._check(self.http.get("/api/admin/tasks"), "读取任务列表")["tasks"]

    def create_task(self, payload: dict) -> int:
        return self._check(self.http.post("/api/admin/tasks", json=payload), "创建任务")["task_id"]

    def upload_worksheet(self, task_id: int, path: Path):
        with path.open("rb") as fh:
            self._check(self.http.post(f"/api/admin/tasks/{task_id}/worksheet", files={"file": (path.name, fh)}), "上传学习单")

    def publish(self, task_id: int):
        self._check(self.http.post(f"/api/admin/tasks/{task_id}/publish"), "发布任务")

    def submissions(self, task_id: int) -> dict:
        return self._check(self.http.get(f"/api/admin/tasks/{task_id}/submissions"), "读取提交")

    def evaluate(self, submission_id: int, score: float, feedback: str):
        self._check(self.http.post(f"/api/admin/submissions/{submission_id}/evaluate", json={"score": score, "feedback": feedback}), "打分")

    def student_submit_text(self, username: str, password: str, task_id: int, content: str) -> dict:
        with httpx.Client(base_url=self.base, timeout=30.0) as s:
            self._check(s.post("/api/student/login", json={"username": username, "password": password}), f"{username} 登录")
            return self._check(s.post(f"/api/student/tasks/{task_id}/submit", json={"content": content, "attachments": []}), f"{username} 提交")

    def student_submit_worksheet(self, username: str, password: str, task_id: int, docx: Path, note: str) -> dict:
        with httpx.Client(base_url=self.base, timeout=60.0) as s:
            self._check(s.post("/api/student/login", json={"username": username, "password": password}), f"{username} 登录")
            with docx.open("rb") as fh:
                r = s.post(
                    f"/api/student/tasks/{task_id}/submit-worksheet",
                    files={"file": (docx.name, fh, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    data={"content": note},
                )
            return self._check(r, f"{username} 提交学习单")


# ---------------------------------------------------------------- 主流程

def pick_task(client: Client, task_id: int | None) -> dict:
    tasks = [t for t in client.list_tasks() if t.get("status") == "published"]
    if not tasks:
        raise SystemExit("✗ 当前没有已发布的探究任务。请先在后台发布任务，或用 --create-task 从任务单建一个。")
    if task_id is None:
        task = tasks[0]
        print(f"· 未指定 --task-id，自动选用最新发布任务：#{task['id']} {task['title']}")
    else:
        match = [t for t in tasks if t["id"] == task_id]
        if not match:
            raise SystemExit(f"✗ 任务 #{task_id} 不存在或未发布（已发布：{[t['id'] for t in tasks]}）")
        task = match[0]
    # 后台列表接口不含 guidance/rubric，按学生视角再取一次完整信息
    with httpx.Client(base_url=client.base, timeout=30) as s:
        pass
    return task


def build_task_from_template(client: Client, docx_path: Path, subject: str) -> int:
    """从一份学习任务单 docx 里抽出标题/问题/要求，快速建一个草稿任务。"""
    from docx import Document

    doc = Document(str(docx_path))
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    title = next((p for p in paras if "课" in p and len(p) < 60), docx_path.stem)
    questions = [p for p in paras if p.endswith(("？", "?"))][:6]
    guidance = [re.sub(r"^\d+[.、]\s*", "", p) for p in paras if re.match(r"^\d+[.、]", p)][:8]
    payload = {
        "title": title[:120],
        "subject": subject,
        "learning_objectives": "通过动手探究，说出影响实验结果的主要因素，并能用数据支持自己的结论。",
        "inquiry_question": (questions[0] if questions else f"{title}中，关键条件会怎样影响结果？")[:2000],
        "guidance": guidance or ["提出问题并作出猜想", "设计并完成实验", "记录数据", "分析数据得出结论"],
        "requirements": "\n".join(f"- {q}" for q in questions) or "完成学习任务单上的全部问题，并写出你的结论。",
        "rubric": {"准确性": 40, "探究过程": 30, "数据记录": 20, "表达": 10},
    }
    task_id = client.create_task(payload)
    print(f"· 已从任务单创建草稿任务 #{task_id}：{payload['title']}")
    return task_id


def main() -> None:
    ap = argparse.ArgumentParser(description="模拟学生批量提交 ClassAI 探究任务")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="服务地址")
    ap.add_argument("--admin-password", required=True, help="教师后台密码（.env 里的 ADMIN_PASSWORD）")
    ap.add_argument("--task-id", type=int, help="要模拟提交的任务 ID，缺省取最新已发布任务")
    ap.add_argument("--count", type=int, default=0, help="随机抽取多少个学生提交，0 表示全部")
    ap.add_argument("--students", default="", help="指定学号或账号，逗号分隔，优先于 --count")
    ap.add_argument("--seed", type=int, default=20261205, help="随机种子，保证可复现")
    ap.add_argument("--password", default="123456", help="学生初始密码")
    ap.add_argument("--mode", choices=["text", "worksheet", "both"], default="text")
    ap.add_argument("--fill", action="store_true", help="在 --template 任务单原件上逐空填写，再作为学习单提交（推荐）")
    ap.add_argument("--imperfect", action="store_true", help="故意留空、写错一部分，模拟真实班级（按画像调比例）")
    ap.add_argument("--key", help="答案库 JSON，缺省用 data/answer_keys/<任务单名>.json")
    ap.add_argument("--template", help="学习任务单 docx 路径，生成的作答会附在原文之后")
    ap.add_argument("--out", default="data/simulated_worksheets", help="生成的 docx 存放目录")
    ap.add_argument("--grade", action="store_true", help="提交后按学生画像自动打分，让驾驶舱有数据")
    ap.add_argument("--delay", type=float, default=0.2, help="每个学生之间的间隔秒数")
    ap.add_argument("--roster", help="学生名单 xlsx（配合 --import-roster 使用）")
    ap.add_argument("--import-roster", action="store_true", help="先导入名单再模拟")
    ap.add_argument("--course-name", help="配合 --import-roster：先建一门课并开启")
    ap.add_argument("--quota", type=int, default=30, help="课程额度")
    ap.add_argument("--create-task", help="从这份任务单 docx 新建一个探究任务并发布")
    ap.add_argument("--subject", default="人工智能", help="配合 --create-task 的学科")
    ap.add_argument("--dry-run", action="store_true", help="只生成内容不提交，先看看文风")
    args = ap.parse_args()

    if args.fill and args.mode == "text":
        args.mode = "worksheet"  # 逐空填写本身就是交学习单
    rng = random.Random(args.seed)
    client = Client(args.base)
    client.admin_login(args.admin_password)

    if args.import_roster:
        if not args.roster:
            raise SystemExit("✗ --import-roster 需要同时给 --roster 名单文件")
        if args.course_name:
            client.create_course(args.course_name, "", args.quota)
            print(f"· 已开启课程：{args.course_name}（额度 {args.quota}）")
        result = client.import_roster(Path(args.roster), args.password)
        print(f"· 名单导入完成：新增 {result['created']} 人，跳过 {len(result.get('skipped', []))} 人")
        for item in result.get("skipped", [])[:5]:
            print(f"    - 第{item['row']}行 {item['student_no']}：{item['reason']}")

    task_id = args.task_id
    if args.create_task:
        task_id = build_task_from_template(client, Path(args.create_task), args.subject)
        if args.template is None:
            args.template = args.create_task
        client.upload_worksheet(task_id, Path(args.create_task))
        client.publish(task_id)
        print(f"· 任务 #{task_id} 已上传学习单并发布")

    task = pick_task(client, task_id)
    task = dict(task)
    task.setdefault("guidance", [])
    task.setdefault("inquiry_question", task.get("title", ""))
    if not task["guidance"]:
        task["guidance"] = ["提出猜想", "动手实验", "记录数据", "得出结论"]

    students = client.list_students()
    if not students:
        raise SystemExit("✗ 后台还没有学生，请先导入名单（--import-roster）")
    if args.students:
        wanted = {x.strip() for x in args.students.split(",") if x.strip()}
        chosen = [s for s in students if s["student_no"] in wanted or s["username"] in wanted]
        missing = wanted - {s["student_no"] for s in chosen} - {s["username"] for s in chosen}
        if missing:
            print(f"! 未找到这些学号/账号：{sorted(missing)}")
    elif args.count and args.count < len(students):
        chosen = rng.sample(students, args.count)
    else:
        chosen = students

    key_data = None
    if args.fill:
        if not args.template:
            raise SystemExit("✗ --fill 需要 --template 指向任务单原件 docx")
        from worksheet_filler import fill as filler_fill, load_key, summary_text as filler_summary
        if args.key:
            key_path = Path(args.key)
        else:
            stem = Path(args.template).stem
            cands = [stem, re.sub(r"[_\-—]?(学习)?(任务单|学习单|学案)$", "", stem), re.sub(r"[_\-—]?学习任务单$", "", stem)]
            key_path = next((Path("data/answer_keys") / (c + ".json") for c in cands if (Path("data/answer_keys") / (c + ".json")).exists()), Path("data/answer_keys") / (stem + ".json"))
        if not key_path.exists():
            raise SystemExit(f"✗ 找不到答案库 {key_path}；请先按任务单内容写一份，或用 --key 指定")
        key_data = load_key(key_path)
        print(f"· 使用答案库：{key_path}")

    profile_pool = list(PROFILES)
    print(f"\n· 目标：任务 #{task['id']}《{task['title']}》，本轮模拟 {len(chosen)} 人，模式 {args.mode}\n")

    results = []
    for idx, stu in enumerate(chosen, start=1):
        # 学号做种子：同一个学生每次生成同一种文风，方便复现
        s_rng = random.Random(f"{args.seed}-{stu['student_no']}")
        profile = profile_pool[(hash(stu["student_no"]) + s_rng.randrange(len(profile_pool))) % len(profile_pool)]
        if args.fill and args.imperfect and key_data is not None:
            # 优秀型几乎全对；马虎型漏得多、错得多——后台统计才有区分度
            skip, wrong = {"excellent": (.04, .06), "steady": (.10, .15),
                           "concise": (.18, .18), "careless": (.30, .35)}[profile]
            key_data["_skip_prob"] = skip
            key_data["_wrong_prob"] = wrong
        answer = build_text(task, s_rng, profile, stu)
        tag = f"[{idx}/{len(chosen)}] {stu['display_name']}({stu['student_no']}) {PROFILES[profile]['label']}"

        if args.dry_run:
            print(f"{tag}\n{answer}\n{'-' * 60}")
            results.append({"student": stu, "profile": profile, "status": "dry-run", "chars": len(answer)})
            continue

        try:
            if args.mode == "text":
                client.student_submit_text(stu["username"], args.password, task["id"], answer)
            elif args.fill:
                docx, stats = filler_fill(Path(args.template), Path(args.out), key_data, s_rng, stu)
                client.student_submit_worksheet(stu["username"], args.password, task["id"], docx, filler_summary(stats, stu))
                if args.mode == "both":
                    client.student_submit_text(stu["username"], args.password, task["id"], answer)
                answer = filler_summary(stats, stu)
            else:
                docx = build_worksheet_docx(task, stu, answer, Path(args.out), Path(args.template) if args.template else None)
                client.student_submit_worksheet(stu["username"], args.password, task["id"], docx, "已完成学习任务单，请老师批改。")
                if args.mode == "both":
                    client.student_submit_text(stu["username"], args.password, task["id"], answer)
            status = "ok"
            print(f"✓ {tag} 提交成功（{len(answer)} 字）")
        except SystemExit as exc:
            status = "fail"
            print(f"✗ {tag} {exc}")
        results.append({"student": stu, "profile": profile, "status": status, "chars": len(answer)})
        time.sleep(args.delay)

    if args.grade and not args.dry_run:
        subs = client.submissions(task["id"])
        rows = subs.get("submissions") or subs.get("rows") or []
        by_student = {r["student_id"]: r for r in rows if isinstance(r, dict)}
        graded = 0
        for item in results:
            row = by_student.get(item["student"]["id"])
            if not row:
                continue
            lo, hi = PROFILES[item["profile"]]["score"]
            score = round(rng.uniform(lo, hi), 1)
            feedback = rng.choice([
                "探究步骤完整，数据记录清楚，结论能用数据支撑。",
                "猜想与实验基本对应，建议把对比条件写得更明确。",
                "结论正确，但过程记录偏简略，下次补充完整数据。",
                "能完成任务，注意控制变量，部分步骤需要补做。",
            ])
            try:
                client.evaluate(row["id"], score, feedback)
                graded += 1
            except SystemExit as exc:
                print(f"! 打分失败 {item['student']['display_name']}：{exc}")
        print(f"\n· 已按画像自动打分 {graded} 份")

    ok = sum(1 for r in results if r["status"] == "ok")
    print("\n================ 汇总 ================")
    print(f"任务：#{task['id']} {task['title']}")
    print(f"成功 {ok} / 共 {len(results)} 人；模式 {args.mode}；seed={args.seed}")
    dist: dict[str, int] = {}
    for r in results:
        dist[r["profile"]] = dist.get(r["profile"], 0) + 1
    print("画像分布：" + "，".join(f"{PROFILES[k]['label']} {v} 人" for k, v in dist.items()))
    if args.dry_run:
        print("（--dry-run：只生成不提交）")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已中断")
        sys.exit(130)
