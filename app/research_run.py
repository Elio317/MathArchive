"""研究流水线总控：生成 → 聚合 → 回归 → 高级统计 → 矩阵/图表 → 报告 → 发布激活。

用法：
  py -3 -X utf8 research_run.py            # 完整流程并安全激活
  py -3 -X utf8 research_run.py --no-activate --base <dir>   # 测试：不激活，输出到 <dir>
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from research_advanced import (class_permutation, date_bootstrap, run_all,
                               weight_sensitivity)
from research_common import (APP, DISCLAIMER, RESEARCH_OUT, json_bytes, json_dumps,
                             load_config, sha256_file)
from research_data_gen import generate
from research_matrix import (build_matrix_data, matrix_html, matrix_png_boundary,
                             matrix_png_distribution)
from research_publish import publish
from research_report import build_report
from research_regression import (ols_hc3, regression_table, run_clustered,
                                 run_fixed_effects)
from research_stats import (compute_study, read_date_records, read_students)


def _round_floats(obj, digits: int = 8):
    if isinstance(obj, float):
        return round(obj, digits)
    if isinstance(obj, np.floating):
        return round(float(obj), digits)
    if isinstance(obj, dict):
        return {k: _round_floats(v, digits) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round_floats(v, digits) for v in obj]
    return obj


def _indicator_summary(ind: list[dict]) -> dict:
    df = pd.DataFrame(ind)
    return {
        "对象数": int(len(df)),
        "E均值": float(df["E"].mean()), "E标准差": float(df["E"].std(ddof=1)),
        "N均值": float(df["N"].mean()), "N标准差": float(df["N"].std(ddof=1)),
        "提交率均值": float(df["提交率"].mean()),
        "失分率均值": float(df["失分率"].mean()),
        "缺交率均值": float(df["缺交率"].mean()),
    }


def _write_summary_csv(study: dict, path: Path) -> None:
    cols = ["学生id", "模拟班级", "虚构去向分类", "E", "N", "提交率", "失分率", "缺交率",
            "预测E", "残差", "残差百分位", "样本状态", "排除原因"]
    rows = []
    for s in study["有效"]["样本"]:
        rows.append([s["学生id"], s["模拟班级"], s["虚构去向分类"], s["E"], s["N"],
                     s["提交率"], s["失分率"], s["缺交率"], s["预测E"], s["残差"],
                     s["残差百分位"], "有效", ""])
    for s in study["被排除"]:
        rows.append([s["学生id"], s["模拟班级"], s["虚构去向分类"], s["E"], s["N"],
                     s["提交率"], s["失分率"], s["缺交率"], None, None, None,
                     "被排除", s["排除原因"]])
    rows.sort(key=lambda r: r[0])
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)


def means_confidence_png(study: dict, cfg: dict, path: Path) -> None:
    """均值置信图：E / N / 提交率 / 残差百分位 按班级均值 ± t 置信区间。"""
    from research_charts import Axes, new_canvas, save_png
    from scipy import stats
    df = pd.DataFrame(study["有效"]["样本"])
    classes = sorted(df["模拟班级"].unique().tolist())
    measures = [("E", "E（加权考试正确率）", 0.0, 1.0),
                ("N", "N（已记录作业正确率）", 0.0, 1.0),
                ("提交率", "作业提交率", 0.0, 1.0),
                ("残差百分位", "残差百分位", 0.0, 100.0)]
    img, draw = new_canvas(1000, 560)
    panels = [(80 + i * 215, 60, 270 + i * 215, 420) for i in range(4)]
    colors = {"模拟一班": (214, 39, 40), "模拟二班": (44, 160, 44),
              "模拟三班": (31, 119, 180), "模拟四班": (255, 127, 14)}
    for (col, title, lo, hi), rect in zip(measures, panels):
        ax = Axes(draw, rect, (0, len(classes) + 1), (lo, hi), ylabel="", title=title)
        for i, c in enumerate(classes, 1):
            v = df.loc[df["模拟班级"] == c, col].astype(float).to_numpy()
            m, s, n = v.mean(), v.std(ddof=1), len(v)
            tcrit = stats.t.ppf(0.975, n - 1)
            err = tcrit * s / np.sqrt(n)
            ax.errorbar([i], [m], [err], color=colors[c], width=3)
            ax.scatter([i], [m], color=colors[c], r=5)
            from research_charts import load_font
            draw.text((rect[0] + 8, ax.sy(float(m)) - 20), c, fill=colors[c],
                      font=load_font(12))
        xt = list(range(1, len(classes) + 1))
        for i in xt:
            draw.text((ax.sx(float(i)) - 4, rect[3] + 6), str(i), fill=(90, 90, 90),
                      font=load_font(12))
    draw.text((500, 24), "各模拟班级指标均值与 95% 置信区间（模拟数据）", fill=(40, 40, 40),
              font=load_font(18), anchor="mm")
    draw.text((80, 500), "误差棒 = 班级内均值 ± t(0.975, n−1)·s/√n 置信区间；仅用于展示统计方法。",
              fill=(100, 100, 100), font=load_font(13))
    save_png(img, path)


def run_pipeline(seed: int | None = None, base: Path | None = None, ts: str | None = None,
                 activate: bool = True, on_bootstrap_tick=None) -> dict:
    """完整流程。返回 {版本信息, 文件, 结果}。base 仅用于测试（默认 研究成果）。"""
    cfg = load_config()
    seed = int(cfg["seed"] if seed is None else seed)
    out = Path(base) if base is not None else RESEARCH_OUT
    out.mkdir(parents=True, exist_ok=True)
    if ts is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 1) 生成模拟研究数据（写入 研究数据/，与题库隔离）
    counts = generate(seed=seed, config=cfg)

    # 2) 聚合与残差
    from research_common import RESEARCH_DATA
    students = read_students(RESEARCH_DATA / "研究学生64.csv")
    records = read_date_records(RESEARCH_DATA / "日期级记录.csv")
    with open(RESEARCH_DATA / "考试应答.csv", encoding="utf-8-sig", newline="") as f:
        answers = list(csv.DictReader(f))
    study = compute_study(students, records, cfg)
    fit = study["有效"]
    df = pd.DataFrame(fit["样本"])

    # 3) 回归：主模型 HC3 + 班级固定效应 + 聚类稳健
    pred_names = list(cfg["残差模型"]["预测变量"])
    from research_stats import PRED_MAP
    X = np.column_stack([np.ones(len(df))] + [df[PRED_MAP[p]].astype(float).to_numpy() for p in pred_names])
    y = df["E"].astype(float).to_numpy()
    main_res = ols_hc3(y, X, cfg["回归"]["置信水平"])
    main_table = regression_table(main_res, ["截距"] + pred_names,
                                  per10=cfg["回归"]["每10pp解释"], label="主模型（OLS + HC3）")
    fe_res, fe_names = run_fixed_effects(df, "E", [PRED_MAP[p] for p in pred_names],
                                         "模拟班级", cfg["回归"]["置信水平"])
    fe_table = regression_table(fe_res, fe_names, per10=False, label="班级固定效应")
    clu = run_clustered(df, "E", [PRED_MAP[p] for p in pred_names], "模拟班级",
                        cfg["回归"]["置信水平"])

    # 4) 高级统计
    adv = run_all(study, cfg)
    print("[research] bootstrap 进行中…", file=sys.stderr)
    bs = date_bootstrap(records, students, cfg,
                        on_tick=lambda b: print(f"[research] bootstrap {b}/{cfg['bootstrap']['总次数']}", file=sys.stderr)
                        if on_bootstrap_tick is None else on_bootstrap_tick(b))
    sens = weight_sensitivity(records, answers, students, cfg)
    perm = class_permutation(df, "模拟班级", "残差百分位",
                             int(cfg["班级置换检验"]["次数"]), int(cfg["班级置换检验"]["随机种子偏移"]))

    # 5) 矩阵与图表
    mat = build_matrix_data(df, cfg)
    tmp = out / ".build_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    chart_means = tmp / "均值置信图.png"
    chart_dist = tmp / "分布边界图.png"
    chart_bound = tmp / "分类边界图.png"
    html_matrix = tmp / "二维矩阵交互.html"
    html_report = tmp / "研究报告.html"
    results_json = tmp / "研究结果.json"
    summary_csv = tmp / "研究指标汇总.csv"
    means_confidence_png(study, cfg, chart_means)
    matrix_png_distribution(mat, chart_dist)
    matrix_png_boundary(mat, chart_bound)
    html_matrix.write_text(matrix_html(mat), encoding="utf-8")

    results = {
        "免责声明": DISCLAIMER,
        "配置声明": "公开版演示配置，不声称与原学校研究一致；研究数据全部为独立生成的模拟数据。",
        "种子": seed,
        "生成规模": counts,
        "指标汇总": _indicator_summary(study["指标"]),
        "有效样本数": fit["有效样本数"],
        "残差模型": {"预测变量": fit["预测变量"], "系数": fit["系数"],
                     "残差均方根": fit["残差均方根"],
                     "并列排名方法": fit["并列排名方法"],
                     "有效样本数": fit["有效样本数"]},
        "回归": main_table,
        "固定效应回归": fe_table,
        "聚类稳健": clu,
        "高级统计": adv,
        "bootstrap": bs,
        "权重敏感性": sens,
        "班级置换": perm,
        "矩阵": {"点数": mat["点数"], "分箱总数": mat["分箱总数"],
                 "x范围": mat["x范围"], "y范围": mat["y范围"],
                 "分箱计数": mat["分箱计数"], "kde跳过": mat["kde跳过"],
                 "椭圆数": len(mat["椭圆"])},
        "被排除": study["被排除"],
        "样本": [{"学生id": s["学生id"], "模拟班级": s["模拟班级"], "E": s["E"], "N": s["N"],
                 "提交率": s["提交率"], "失分率": s["失分率"], "缺交率": s["缺交率"],
                 "预测E": s["预测E"], "残差": s["残差"], "残差百分位": s["残差百分位"]}
                for s in fit["样本"]],
    }
    results_bytes = json_bytes(_round_floats(results))
    results_json.write_bytes(results_bytes)
    _write_summary_csv(study, summary_csv)
    html_report.write_text(build_report(results, cfg), encoding="utf-8")

    files = {
        "均值置信图.png": chart_means,
        "分布边界图.png": chart_dist,
        "分类边界图.png": chart_bound,
        "二维矩阵交互.html": html_matrix,
        "研究报告.html": html_report,
        "研究结果.json": results_json,
        "研究指标汇总.csv": summary_csv,
    }

    pub = None
    if activate:
        pub = publish(files, seed, results_bytes, ts)
        for rel in files:
            files[rel] = Path(pub["目录"]) / rel
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    return {
        "seed": seed, "配置": cfg, "生成规模": counts, "研究": study,
        "结果": results, "results_bytes": results_bytes,
        "文件": {k: str(v) for k, v in files.items()},
        "发布": pub, "矩阵": mat,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="研究模块完整流水线")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--base", default=None, help="覆盖输出根目录（测试用，默认 研究成果）")
    ap.add_argument("--no-activate", action="store_true", help="只构建不发布激活（测试用）")
    ap.add_argument("--ts", default=None, help="版本时间戳（测试用）")
    args = ap.parse_args()
    base = Path(args.base) if args.base else None
    r = run_pipeline(seed=args.seed, base=base, ts=args.ts, activate=not args.no_activate)
    print("研究流水线完成。")
    if r["发布"]:
        print("激活版本:", r["发布"]["版本"])
    for k, v in r["文件"].items():
        print(f"  {k}: {v}  sha256={sha256_file(Path(v))[:16]}…")


if __name__ == "__main__":
    main()
