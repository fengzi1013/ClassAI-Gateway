#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一份《学习任务单》docx 按学生画像填写成"学生真的写过"的样子。

为什么单独抽出来：任务单是填空 + 表格的结构，泛泛写一段探究报告填不进那些
＿＿＿ 和空单元格里。这里按"答案库 + 池子"的思路填：

  - 答案库（answer key，JSON）：每个填空点给定若干种写法（variants），
    每个学生随机取一种 → 同一个班交上来的答案不会一字不差。
  - 池子（pools）：表格里"位置 / 朝向 / 判断 / 理由"这类列，按列名取词。
  - 兜底：answer key 没覆盖到的空，用 general 池填，保证不留空。

answer key 长这样（放在 data/answer_keys/<任务单名>.json）：

  {
    "blanks": [
      {"contains": "摄像头就像设备", "variants": [["眼睛"], ["一双眼睛"]]},
      {"contains": "做三件事",       "variants": [["先看","再比","后判断"]]}
    ],
    "rows": [
      {"contains": "校门口的闸机", "variants": [["只记录","它只把画面存下来，要人自己看"]]}
    ],
    "pools": {
      "位置": ["校门口闸机", "教室门口", "小区大门"],
      "朝向": ["朝着校门", "正对走廊"],
      "判断": ["只记录", "会认"],
      "理由": ["它只把画面存下来，要人自己看", "它能认出是谁，还会判断"],
      "general": ["我在这里写下了自己的想法"]
    }
  }

用法（一般不单独跑，由 simulate_students.py 调用）：
  python tools/worksheet_filler.py --template 任务单.docx --key key.json --out out/ --count 3
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

# 全角/半角下划线连续 2 个以上都算一个空
BLANK_RE = re.compile(r"[＿_]{2,}")
# 表格里提示"自己找一处"的占位文字
PLACEHOLDER_RE = re.compile(r"（?(自己找|自选|示例|请填)")

DEFAULT_POOLS = {
    "位置": ["校门口闸机", "教室门口上方", "小区大门", "地下车库入口", "超市收银台上方"],
    "朝向": ["朝着校门，进出的人都能拍到", "正对走廊", "对着马路", "朝着收银台"],
    "判断": ["只记录", "会认"],
    "理由": ["它只把画面存下来，要人自己看", "它能认出画面里是什么，还会自己做判断", "它不会判断，只是把画面存下来"],
    "general": ["我的想法写在这里", "这一点我还在想"],
}

IDENTITY_KEYS = ("班级", "姓名", "学号", "日期")


def load_key(path: Path | None) -> dict:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pools = dict(DEFAULT_POOLS)
    pools.update({k: v for k, v in (data.get("pools") or {}).items() if v})
    data["pools"] = pools
    # 支持"整段横线"型作答区：答案库给一个 sequence，逐行往下填，别每行都写同一句
    if data.get("sequences"):
        data["_sequences"] = data["sequences"]
    elif data.get("sequence"):
        data["_sequences"] = [data["sequence"]]
    for entry in data.get("blanks", []):
        if entry.get("sequences"):
            data["_sequences"] = entry["sequences"]
        elif entry.get("sequence"):
            data["_sequences"] = [entry["sequence"]]
    if data.get("_sequences"):
        data["_sequence"] = data["_sequences"][0]
        data["_seq_pos"] = 0
    return data


def _pick(values: list, rng: random.Random):
    return rng.choice(values) if values else ""


def _tidy(text: str) -> str:
    """填空后常见的中文标点问题：'？。' '。。' '，。' 之类。"""
    text = re.sub(r"([？?！!。])([。．.])", r"\1", text)
    text = re.sub(r"[，,]\s*。", "。", text)
    text = text.replace("。。", "。")
    return text


def _fill_paragraph(par: Paragraph, key: dict, rng: random.Random, stats: dict) -> None:
    """把段落里的空按答案库填掉；一个空可能被拆在多个 run 里，所以整体重写段落。"""
    if not BLANK_RE.search(par.text):
        return
    text = par.text
    entry = next((e for e in key.get("blanks", []) if e.get("contains") and e["contains"] in text), None)
    variants = entry.get("variants") if entry else None
    # 整段就是一个空（如"我的记录区"下面那几行横线）：按 sequence 逐行接上，别每行都写同一句
    only_blank = not BLANK_RE.sub("", text).strip()
    if only_blank and key.get("_sequence"):
        seq = key["_sequence"]
        pos = key.get("_seq_pos", 0)
        if pos >= len(seq):
            return  # 横线比答案多出来的那几行，就让它空着——真实学生也没写完
        value = seq[pos]
        key["_seq_pos"] = pos + 1
        stats["blanks"] += 1
        _rewrite(par, BLANK_RE.sub(value, text, count=1), stats)
        return
    if rng.random() < key.get("_skip_prob", 0.0):
        return  # 这个学生这一题空着没写
    chosen = _variant_values(entry, rng, key) if entry else None

    blanks = list(BLANK_RE.finditer(text))
    pieces: list[str] = []
    cursor = 0
    for idx, m in enumerate(blanks):
        pieces.append(text[cursor:m.start()])
        if chosen:
            value = chosen[min(idx, len(chosen) - 1)]
        else:
            value = _pick(key["pools"].get("general", DEFAULT_POOLS["general"]), rng)
            stats["fallback"] += 1
        pieces.append(value)
        stats["blanks"] += 1
        cursor = m.end()
    pieces.append(text[cursor:])

    _rewrite(par, "".join(pieces), stats)


def _rewrite(par: Paragraph, new_text: str, stats: dict) -> None:
    """保留第一个 run 的字体样式整体重写，避免一个空被拆成多个 run 填歪。"""
    new_text = _tidy(new_text)
    for run in par.runs[1:]:
        run.text = ""
    if par.runs:
        par.runs[0].text = new_text
    else:
        par.add_run(new_text)


def _column_pool(header: str, key: dict) -> list:
    for name, values in key["pools"].items():
        if name != "general" and name in header:
            return values
    return key["pools"].get("general", DEFAULT_POOLS["general"])


def _variant_values(entry: dict, rng: random.Random, key: dict):
    """按概率挑一个"写错"的答案，否则走正确答案的轮换逻辑。"""
    if entry is None:
        return None
    if entry.get("wrong") and rng.random() < key.get("_wrong_prob", 0.0):
        return list(rng.choice(entry["wrong"]))
    return _choose_variant(entry, rng, key)


def _choose_variant(entry: dict, rng: random.Random, key: dict):
    """同一答案条目的不同写法轮流用，避免两行"自己找一处"填成一模一样。"""
    variants = entry.get("variants") or []
    if not variants:
        return None
    pool = key.setdefault("_variant_pool", {}).setdefault(entry["contains"], list(range(len(variants))))
    if not pool:
        pool.extend(range(len(variants)))
        rng.shuffle(pool)
    idx = pool.pop(rng.randrange(len(pool)))
    return list(variants[idx])


def _fill_table(table: Table, key: dict, rng: random.Random, stats: dict) -> None:
    if not table.rows:
        return
    header = [c.text.strip() for c in table.rows[0].cells]
    is_header = any(h in ("我填", "我的理由", "只记录 / 会认", "会认的“小眼睛”") for h in header) or len(set(header)) == len(header) and any(header)

    for row in table.rows[1:]:
        cells = row.cells
        texts = [c.text.strip() for c in cells]
        row_key = " ".join(t for t in texts if t)
        # 同一行可能命中多个答案条目（如"图像识别技术"同时出现在判断题和选择题里），
        # 取 contains 最长的那个，越具体越准。
        hits = [e for e in key.get("rows", []) if e.get("contains") and e["contains"] in row_key]
        entry = max(hits, key=lambda e: len(e["contains"])) if hits else None

        if rng.random() < key.get("_skip_prob", 0.0):
            continue  # 这一行空着
        values = _variant_values(entry, rng, key) if entry else None

        # 目标单元格：先看有没有空单元格，没有就填带 ＿＿ 的那一格
        empty_idx = [i for i, t in enumerate(texts) if not t]
        if values is None:
            # 按列名分配池子
            values = []
            for i, t in enumerate(texts):
                if t and i == 0:
                    continue
                col = header[i] if i < len(header) else ""
                values.append(_pick(_column_pool(col, key), rng))

        for slot, i in enumerate(empty_idx):
            if slot < len(values) and values[slot]:
                cells[i].text = str(values[slot])
                stats["cells"] += 1
        # 答案比空格多（例如"做三件事：＿＿、＿＿、＿＿"只留一个作答格）：合并进最后一格
        if values and len(empty_idx) == 1 and len(values) > 1:
            cells[empty_idx[0]].text = "、".join(str(v) for v in values)
        # 单元格里带空格的填空题：跳过第 1 列（那是题目本身，答案写进"我填"那列）
        for i, cell in enumerate(cells):
            if i == 0 and len(cells) > 1:
                continue
            for par in cell.paragraphs:
                if BLANK_RE.search(par.text):
                    _fill_paragraph(par, key, rng, stats)

        # 自评栏打星：真实学生会打 2~3 颗星，师评栏留空给人打
        for i, head in enumerate(header):
            if i < len(cells) and "自评" in head and "☆" in cells[i].text:
                stars = rng.choice([2, 3, 3, 3])
                cells[i].text = "★" * stars + "☆" * (3 - stars)
                stats["cells"] += 1

    if not is_header:
        return


def _fill_identity(doc: Document, student: dict) -> None:
    """班级/姓名/学号/日期 这些横线，按学生真实信息填。"""
    values = {
        "班级": student.get("class_name", ""),
        "姓名": student.get("display_name", ""),
        "学号": student.get("student_no", ""),
        "日期": time_str(),
    }
    for par in doc.paragraphs:
        if not BLANK_RE.search(par.text):
            continue
        text = par.text
        new = text
        for label, val in values.items():
            if label in text and val:
                new = re.sub(rf"({label}\s*[:：]\s*)[＿_]+", lambda m: m.group(1) + val, new)
        if new != text:
            for run in par.runs[1:]:
                run.text = ""
            if par.runs:
                par.runs[0].text = new
            else:
                par.add_run(new)


def time_str() -> str:
    import datetime

    return datetime.date.today().strftime("%Y-%m-%d")


def count_blanks(doc: Document) -> int:
    n = sum(1 for p in doc.paragraphs if BLANK_RE.search(p.text))
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                n += sum(1 for p in cell.paragraphs if BLANK_RE.search(p.text))
    return n


def collect_answers(doc: Document) -> list[str]:
    """把填好的内容抽成"1. xxx 2. yyy"，用作提交到后端的文字说明。"""
    out = []
    for par in doc.paragraphs:
        t = par.text.strip()
        if t and not BLANK_RE.search(t) and len(t) > 6 and not t.endswith(("：", ":")):
            out.append(t)
    for table in doc.tables:
        for row in table.rows[1:]:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if len(cells) >= 2:
                out.append(" / ".join(cells))
    return out


def fill(template: Path, out: Path, key: dict, rng: random.Random, student: dict) -> tuple[Path, dict]:
    doc = Document(str(template))
    key["_seq_pos"] = 0  # 每个学生从第一行横线开始写，别接着上一个人往下数
    key["_variant_pool"] = {}  # 同一份任务单里，同一空不填重复答案
    if key.get("_sequences"):
        key["_sequence"] = rng.choice(key["_sequences"])
    stats = {"blanks": 0, "cells": 0, "fallback": 0}
    _fill_identity(doc, student)
    for par in doc.paragraphs:
        _fill_paragraph(par, key, rng, stats)
    for table in doc.tables:
        _fill_table(table, key, rng, stats)
    stats["remaining"] = count_blanks(doc)
    stats["answers"] = collect_answers(doc)

    out.mkdir(parents=True, exist_ok=True)
    name = f"{student.get('student_no', 'x')}_{student.get('display_name', 'student')}_{template.stem}.docx"
    path = out / re.sub(r'[\\/:*?"<>|]', "_", name)
    doc.save(str(path))
    return path, stats


def summary_text(stats: dict, student: dict, limit: int = 12) -> str:
    lines = [f"老师好，我是{student.get('class_name', '')}{student.get('display_name', '')}，学习任务单已完成，提交如下："]
    for i, item in enumerate(stats["answers"][:limit], start=1):
        lines.append(f"{i}. {item}")
    lines.append("（详细作答见附件学习单。）")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="按答案库填写学习任务单 docx")
    ap.add_argument("--template", required=True)
    ap.add_argument("--key", help="答案库 JSON")
    ap.add_argument("--out", default="data/simulated_worksheets")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    key = load_key(Path(args.key) if args.key else None)
    rng = random.Random(args.seed)
    demo = [
        {"display_name": "示例甲", "class_name": "六年级1班", "student_no": "60101"},
        {"display_name": "示例乙", "class_name": "六年级1班", "student_no": "60102"},
        {"display_name": "示例丙", "class_name": "六年级1班", "student_no": "60103"},
    ]
    for student in demo[: args.count]:
        path, stats = fill(Path(args.template), Path(args.out), key, rng, student)
        print(f"{path.name}  填空 {stats['blanks']} 处 / 表格 {stats['cells']} 格 / 兜底 {stats['fallback']} / 剩余空 {stats['remaining']}")


if __name__ == "__main__":
    main()
