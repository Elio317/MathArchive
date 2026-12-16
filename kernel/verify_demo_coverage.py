# -*- coding: utf-8 -*-
"""演示覆盖门禁（MA-003E-04）。

仅用于发行版自带演示数据的验收，不写入普通用户的数据导入逻辑。
对应 ChatGPT 验收意见第四节给出的独立验证模块，并按实际 kind 契约扩展。
"""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path

DEMO_QIDS = {"000001", "000002", "000003", "000004", "000005", "000006",
             "000007", "000008", "000009", "000010", "000011", "000012"}

REQUIRED_COVERAGE = (
    "material_class",
    "question_version",
    "asset",
    "text_source",
    "question_tag",
    "question_goal",
    "lecture_item",
    "usage_record",
    "student_record",
)

# 每道题必须存在的素材 kind（对应四来源 + 三个版本形态）
REQUIRED_TEXT_KINDS = {"tex", "answer", "answer_tex", "old"}
REQUIRED_ASSET_KINDS = {"png", "pdf_crop", "pdf_answer_crop", "old_tex"}


def verify_demo_coverage(conn: sqlite3.Connection, qids: set | frozenset | None = None) -> dict:
    expected = DEMO_QIDS if qids is None else set(qids)
    actual_qids = {r[0] for r in conn.execute("SELECT qid FROM question")}
    out: dict = {}
    out["qids_match"] = (actual_qids == expected, sorted(actual_qids))
    out["tables"] = {}
    for t in REQUIRED_COVERAGE:
        rows = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        if t == "student_record":
            # 学习记录按 scores 契约播种（MA-004D 批准口径 <0.9995）；最低 3 学生 × 3 题矩阵 9 行
            out["tables"][t] = (rows >= 9, rows)
        else:
            out["tables"][t] = (rows > 0, rows)
    out["text_kinds"] = {}
    for k in REQUIRED_TEXT_KINDS:
        qids = {r[0] for r in conn.execute("SELECT DISTINCT qid FROM text_source WHERE kind=?", (k,))}
        out["text_kinds"][k] = (qids == expected, sorted(qids))
    out["asset_kinds"] = {}
    for k in REQUIRED_ASSET_KINDS:
        qids = {r[0] for r in conn.execute("SELECT DISTINCT qid FROM asset WHERE kind=?", (k,))}
        out["asset_kinds"][k] = (qids == expected, sorted(qids))
    out["versions"] = {}
    for qid in expected:
        n = conn.execute("SELECT COUNT(*) FROM question_version WHERE qid=?", (qid,)).fetchone()[0]
        out["versions"][qid] = (n >= 1, n)
    # 素材索引与磁盘文件一致（文件相对 app 根）
    app_root = Path(__file__).resolve().parent.parent / "app"
    missing = []
    for qid in expected:
        for rel in (f"assets/question_images/{qid}.png",
                    f"database/materials/原版PDF/{qid}.pdf",
                    f"database/materials/原版解答/{qid}ans.pdf",
                    f"database/materials/历史TeX/{qid}.tex"):
            if not (app_root / rel).is_file():
                missing.append(rel)
    for lid in ("G20269901", "G20269902"):
        if not (app_root / "database" / "讲义原件" / f"{lid}.pdf").is_file():
            missing.append(f"database/讲义原件/{lid}.pdf")
    out["disk_files_missing"] = missing
    out["disk_ok"] = not missing
    # 空内容防线：拒绝零字节/纯空文本素材
    empty = []
    for qid in expected:
        png = app_root / f"assets/question_images/{qid}.png"
        if png.stat().st_size < 200:
            empty.append(str(png))
        for kind in REQUIRED_TEXT_KINDS:
            text = conn.execute("SELECT text FROM text_source WHERE qid=? AND kind=?", (qid, kind)).fetchone()
            if not text or not text[0].strip():
                empty.append(f"{qid}:{kind}")
    out["empty_materials"] = empty
    return out


def verify_all(conn: sqlite3.Connection, qids: set | frozenset | None = None) -> tuple[bool, dict]:
    r = verify_demo_coverage(conn, qids)
    ok = r["qids_match"][0] and r["disk_ok"] and not r["empty_materials"]
    ok = ok and all(v[0] for v in r["tables"].values())
    ok = ok and all(v[0] for v in r["text_kinds"].values())
    ok = ok and all(v[0] for v in r["asset_kinds"].values())
    ok = ok and all(v[0] for v in r["versions"].values())
    return ok, r


if __name__ == "__main__":
    import sys
    default = Path(__file__).resolve().parent.parent / "app" / "database" / "facts.sqlite"
    facts = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    con = sqlite3.connect(facts)
    ok, r = verify_all(con)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    print("VERIFY_DEMO_COVERAGE:", "PASS" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)
