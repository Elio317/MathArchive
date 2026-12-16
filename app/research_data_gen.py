"""MA-004C-01 模拟研究数据生成器（公开版演示用，全部虚构）。

输出到 app/研究数据/（与题库 app/database/ 完全隔离）：
- 研究学生64.csv   64 名虚构研究对象（RS-001..RS-064，4 个模拟班级 × 16 人，虚构去向分类）
- 日期级记录.csv   2304 条（每对象 36 条：12 次考试 + 24 次作业）
- 考试应答.csv     15360 条（768 批次 × 20 小题）
- 作业应答.csv     ≤30720 条（1536 批次 × ≤20 小题；“应交/实交”分开记录，
                   缺交小题以“状态=缺交”列出，得分/满分留空）
- research.sqlite  上述四个表的镜像

确定性：固定随机种子（research_config.json.seed，默认 20261216），
同种子重跑输出逐字节一致（列宽/格式/行序全部固定）。
"""
from __future__ import annotations

import csv
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import numpy as np

from research_common import APP, RESEARCH_DATA, load_config

CLASSES = ["模拟一班", "模拟二班", "模拟三班", "模拟四班"]
TRACKS = ["虚构去向·研习", "虚构去向·实践", "虚构去向·综合", "虚构去向·自主"]

CLASS_E_OFF = {"模拟一班": 0.10, "模拟二班": -0.05, "模拟三班": 0.22, "模拟四班": -0.12}
CLASS_N_OFF = {"模拟一班": 0.08, "模拟二班": -0.04, "模拟三班": 0.14, "模拟四班": -0.10}
CLASS_SUB = {"模拟一班": 0.93, "模拟二班": 0.96, "模拟三班": 0.86, "模拟四班": 0.90}

EXAM_COLS = ["学生id", "批次id", "日期", "题型", "题号", "得分", "满分"]
HW_COLS = ["学生id", "批次id", "日期", "题号", "状态", "得分", "满分", "是否正确"]
DATE_COLS = ["学生id", "日期", "记录类别", "批次数", "小题数", "正确数",
             "加权得分和", "加权满分和", "应交小题数", "实交小题数", "已记录正确数", "已记录错误数"]
STUDENT_COLS = ["学生id", "模拟班级", "虚构去向分类", "考试批次数", "作业批次数", "日期记录数", "备注"]


def sigmoid(x) -> float:
    return 1.0 / (1.0 + float(np.exp(-x)))


def _s(x) -> str:
    """确定性数值转字符串（固定格式，保证同种子逐字节一致）。"""
    if x is None or x == "":
        return ""
    if isinstance(x, float):
        return format(x, ".10g")
    return str(x)


def _num(v, cast: Callable):
    """CSV 空串 → sqlite NULL。"""
    return None if v == "" else cast(v)


def _calendar(cfg: dict) -> tuple[list[date], list[date]]:
    n_exam = int(cfg["生成"]["每对象考试批次数"])
    n_hw = int(cfg["生成"]["每对象作业批次数"])
    exam = [date(2026, 3, 2) + timedelta(days=14 * i) for i in range(n_exam)]
    hw = [date(2025, 9, 1) + timedelta(days=4 * i) for i in range(n_hw)]
    return exam, hw


def _exam_items(cfg: dict, weights: dict, a_e: float, k: int, rng) -> list[list]:
    """一次考试批次：20 小题（题型构成固定 8/7/5），返回应答行。"""
    comp = cfg["生成"]["考试题型构成"]
    pattern: list[str] = []
    for t, cnt in comp.items():
        pattern.extend([t] * int(cnt))
    assert len(pattern) == int(cfg["生成"]["每批次考试小题数"]), "考试题型构成与每批次小题数不符"
    rows = []
    wsum = 0.0
    wmax = 0.0
    correct = 0
    for i, t in enumerate(pattern):
        diff = rng.uniform(-0.35, 0.85)
        p = sigmoid(a_e + 0.10 + 0.30 * k / 11.0 - diff + rng.normal(0.0, 0.12))
        ok = 1 if rng.random() < p else 0
        w = float(weights[t])
        wsum += ok * w
        wmax += 1.0 * w
        correct += ok
        rows.append([t, i + 1, ok])
    return rows, correct, wsum, wmax


def _hw_items(n_due: int, sub_base: float, a_n: float, rng) -> tuple[list[list], int, int, int]:
    """一次作业批次：应交 n_due 小题，逐小题决定 已交/缺交；已交小题判分。"""
    rows = []
    submitted = 0
    n_correct = 0
    n_wrong = 0
    for i in range(1, n_due + 1):
        if sub_base > 0.0 and rng.random() < sub_base:
            diff = rng.uniform(-0.35, 0.70)
            p = sigmoid(a_n + 0.15 - diff + rng.normal(0.0, 0.12))
            ok = 1 if rng.random() < p else 0
            submitted += 1
            if ok:
                n_correct += 1
                rows.append([i, "已交", 1, "对"])
            else:
                n_wrong += 1
                rows.append([i, "已交", 0, "错"])
        else:
            rows.append([i, "缺交", "", ""])
    return rows, submitted, n_correct, n_wrong


def generate(data_dir: Path | None = None, seed: int | None = None, config: dict | None = None) -> dict:
    """生成全部模拟研究数据；返回规模字典（供核对与证据）。"""
    cfg = config if config is not None else load_config()
    seed = int(cfg["seed"] if seed is None else seed)
    out = Path(data_dir) if data_dir is not None else RESEARCH_DATA
    out.mkdir(parents=True, exist_ok=True)

    weights = {k: float(v) for k, v in cfg["考试类别及权重"].items()}
    n_subj = int(cfg["生成"]["对象数"])
    n_exam = int(cfg["生成"]["每对象考试批次数"])
    n_hw = int(cfg["生成"]["每对象作业批次数"])
    n_non_sub = int(cfg["生成"]["作业全缺交对象数"])
    exam_dates, hw_dates = _calendar(cfg)

    # 全部缺交对象：独立 rng 流选择（种子确定 → 选择确定）
    rng_pick = np.random.default_rng(seed + 555)
    non_submitters = {f"RS-{int(i) + 1:03d}"
                      for i in rng_pick.choice(n_subj, size=n_non_sub, replace=False)}
    # 虚构去向分类：种子化排列，4 类 × 16 人
    rng_track = np.random.default_rng(seed + 777)
    perm = rng_track.permutation(n_subj)

    student_rows: list[list] = []
    date_rows: list[list] = []
    exam_rows: list[list] = []
    hw_rows: list[list] = []

    for idx in range(1, n_subj + 1):
        sid = f"RS-{idx:03d}"
        cls = CLASSES[(idx - 1) // int(cfg["生成"]["每班人数"])]
        track = TRACKS[int(perm[idx - 1]) % len(TRACKS)]
        rng = np.random.default_rng(seed + 1000 + idx)
        sub_base = float(CLASS_SUB[cls]) + rng.uniform(-0.03, 0.03)
        sub_base = min(0.99, max(0.55, sub_base))
        if sid in non_submitters:
            sub_base = 0.0
        shared = rng.normal(0.0, 1.0)
        a_e = 0.10 + CLASS_E_OFF[cls] + 0.28 * shared + rng.normal(0.0, 0.30)
        a_n = 0.25 + CLASS_N_OFF[cls] + 0.28 * shared + rng.normal(0.0, 0.26)

        for k, d in enumerate(exam_dates):
            items, correct, wsum, wmax = _exam_items(cfg, weights, a_e, k, rng)
            batch = f"{sid}-E{k + 1:02d}"
            for i, (t, qno, ok) in enumerate(items):
                exam_rows.append([sid, batch, d.isoformat(), t, qno, ok, 1])
            date_rows.append([sid, d.isoformat(), "考试", 1, len(items), correct,
                              _s(wsum), _s(wmax), "", "", "", ""])

        for k, d in enumerate(hw_dates):
            n_due = int(rng.integers(8, int(cfg["生成"]["每批次作业应交小题数上限"]) + 1))
            items, submitted, n_ok, n_wrong = _hw_items(n_due, sub_base, a_n, rng)
            batch = f"{sid}-H{k + 1:02d}"
            for qno, status, score, judge in items:
                hw_rows.append([sid, batch, d.isoformat(), qno, status,
                                _s(score), _s(1 if score != "" else ""), judge])
            date_rows.append([sid, d.isoformat(), "作业", 1, "", "",
                              "", "", n_due, submitted, n_ok, n_wrong])

        note = "模拟缺交对象（全部作业缺交，用于验证提交率/缺交率与样本门槛）" if sid in non_submitters else ""
        student_rows.append([sid, cls, track, n_exam, n_hw, n_exam + n_hw, note])

    # —— 写 CSV（UTF-8 with BOM；行序固定 → 同种子逐字节一致） ——
    def write_csv(name: str, cols: list[str], rows: list[list]):
        with open(out / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)

    write_csv("研究学生64.csv", STUDENT_COLS, student_rows)
    write_csv("日期级记录.csv", DATE_COLS, date_rows)
    write_csv("考试应答.csv", EXAM_COLS, exam_rows)
    write_csv("作业应答.csv", HW_COLS, hw_rows)

    # —— 写 research.sqlite（镜像四表） ——
    db = out / "research.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE 研究学生(学生id TEXT PRIMARY KEY,模拟班级 TEXT,虚构去向分类 TEXT,"
        "考试批次数 INTEGER,作业批次数 INTEGER,日期记录数 INTEGER,备注 TEXT);"
        "CREATE TABLE 日期级记录(学生id TEXT,日期 TEXT,记录类别 TEXT,批次数 INTEGER,小题数 INTEGER,"
        "正确数 INTEGER,加权得分和 REAL,加权满分和 REAL,应交小题数 INTEGER,实交小题数 INTEGER,"
        "已记录正确数 INTEGER,已记录错误数 INTEGER);"
        "CREATE TABLE 考试应答(学生id TEXT,批次id TEXT,日期 TEXT,题型 TEXT,题号 INTEGER,"
        "得分 INTEGER,满分 INTEGER);"
        "CREATE TABLE 作业应答(学生id TEXT,批次id TEXT,日期 TEXT,题号 INTEGER,状态 TEXT,"
        "得分 INTEGER,满分 INTEGER,是否正确 TEXT);"
    )
    con.executemany(
        "INSERT INTO 研究学生 VALUES(?,?,?,?,?,?,?)",
        [(r[0], r[1], r[2], int(r[3]), int(r[4]), int(r[5]), r[6]) for r in student_rows])
    con.executemany(
        "INSERT INTO 日期级记录 VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r[0], r[1], r[2], int(r[3]), _num(r[4], int), _num(r[5], int),
          _num(r[6], float), _num(r[7], float), _num(r[8], int), _num(r[9], int),
          _num(r[10], int), _num(r[11], int)) for r in date_rows])
    con.executemany(
        "INSERT INTO 考试应答 VALUES(?,?,?,?,?,?,?)",
        [(r[0], r[1], r[2], r[3], int(r[4]), int(r[5]), int(r[6])) for r in exam_rows])
    con.executemany(
        "INSERT INTO 作业应答 VALUES(?,?,?,?,?,?,?,?)",
        [(r[0], r[1], r[2], int(r[3]), r[4], _num(r[5], int), _num(r[6], int), r[7]) for r in hw_rows])
    con.commit()
    con.close()

    counts = {
        "对象数": len(student_rows),
        "考试批次数": sum(1 for r in date_rows if r[2] == "考试"),
        "作业批次数": sum(1 for r in date_rows if r[2] == "作业"),
        "日期级记录数": len(date_rows),
        "考试应答小题数": len(exam_rows),
        "作业应答小题数": len(hw_rows),
        "作业实交小题数": sum(1 for r in hw_rows if r[4] == "已交"),
        "作业缺交小题数": sum(1 for r in hw_rows if r[4] == "缺交"),
    }
    expected = {
        "对象数": n_subj,
        "考试批次数": n_subj * n_exam,
        "作业批次数": n_subj * n_hw,
        "日期级记录数": n_subj * (n_exam + n_hw),
        "考试应答小题数": n_subj * n_exam * int(cfg["生成"]["每批次考试小题数"]),
    }
    for key, exp in expected.items():
        if counts[key] != exp:
            raise RuntimeError(f"生成数量不符：{key} 实际 {counts[key]} 期望 {exp}")
    if counts["作业应答小题数"] > 30720:
        raise RuntimeError(f"作业应答小题数超过上限 30720：{counts['作业应答小题数']}")
    return counts


def main() -> None:
    cfg = load_config()
    counts = generate(config=cfg)
    print("MA-004C-01 模拟研究数据生成完成 →", RESEARCH_DATA)
    for k, v in counts.items():
        print(f"  {k}: {v}")
    print("  种子:", cfg["seed"], "（同种子重跑逐字节一致）")


if __name__ == "__main__":
    main()
