"""MA-004C-05 高级统计。

- Pearson 一致性分析（正名；不得误叫 spearman）
- Spearman 秩相关（scipy.stats.spearmanr）
- 偏 Spearman（修正控制矩阵自由度：df = n − 2 − 控制变量数）
- 配对 t 检验（E vs N）
- Wilcoxon 符号秩检验（处理全零差值边界）
- BH-FDR 多重比较校正（手写，不依赖 statsmodels）
- 日期级 Bootstrap（分层按日期重采样；输出有效次数、总次数、
  有效重采样中 Top20 频率、全部重采样中 Top20 频率）
- 考试权重敏感性（配置化权重；敏感性分析用 {0.9,1.0,1.1} 系数）
- 班级置换检验（说明置换假设）

绝不人为固定结果、绝不删除不显著样本。
"""
from __future__ import annotations

from collections import Counter
from typing import Callable

import numpy as np
import pandas as pd
from scipy import stats

from research_common import fmt, load_config


def pearson_ci(r: float, n: int, conf_level: float = 0.95) -> tuple[float, float]:
    """Pearson r 的 Fisher z 变换置信区间。"""
    z = np.arctanh(r)
    alpha = 1.0 - conf_level
    zcrit = stats.norm.ppf(1.0 - alpha / 2.0)
    se = 1.0 / np.sqrt(n - 3)
    return float(np.tanh(z - zcrit * se)), float(np.tanh(z + zcrit * se))


def pearson_consistency(x, y) -> dict:
    r, p = stats.pearsonr(x, y)
    lo, hi = pearson_ci(r, len(x))
    return {"方法": "Pearson 一致性分析（相关系数）", "r": float(r), "p值": float(p),
            "置信区间": [fmt(lo), fmt(hi)], "n": int(len(x))}


def spearman_corr(x, y) -> dict:
    rho, p = stats.spearmanr(x, y)
    return {"方法": "Spearman 秩相关", "rho": float(rho), "p值": float(p), "n": int(len(x))}


def partial_spearman(y, x, controls: list[np.ndarray]) -> dict:
    """偏 Spearman：对各变量秩化后残差化控制变量，再 spearmanr；
    df 修正为 n − 2 − 控制变量数。"""
    n = len(y)
    ry = stats.rankdata(y)
    rx = stats.rankdata(x)
    C = np.column_stack([np.ones(n)] + [stats.rankdata(c) for c in controls])
    for name, vec in [("y", ry), ("x", rx)]:
        beta, *_ = np.linalg.lstsq(C, vec, rcond=None)
        if name == "y":
            ry = vec - C @ beta
        else:
            rx = vec - C @ beta
    rho, p = stats.spearmanr(ry, rx)
    df_corrected = n - 2 - len(controls)
    if df_corrected < 1:
        return {"方法": "偏 Spearman", "rho": float(rho), "p值": None, "n": n,
                "控制变量数": len(controls), "自由度修正": "不足，无法检验"}
    tstat = rho * np.sqrt(df_corrected / max(1.0 - rho ** 2, 1e-12))
    p = 2.0 * (1.0 - stats.t.cdf(abs(tstat), df_corrected))
    return {"方法": "偏 Spearman（控制变量残差化）", "rho": float(rho), "p值": float(p),
            "n": n, "控制变量数": len(controls),
            "自由度修正": f"df = n − 2 − 控制变量数 = {df_corrected}"}


def paired_t(x, y) -> dict:
    d = np.asarray(x) - np.asarray(y)
    t, p = stats.ttest_rel(x, y)
    return {"方法": "配对 t 检验（E − N）", "差值均值": fmt(float(np.mean(d))),
            "差值标准差": fmt(float(np.std(d, ddof=1))),
            "t值": fmt(float(t)), "p值": float(p), "n": int(len(d))}


def wilcoxon_test(x, y) -> dict:
    d = np.asarray(x) - np.asarray(y)
    nz = d[d != 0]
    if len(nz) == 0:
        return {"方法": "Wilcoxon 符号秩检验（E − N）", "说明": "差值全部为零，检验无信息，不报告 p 值",
                "n": int(len(d)), "非零差值数": 0, "统计量": None, "p值": None}
    w, p = stats.wilcoxon(d, zero_method="wilcox")
    return {"方法": "Wilcoxon 符号秩检验（E − N）", "说明": f"零差值 {len(d) - len(nz)} 个已按标准约定处理",
            "n": int(len(d)), "非零差值数": int(len(nz)), "统计量": float(w), "p值": float(p)}


def bh_fdr(pvals: list[tuple[str, float]], alpha: float = 0.05) -> dict:
    """BH-FDR：按 p 升序，阈值 alpha·i/m，取最后一个显著位置。"""
    items = sorted([(p, nm) for nm, p in pvals if p is not None], key=lambda t: t[0])
    m = len(items)
    k = 0
    for i, (p, _) in enumerate(items, 1):
        if p <= alpha * i / m:
            k = i
    thresh = alpha * k / m if k > 0 else 0.0
    sig = {nm for p, nm in items[:k]}
    return {"alpha": alpha, "检验总数": m, "显著数": k,
            "判定": {nm: ("显著" if nm in sig else "不显著") for p, nm in items},
            "最后显著p阈值": fmt(thresh, 10)}


def _rebuild(records: list[dict], students: list[dict], cfg: dict):
    """由（可能被重采样的）日期级记录重建指标并拟合残差（避免循环导入）。"""
    from research_stats import compute_study  # noqa: PLC0415
    study = compute_study(students, records, cfg)
    df = pd.DataFrame(study["有效"]["样本"])
    return study, df


def date_bootstrap(records: list[dict], students: list[dict], cfg: dict | None = None,
                   top_k: int | None = None, seed: int | None = None,
                   on_tick: Callable[[int], None] | None = None) -> dict:
    """日期级 Bootstrap：按记录类别分层、以学生×日期为单元重采样。

    输出：总次数、有效次数、有效重采样中 Top20 频率、全部重采样中 Top20 频率。
    """
    cfg = cfg or load_config()
    bs = cfg["bootstrap"]
    B = int(bs["总次数"])
    top_k = int(bs["top_k"]) if top_k is None else top_k
    seed = int(bs["随机种子偏移"]) if seed is None else seed
    rng = np.random.default_rng(seed)

    units = {}          # (类别, 学生id, 日期) → [记录行]
    for r in records:
        units.setdefault((r["记录类别"], r["学生id"], r["日期"]), []).append(r)
    exam_units = [u for u in units if u[0] == "考试"]
    hw_units = [u for u in units if u[0] == "作业"]

    counter_ok: Counter = Counter()
    counter_all: Counter = Counter()
    n_ok = 0
    for b in range(B):
        sample = []
        for key in rng.choice(np.arange(len(exam_units)), size=len(exam_units), replace=True):
            sample.extend(units[exam_units[int(key)]])
        for key in rng.choice(np.arange(len(hw_units)), size=len(hw_units), replace=True):
            sample.extend(units[hw_units[int(key)]])
        try:
            study, df = _rebuild(sample, students, cfg)
            fit = study["有效"]
            n_ok += 1
            top = df.sort_values("残差百分位", ascending=False).head(top_k)
            counter_ok.update(top["学生id"].tolist())
            counter_all.update(top["学生id"].tolist())
        except Exception:  # noqa: BLE001 —— 重采样下样本门槛可能无法满足，记为无效重采样
            pass
        if on_tick is not None and (b + 1) % 50 == 0:
            on_tick(b + 1)

    def freq(counter: Counter, denominator: int | None = None) -> list[dict]:
        total = sum(counter.values()) if denominator is None else denominator
        return [{"学生id": sid, "频次": cnt, "频率": fmt(cnt / total, 6) if total else None}
                for sid, cnt in counter.most_common(top_k)]

    return {"总次数": B, "有效次数": n_ok, "无效次数": B - n_ok,
            "分层键": list(bs["分层键"]), "重采样单位": bs["重采样单位"],
            "TopK": top_k,
            "有效重采样Top频率": freq(counter_ok),
            "全部重采样Top频率": freq(counter_all, denominator=B),
            "说明": "“有效重采样”=满足样本门槛且模型可估计的重采样；"
                    "“全部重采样”频率以总次数为分母（无效重采样不产生 Top 排名）。"}


def weight_sensitivity(records: list[dict], answers: list[dict], students: list[dict],
                       cfg: dict | None = None, factors: list[float] | None = None) -> dict:
    """考试权重敏感性：仅对“压轴题”权重乘以 {0.9,1.0,1.1}（全类别同乘不改变
    加权正确率，故作用对象限定为压轴题）。用考试应答重算加权得分 → 重拟合 →
    与基准比较残差百分位排序（Spearman 相关 + Top20 重合）。"""
    cfg = cfg or load_config()
    factors = [float(x) for x in cfg["权重敏感性"]["系数"]] if factors is None else factors
    target = cfg["权重敏感性"]["作用对象"]
    weights = {k: float(v) for k, v in cfg["考试类别及权重"].items()}
    # 按 (学生id,日期) 重算加权得分和/满分和
    wsum: dict[tuple, float] = {}
    wmax: dict[tuple, float] = {}
    types: dict[tuple, set] = {}
    for a in answers:
        key = (a["学生id"], a["日期"])
        w = weights[a["题型"]]
        wsum[key] = wsum.get(key, 0.0) + float(a["得分"]) * w
        wmax[key] = wmax.get(key, 0.0) + float(a["满分"]) * w
        types.setdefault(key, set()).add(a["题型"])
    # 仅“作用对象”类别的权重改变；全类别同乘无敏感性含义
    change = [t for t in weights if t == target]
    if not change:
        raise ValueError(f"权重敏感性作用对象“{target}”不在考试类别及权重中")

    from research_stats import compute_study  # noqa: PLC0415
    base = compute_study(students, records, cfg)
    base_df = pd.DataFrame(base["有效"]["样本"])
    out = []
    for f in factors:
        mod = []
        for r in records:
            if r["记录类别"] == "考试":
                key = (r["学生id"], r["日期"])
                es = ew = 0.0
                for a in answers:
                    if (a["学生id"], a["日期"]) == key:
                        w = weights[a["题型"]] * (f if a["题型"] == target else 1.0)
                        es += float(a["得分"]) * w
                        ew += float(a["满分"]) * w
                r = {**r, "加权得分和": es, "加权满分和": ew}
            mod.append(r)
        study = compute_study(students, mod, cfg)
        df = pd.DataFrame(study["有效"]["样本"])
        rho, _ = stats.spearmanr(base_df["残差百分位"], df["残差百分位"])
        top = df.sort_values("残差百分位", ascending=False).head(20)
        overlap = len(set(top["学生id"]) & set(base_df.sort_values("残差百分位", ascending=False).head(20)["学生id"]))
        out.append({"权重系数": f, "作用对象": target,
                    "E均值": fmt(float(df["E"].mean())),
                    "残差百分位Spearman相关": fmt(float(rho), 4),
                    "Top20重合数": int(overlap)})
    return {"说明": f"仅对“{target}”类别的权重乘以系数（全类别同乘不改变加权正确率，不具敏感性含义）。",
            "基准E均值": fmt(float(base_df["E"].mean())), "行": out}


def class_permutation(df: pd.DataFrame, class_col: str, value_col: str,
                      n_perm: int, seed: int) -> dict:
    """班级置换检验：原假设=残差百分位与班级标签无关；统计量=组间 F。

    置换假设：样本内观测交换性——在“班级无真实差异”的原假设下，
    对象指标与班级标签的关联可通过对标签随机置换产生参考分布。
    """
    labels = df[class_col].to_numpy()
    vals = df[value_col].to_numpy()
    groups = np.unique(labels)
    group_idx = [np.where(labels == g)[0] for g in groups]

    def fstat(v: np.ndarray) -> float:
        grand = v.mean()
        ssb = sum(len(idx) * (v[idx].mean() - grand) ** 2 for idx in group_idx)
        ssw = sum(((v[idx] - v[idx].mean()) ** 2).sum() for idx in group_idx)
        k = len(groups)
        n = len(v)
        return float((ssb / (k - 1)) / (ssw / max(n - k, 1))) if ssw > 0 else float("nan")

    obs = fstat(vals)
    rng = np.random.default_rng(seed)
    dist = []
    for _ in range(n_perm):
        perm = vals[rng.permutation(len(vals))]
        dist.append(fstat(perm))
    dist = np.asarray(dist)
    p = float((np.sum(dist >= obs) + 1.0) / (n_perm + 1.0))
    return {"置换次数": n_perm, "种子": seed, "观察F统计量": fmt(obs, 6),
            "置换分布均值": fmt(float(dist.mean()), 6), "置换p值": fmt(p, 10),
            "置换假设": "原假设下对象指标与班级标签无关；对班级标签进行随机置换，"
                        "统计量超过观察值的比例（+1 平滑）即置换 p 值。",
            "班级均值": {str(g): fmt(float(vals[labels == g].mean())) for g in sorted(groups)}}


def run_all(study: dict, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config()
    df = pd.DataFrame(study["有效"]["样本"])
    e, n = df["E"].to_numpy(), df["N"].to_numpy()
    sub, loss = df["提交率"].to_numpy(), df["失分率"].to_numpy()
    pe = pearson_consistency(e, n)
    sp = spearman_corr(e, n)
    ps = partial_spearman(e, n, [sub, loss])
    pt = paired_t(e, n)
    wx = wilcoxon_test(e, n)
    fdr_inputs = [
        ("Pearson", pe["p值"]), ("Spearman", sp["p值"]), ("偏Spearman", ps["p值"]),
        ("配对t", pt["p值"]), ("Wilcoxon", wx["p值"]),
    ]
    fdr = bh_fdr(fdr_inputs)
    return {"pearson": pe, "spearman": sp, "partial_spearman": ps,
            "paired_t": pt, "wilcoxon": wx, "bh_fdr": fdr,
            "说明": "所有检验均在有效研究样本上进行；不显著的结果如实报告，不删除任何样本。"}


def main() -> None:
    rng = np.random.default_rng(42)
    x = rng.normal(0.6, 0.1, 120)
    y = 0.3 + 0.4 * x + rng.normal(0, 0.05, 120)
    print(pearson_consistency(x, y))
    print(spearman_corr(x, y))
    print(partial_spearman(y, x, [rng.normal(0, 1, 120)]))
    print(wilcoxon_test(x, x))
    print("advanced smoke OK")


if __name__ == "__main__":
    main()
