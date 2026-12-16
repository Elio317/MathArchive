# -*- coding: utf-8 -*-
"""本地导入：把用户自备题目 JSON 幂等地并入演示库（保留既有导入与种子数据）。

契约字段（全部可选，至少需要 qid 与 stem/answer 之一）：
qid, stem, answer, answer_tex, source, tags[], unit, unit_desc,
goal_code, goal_desc, usage[{cls, exam, date}]

写入表：question/text_source/material_class/tag/question_tag/goal/goal_unit/
question_goal/usage_record/question_version；导入文件移入 import/ 归档（重建重放）。
"""
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FACTS = ROOT / "database" / "facts.sqlite"
IMPORT_DIR = ROOT / "database" / "import"


def _clean(s):
    return "" if s is None else str(s)


def apply(con: sqlite3.Connection, data: dict) -> dict:
    """把一条导入契约写入给定连接（幂等：先删该题旧行）。返回统计。"""
    qid = _clean(data.get("qid")).strip()
    stem = _clean(data.get("stem")).strip()
    answer = _clean(data.get("answer")).strip()
    answer_tex = _clean(data.get("answer_tex")).strip()
    if not qid:
        raise RuntimeError("导入契约缺少必填字段 qid")
    if not stem and not answer:
        raise RuntimeError("导入契约至少需要 stem 或 answer 之一")
    source = _clean(data.get("source")).strip() or "用户导入"
    tags = data.get("tags") or []
    unit = _clean(data.get("unit")).strip()
    unit_desc = _clean(data.get("unit_desc")).strip()
    goal_code = _clean(data.get("goal_code")).strip()
    goal_desc = _clean(data.get("goal_desc")).strip()
    usages = data.get("usage") or []
    if not isinstance(tags, list) or not isinstance(usages, list):
        raise RuntimeError("导入契约字段 tags / usage 必须是数组")
    digest = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:16]

    cur = con.cursor()
    for t in ("question", "text_source", "material_class", "question_tag",
              "question_goal", "usage_record", "question_version"):
        cur.execute(f"DELETE FROM {t} WHERE qid = ?", (qid,))

    cur.execute(
        "INSERT INTO question (qid, source, orig_no, prefix, content, origin_text, raw_row) "
        "VALUES (?, ?, ?, '0', ?, ?, 1)", (qid, source, qid, stem, stem))
    rows = [("stem", stem)]
    if answer:
        rows.append(("answer", answer))
    if answer_tex:
        rows.append(("answer_tex", answer_tex))
    for kind, text in rows:
        cur.execute("INSERT INTO text_source (qid, kind, text) VALUES (?, ?, ?)",
                    (qid, kind, text))
    cur.execute(
        "INSERT INTO material_class (qid, cls, has_tex, has_stem, has_crop, has_ans, "
        "has_png, has_old, is_olddiff, has_ans_tex) VALUES (?, 'A', ?, 1, 0, ?, 0, 0, 0, ?)",
        (qid, 1 if answer_tex else 0, 1 if answer else 0, 1 if answer_tex else 0))

    for t in tags:
        t = _clean(t).strip()
        if not t:
            continue
        cur.execute("INSERT OR IGNORE INTO tag (tag, level, cnt) VALUES (?, '未分类', 0)", (t,))
        cur.execute("INSERT OR IGNORE INTO question_tag (qid, tag) VALUES (?, ?)", (qid, t))

    if unit:
        cur.execute(
            "INSERT OR IGNORE INTO goal_unit (unit, name, description, source) VALUES (?, ?, ?, '导入')",
            (unit, unit_desc or unit, unit_desc,))
        if goal_code:
            cur.execute(
                "INSERT OR IGNORE INTO goal (code, unit, name, description, description_archive, "
                "is_current, declared_count, source) VALUES (?, ?, ?, ?, NULL, 1, 1, '导入')",
                (goal_code, unit, unit_desc or unit, goal_desc or unit_desc or unit,))
            cur.execute(
                "INSERT INTO question_goal (qid, code, unit, valid, orphan_reason, source, row_no) "
                "VALUES (?, ?, ?, 1, '', '导入', 1)", (qid, goal_code, unit))

    for u in usages:
        cls = _clean(u.get("cls")).strip()
        exam = _clean(u.get("exam")).strip()
        date = _clean(u.get("date")).strip() or exam
        if not cls:
            continue
        cohort = cls[:2] if len(cls) >= 2 else cls
        class_no = cls[2:] if len(cls) > 2 else ""
        cur.execute(
            "INSERT INTO usage_record (qid, cohort, class_no, reg_path) VALUES (?, ?, ?, ?)",
            (qid, cohort, class_no, f"导入/{cls}/{exam}"))

    cur.execute(
        "INSERT INTO question_version (qid, version_no, kind, text_digest, asset_id, note) "
        "VALUES (?, 2, 'user_import', ?, '', '用户导入')", (qid, digest))

    cur.execute("UPDATE tag SET cnt = (SELECT COUNT(*) FROM question_tag qt WHERE qt.tag = tag.tag)")
    return {"qid": qid, "tags": len(tags), "usages": len(usages), "goal": goal_code or ""}


def replay_all(con: sqlite3.Connection) -> dict:
    """重建时重放 import/ 归档的全部契约。返回 {files, qids}。"""
    files = sorted(IMPORT_DIR.glob("*.json")) if IMPORT_DIR.exists() else []
    qids = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            qids.append(apply(con, data)["qid"])
        except Exception as e:
            raise RuntimeError(f"重放导入失败（{f.name}）：{e}")
    return {"files": len(files), "qids": qids}


def run(payload_path: str):
    src = Path(payload_path)
    try:
        data = json.loads(src.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"JSON 解析失败（{src}）：{e}")
    con = sqlite3.connect(str(FACTS))
    try:
        info = apply(con, data)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    dst = IMPORT_DIR / f"{info['qid']}.json"
    if src.resolve() != dst.resolve():
        shutil.copy2(str(src), str(dst))
    print(f"导入完成：{info['qid']}（标签 {info['tags']}；目标 {info['goal'] or '无'}；"
          f"使用记录 {info['usages']}）已归档至 import/{dst.name}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: import_local.py <qid>.json")
        sys.exit(2)
    run(sys.argv[1])
