"""MA-004C-03 数据聚合与残差计算。

从 app/研究数据/日期级记录.csv 做加权累计聚合（复用原研究 metrics_from_dates
的加权累计思想），计算研究指标（E/N/提交率/失分率/缺交率）、拟合“预测考试
正确率”线性模型并计算残差与残差百分位。样本门槛与并列排名方法全部从
research_config.json 读取，不硬编码。完全共线输入报错“模型不可估计”（FI-07）。
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from research_common import RESEARCH_DATA, fmt, load_config


class ModelNotEstimable(ValueError):
    """模型不可估计（完全共线、有效样本不足或矩阵不可逆）。"""


PRED_MAP = {
    "作业正确率N": "N",
    "作业提交率": "提交率",
    "作业缺交率": "缺交率",
    "作业失分率": "失分率",
}

NUM_COLS = ["批次数", "小题数", "正确数", "加权得分和", "加权满分和",
            "应交小题数", "实交小题数", "已记录正确数", "已记录错误数"]


def _num(v) -> float | None:
    if v == "" or v is None:
        return None
    return float(v)


def read_date_records(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            for c in NUM_COLS:
                r[c] = _num(r[c])
            rows.append(r)
    return rows


def read_students(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def compute_indicators(students: list[dict], records: list[dict]) -> list[dict]:
    """按学生聚合指标。E=加权考试正确率；N=已记录作业正确率；
    提交率=Σ实交/Σ应交；失分率=已记录作业中错误比例；缺交率=1−提交率。"""
    acc: dict[str, dict] = {}
    for st in students:
        acc[st["学生id"]] = {
            "学生id": st["学生id"], "模拟班级": st["模拟班级"], "虚构去向分类": st["虚构去向分类"],
            "es": 0.0, "ew": 0.0, "考试批次数": 0,
            "ns": 0.0, "nn": 0.0, "已记录正确": 0.0, "已记录错误": 0.0, "已记录": 0.0,
            "应交": 0.0, "实交": 0.0, "实交批次数": 0,
        }
    for r in records:
        a = acc[r["学生id"]]
        if r["记录类别"] == "考试":
            a["考试批次数"] += int(r["批次数"])
            a["es"] += float(r["加权得分和"])
            a["ew"] += float(r["加权满分和"])
        else:
            due = float(r["应交小题数"])
            sub = float(r["实交小题数"])
            a["应交"] += due
            a["实交"] += sub
            a["已记录正确"] += float(r["已记录正确数"])
            a["已记录错误"] += float(r["已记录错误数"])
            a["已记录"] += float(r["已记录正确数"]) + float(r["已记录错误数"])
            if sub > 0:
                a["实交批次数"] += 1
    out = []
    for st in students:
        a = acc[st["学生id"]]
        e = a["es"] / a["ew"] if a["ew"] > 0 else None
        n = a["已记录正确"] / a["已记录"] if a["已记录"] > 0 else None
        subr = a["实交"] / a["应交"] if a["应交"] > 0 else None
        loss = a["已记录错误"] / a["已记录"] if a["已记录"] > 0 else None
        missing = (1.0 - subr) if subr is not None else None
        out.append({
            "学生id": st["学生id"], "模拟班级": st["模拟班级"],
            "虚构去向分类": st["虚构去向分类"],
            "E": e, "N": n, "提交率": subr, "失分率": loss, "缺交率": missing,
            "考试批次数": a["考试批次数"], "加权满分和": a["ew"],
            "应交": a["应交"], "实交": a["实交"], "实交批次数": a["实交批次数"],
            "已记录": a["已记录"], "已记录正确": a["已记录正确"], "已记录错误": a["已记录错误"],
        })
    return out


def apply_threshold(indicators: list[dict], cfg: dict | None = None) -> tuple[list[dict], list[dict]]:
    """样本门槛过滤；返回 (有效, 被排除)。门槛从配置读取，不硬编码。"""
    cfg = cfg or load_config()
    t = cfg["样本门槛"]
    keep, drop = [], []
    for a in indicators:
        reasons = []
        if a["考试批次数"] < t["最少考试批次数"]:
            reasons.append(f"考试批次数 {a['考试批次数']} < {t['最少考试批次数']}")
        if a["加权满分和"] < t["最少考试加权满分和"]:
            reasons.append(f"加权满分和 {fmt(a['加权满分和'])} < {t['最少考试加权满分和']}")
        if a["应交"] < t["最少作业应交小题数"]:
            reasons.append(f"作业应交 {fmt(a['应交'])} < {t['最少作业应交小题数']}")
        if a["实交"] < t["最少作业实交小题数"]:
            reasons.append(f"作业实交 {fmt(a['实交'])} < {t['最少作业实交小题数']}")
        if a["实交批次数"] < t["最少实交作业批次数"]:
            reasons.append(f"实交批次数 {fmt(a['实交批次数'])} < {t['最少实交作业批次数']}")
        (keep if not reasons else drop).append({**a, "排除原因": "；".join(reasons)})
    return keep, drop


def fit_residuals(valid: list[dict], cfg: dict | None = None,
                  extra_predictors: list[str] | None = None) -> dict:
    """拟合 预测E = β0 + Σβ·预测变量；返回残差与残差百分位。

    extra_predictors 用于敏感性分析等（如加入班级虚拟变量需先扩列）。
    完全共线（矩阵秩 < 列数）→ ModelNotEstimable("模型不可估计：...")。
    """
    cfg = cfg or load_config()
    spec = cfg["残差模型"]
    pred_names = list(spec["预测变量"]) if extra_predictors is None else list(extra_predictors)
    min_n = spec["最小有效样本数"]
    if len(valid) < min_n:
        raise ModelNotEstimable(
            f"模型不可估计：有效样本数 {len(valid)} < 最小有效样本数 {min_n}")
    df = pd.DataFrame(valid)
    y = df["E"].astype(float).to_numpy()
    X = np.column_stack([np.ones(len(df))] + [df[PRED_MAP[p]].astype(float).to_numpy() for p in pred_names])
    if np.linalg.matrix_rank(X) < X.shape[1]:
        raise ModelNotEstimable(
            "模型不可估计：预测变量矩阵完全共线（矩阵秩 < 参数个数），无法唯一估计系数")
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ beta
    resid = y - pred
    method = cfg["并列排名方法"]["残差百分位"]
    pct = pd.Series(resid).rank(pct=True, method=method).to_numpy() * 100.0
    rank_method = cfg["并列排名方法"]["残差百分位"]
    out = []
    for i, a in enumerate(valid):
        out.append({**a, "预测E": float(pred[i]), "残差": float(resid[i]),
                    "残差百分位": float(pct[i])})
    return {
        "样本": out,
        "有效样本数": len(valid),
        "预测变量": pred_names,
        "系数": [float(b) for b in beta],
        "残差均方根": float(np.sqrt(np.mean(resid ** 2))),
        "并列排名方法": rank_method,
    }


def compute_study(students: list[dict], records: list[dict], cfg: dict | None = None) -> dict:
    """一次性完成：指标 → 门槛 → 残差。"""
    cfg = cfg or load_config()
    ind = compute_indicators(students, records)
    valid, dropped = apply_threshold(ind, cfg)
    fit = fit_residuals(valid, cfg)
    return {"指标": ind, "有效": fit, "被排除": dropped, "配置": cfg}


def main() -> None:
    cfg = load_config()
    students = read_students(RESEARCH_DATA / "研究学生64.csv")
    records = read_date_records(RESEARCH_DATA / "日期级记录.csv")
    study = compute_study(students, records, cfg)
    fit = study["有效"]
    print(f"研究聚合完成：总对象 {len(students)}，有效样本 {fit['有效样本数']}，"
          f"被排除 {len(study['被排除'])}（{', '.join(d['学生id'] + ': ' + d['排除原因'] for d in study['被排除'])}）")
    print(f"残差模型 E ~ " + " + ".join(fit["预测变量"]) + f"，RMSE={fmt(fit['残差均方根'], 4)}")
    print(f"并列排名方法（残差百分位）：{fit['并列排名方法']}（rank pct method）")


if __name__ == "__main__":
    main()
