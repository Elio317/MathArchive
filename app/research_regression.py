"""MA-004C-04 公共回归计算内核。

OLS + HC3 稳健标准误；输出系数、HC3 标准误、置信区间、p 值；
解释为“每 10 个百分点的关联”（作业失分率/缺交率/考试正确率各 +10pp）。
明确标注：回归结果代表关联，不是因果效应。
班级固定效应通过追加班级虚拟变量实现。
聚类稳健标准误作为独立函数保留；聚类数过少（≤4）时提示“聚类数过少、推断可靠性有限”
且不作为主要结论（primary=False）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from research_common import CLUSTER_WARNING, REGRESSION_NOTE, fmt, load_config


class _OlsResult:
    def __init__(self, beta, se, tstat, pval, cil, ciu, vcov, nobs, npar, df_resid,
                 resid, y, X, fstat=None, fstat_p=None):
        self.beta = beta
        self.se = se
        self.tstat = tstat
        self.pval = pval
        self.cil = cil
        self.ciu = ciu
        self.vcov = vcov
        self.nobs = nobs
        self.npar = npar
        self.df_resid = df_resid
        self.resid = resid
        self.y = y
        self.X = X
        self.fstat = fstat
        self.fstat_p = fstat_p


def ols_hc3(y: np.ndarray, X: np.ndarray, conf_level: float = 0.95,
            cluster: np.ndarray | None = None) -> _OlsResult:
    """OLS + HC3 稳健标准误（cluster 非空时用聚类稳健协方差，小样本校正）。"""
    y = np.asarray(y, dtype=float).ravel()
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    n, k = X.shape
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("模型不可估计：设计矩阵完全共线")
    q, r = np.linalg.qr(X)
    beta = np.linalg.solve(r, q.T @ y)
    resid = y - X @ beta
    df_resid = n - k
    inv_xx = np.linalg.inv(X.T @ X)
    if cluster is None:
        h = np.einsum("ij,jk,ik->i", X, inv_xx, X)
        h = np.clip(h, 0.0, 1.0 - 1e-12)
        meat = (X * (resid / (1.0 - h))[:, None] ** 2).T @ X
        vcov = inv_xx @ meat @ inv_xx
    else:
        groups = np.unique(cluster)
        g = len(groups)
        u = X * resid[:, None]
        meat = np.zeros((k, k))
        for grp in groups:
            sg = u[cluster == grp].sum(axis=0)
            meat += np.outer(sg, sg)
        vcov = inv_xx @ meat @ inv_xx
        if g <= 4:
            # 小样本校正：G/(G-1) * (n-1)/(n-k)
            vcov = vcov * (g / max(g - 1, 1)) * ((n - 1) / df_resid)
        else:
            vcov = vcov * (g / max(g - 1, 1))
    se = np.sqrt(np.clip(np.diag(vcov), 0.0, None))
    tstat = beta / se
    pval = 2.0 * (1.0 - stats.t.cdf(np.abs(tstat), df_resid))
    alpha = 1.0 - conf_level
    tcrit = stats.t.ppf(1.0 - alpha / 2.0, df_resid)
    cil = beta - tcrit * se
    ciu = beta + tcrit * se
    fstat = fstat_p = None
    if k > 1:
        rmat = np.eye(k)
        rmat = rmat[1:, :]
        rb = rmat @ beta
        rv = rmat @ vcov @ rmat.T
        fstat = float((rb @ np.linalg.inv(rv) @ rb) / (k - 1))
        fstat_p = float(1.0 - stats.f.cdf(fstat, k - 1, df_resid))
    return _OlsResult(beta, se, tstat, pval, cil, ciu, vcov, n, k, df_resid,
                      resid, y, X, fstat, fstat_p)


def per10pp(beta: float) -> float:
    """系数按“每 10 个百分点的关联”重新表述（比例型自变量 ×0.10）。"""
    return beta * 0.10


def dummies(series, drop_first: bool = True) -> tuple[np.ndarray, list[str]]:
    """类别 → 虚拟变量矩阵（drop_first=True 时 k−1 列）。"""
    cats = pd.Categorical(series).categories.tolist()
    base = np.asarray(pd.get_dummies(pd.Categorical(series, categories=cats)), dtype=float)
    if drop_first:
        base = base[:, 1:]
        cats = cats[1:]
    return base, cats


def regression_table(res: _OlsResult, names: list[str], per10: bool = True,
                     label: str = "") -> dict:
    rows = []
    for i, nm in enumerate(names):
        rows.append({
            "项": nm,
            "系数": fmt(res.beta[i]),
            "HC3标准误": fmt(res.se[i]),
            "t值": fmt(res.tstat[i]),
            "p值": fmt(res.pval[i], 10),
            "置信下限": fmt(res.cil[i]),
            "置信上限": fmt(res.ciu[i]),
            "每10pp关联": fmt(per10pp(res.beta[i])) if (per10 and i > 0) else None,
        })
    return {
        "标签": label,
        "说明": REGRESSION_NOTE + ("每 10 个百分点解释适用于比例型自变量。" if per10 else ""),
        "n": res.nobs,
        "k": res.npar,
        "df": res.df_resid,
        "F统计量": fmt(res.fstat, 6) if res.fstat is not None else None,
        "F检验p值": fmt(res.fstat_p, 10) if res.fstat_p is not None else None,
        "行": rows,
    }


def run_fixed_effects(df: pd.DataFrame, ycol: str, xcols: list[str],
                      class_col: str, conf_level: float = 0.95) -> tuple[_OlsResult, list[str]]:
    """班级固定效应：追加班级虚拟变量（drop_first）后做 OLS+HC3。"""
    names = ["截距"] + list(xcols)
    X = np.column_stack([np.ones(len(df))] + [df[c].astype(float).to_numpy() for c in xcols])
    D, dn = dummies(df[class_col], drop_first=True)
    X = np.column_stack([X, D])
    names += [f"班级FE:{nm}" for nm in dn]
    res = ols_hc3(df[ycol].to_numpy(), X, conf_level)
    return res, names


def run_clustered(df: pd.DataFrame, ycol: str, xcols: list[str],
                  cluster_col: str, conf_level: float = 0.95) -> dict:
    """聚类稳健标准误（独立函数保留）。聚类数 ≤ 4 → 警示、primary=False。"""
    names = ["截距"] + list(xcols)
    X = np.column_stack([np.ones(len(df))] + [df[c].astype(float).to_numpy() for c in xcols])
    res = ols_hc3(df[ycol].to_numpy(), X, conf_level, cluster=df[cluster_col].to_numpy())
    g = len(np.unique(df[cluster_col].to_numpy()))
    warning = CLUSTER_WARNING if g <= 4 else None
    return {
        "primary": g > 4,
        "聚类变量": cluster_col,
        "聚类数": int(g),
        "警示": warning,
        "表": regression_table(res, names, per10=True, label="聚类稳健"),
    }


def main() -> None:
    rng = np.random.default_rng(20261216)
    n = 300
    x1 = rng.normal(0.6, 0.15, n)
    x2 = rng.normal(0.2, 0.1, n)
    y = 0.3 + 0.6 * x1 - 0.4 * x2 + rng.normal(0, 0.08, n)
    X = np.column_stack([np.ones(n), x1, x2])
    res = ols_hc3(y, X)
    tbl = regression_table(res, ["截距", "作业提交率", "作业失分率"])
    print("OLS+HC3 冒烟通过：")
    for r in tbl["行"]:
        print(" ", r["项"], "coef=", r["系数"], "p=", r["p值"])


if __name__ == "__main__":
    main()
