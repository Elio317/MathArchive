"""MA-004C-06 二维矩阵与研究交互页。

横轴=残差百分位，纵轴=作业提交率（百分数）；点=有效样本；颜色=虚构分组；
点击=显示该对象指标；5×5 分箱=实际落入区间人数；KDE 边界、均值置信椭圆、
边际密度保留。

四项边界修正：
① KDE 样本过少或协方差奇异 → 跳过该分组并注明原因；
② KDE 纵轴范围按实际指标范围（禁止 50–100 硬编码）；
③ χ²=5.991 椭圆标注为“近似均值置信区域”，不宣称 95% 个体保证；
④ KDE 等值线不得称为“预测个人升学结果的确定性分类边界”。

JSON 注入 HTML 时使用 safe_embed_json 转义，前端仅用 textContent 渲染。
"""
from __future__ import annotations

import html
import math
from pathlib import Path

import numpy as np
import pandas as pd

from research_charts import (Axes, contour_lines, gaussian_kernel_1d, gaussian_kernel_2d,
                             load_font, new_canvas, save_png)
from research_common import (DISCLAIMER, ELLIPSE_LABEL, INDICATOR_DEFS, KDE_LABEL,
                             fmt, json_dumps, load_config, safe_embed_json)

CLASS_COLORS = {"模拟一班": "#d62728", "模拟二班": "#2ca02c", "模拟三班": "#1f77b4", "模拟四班": "#ff7f0e"}
ELLIPSE_RADIUS = 5.991
KDE_LEVELS = [0.25, 0.5, 0.75]


def _bandwidth(x: np.ndarray) -> float:
    """Silverman 规则（对 IQR 为 0 时回退到标准差）。"""
    n = len(x)
    iqr = float(np.percentile(x, 75) - np.percentile(x, 25))
    s = float(np.std(x, ddof=1))
    sigma = iqr / 1.34 if iqr > 0 else (s if s > 0 else 0.1)
    return 0.9 * sigma * n ** (-1 / 5)


def build_matrix_data(df: pd.DataFrame, cfg: dict | None = None) -> dict:
    """由有效样本 DataFrame（含 E/N/提交率/残差百分位/模拟班级/虚构去向分类）构造矩阵数据。"""
    cfg = cfg or load_config()
    mc = cfg["矩阵"]
    n_bins = int(mc["分箱数"])
    x = df["残差百分位"].astype(float).to_numpy()
    y = (df["提交率"].astype(float) * 100.0).to_numpy()

    # 纵轴范围：按实际指标范围（禁止 50–100 硬编码）
    ymin = float(np.floor(y.min() * 100) / 100)
    ymax = float(np.ceil(y.max() * 100) / 100)
    if ymin == ymax:
        ymin -= 1.0
        ymax += 1.0

    # 5×5 分箱：x 用 [0,20)..[80,100]（百分位固定区间）；y 按实际范围等宽
    x_edges = np.linspace(0.0, 100.0, n_bins + 1)
    y_edges = np.linspace(ymin, ymax, n_bins + 1)
    bin_counts = []
    for i in range(n_bins):
        row = []
        for j in range(n_bins):
            xlo, xhi = x_edges[i], x_edges[i + 1]
            ylo, yhi = y_edges[j], y_edges[j + 1]
            mask = (x >= xlo) & (x < xhi if xhi < 100.0 else x <= xhi) & \
                   (y >= ylo) & (y < yhi if j < n_bins - 1 else y <= yhi)
            row.append(int(mask.sum()))
        bin_counts.append(row)

    # KDE（分组 + 全体）：样本过少或协方差奇异 → 跳过分组并注明原因
    kde_grid_n = int(mc["KDE网格"])
    gx = np.linspace(0.0, 100.0, kde_grid_n)
    gy = np.linspace(ymin, ymax, kde_grid_n)
    bw_scale = float(mc["KDE带宽缩放"])
    min_n = int(mc["KDE最少样本数"])
    kde = {}
    skipped = []
    for label in ["全体"] + sorted(df["模拟班级"].unique().tolist()):
        sub = df if label == "全体" else df[df["模拟班级"] == label]
        xs = sub["残差百分位"].astype(float).to_numpy()
        ys = (sub["提交率"].astype(float) * 100.0).to_numpy()
        if len(sub) < min_n:
            skipped.append({"分组": label, "原因": f"样本数 {len(sub)} < KDE最少样本数 {min_n}，跳过该分组 KDE"})
            continue
        bw = _bandwidth(np.concatenate([xs, ys])) * bw_scale
        cov = np.cov(xs, ys)
        if not np.all(np.isfinite(cov)) or np.linalg.matrix_rank(cov) < 2 or np.linalg.cond(cov) > 1e12:
            skipped.append({"分组": label, "原因": "协方差矩阵奇异或条件数过大，跳过该分组 KDE"})
            continue
        z = gaussian_kernel_2d(xs, ys, gx, gy, bw)
        levels = []
        for q in KDE_LEVELS:
            lvl = float(np.quantile(z[z > 0] if (z > 0).any() else z, q))
            levels.append({"分位数": q, "水平": lvl,
                           "折线": [{"x": [p[0] for p in line], "y": [p[1] for p in line]}
                                    for line in contour_lines(z, gx, gy, lvl)]})
        kde[label] = {"样本数": int(len(sub)), "带宽": fmt(bw, 6), "等值线": levels}

    # 均值置信椭圆（每班）：cov/n，半径 χ²(2,0.95)=5.991
    ellipses = []
    for cls in sorted(df["模拟班级"].unique().tolist()):
        sub = df[df["模拟班级"] == cls]
        xs = sub["残差百分位"].astype(float).to_numpy()
        ys = (sub["提交率"].astype(float) * 100.0).to_numpy()
        cov = np.cov(xs, ys) / len(sub)
        w, v = np.linalg.eigh(cov)
        w = np.clip(w, 1e-12, None)
        t = np.linspace(0.0, 2.0 * np.pi, 200)
        pts = (np.array([xs.mean(), ys.mean()])[:, None]
               + np.sqrt(ELLIPSE_RADIUS) * (v @ np.diag(np.sqrt(w)) @ np.vstack([np.cos(t), np.sin(t)])))
        ellipses.append({"分组": cls, "x": [float(p) for p in pts[0]], "y": [float(p) for p in pts[1]]})

    # 边际密度（1D KDE；失败回退直方图并注明）
    def marginal(vec: np.ndarray, grid: np.ndarray) -> dict:
        bw = _bandwidth(vec)
        dens = gaussian_kernel_1d(vec, grid, bw)
        if not np.all(np.isfinite(dens)):
            hist, _ = np.histogram(vec, bins=40, range=(grid[0], grid[-1]))
            return {"方式": "直方图回退（KDE 数值异常）",
                    "x": [float(v) for v in (grid[:-1] + grid[1:]) / 2],
                    "y": [float(h) for h in hist]}
        return {"方式": "KDE", "x": [float(v) for v in grid], "y": [float(v) for v in dens]}

    mx_grid = np.linspace(0.0, 100.0, 120)
    my_grid = np.linspace(ymin, ymax, 120)

    points = [{
        "学生id": r["学生id"], "模拟班级": r["模拟班级"],
        "虚构去向分类": r["虚构去向分类"],
        "x": float(r["残差百分位"]), "y": float(r["提交率"] * 100.0),
        "E": float(r["E"]), "N": float(r["N"]),
        "提交率": float(r["提交率"]), "失分率": float(r["失分率"]),
        "缺交率": float(r["缺交率"]), "残差": float(r["残差"]),
    } for _, r in df.iterrows()]

    return {
        "点数": int(len(df)),
        "x范围": [0.0, 100.0], "y范围": [ymin, ymax],
        "x轴": "残差百分位", "y轴": "作业提交率（%）",
        "颜色": {k: v for k, v in CLASS_COLORS.items()},
        "点": points,
        "分箱数": n_bins,
        "x分箱边界": [float(v) for v in x_edges],
        "y分箱边界": [float(v) for v in y_edges],
        "分箱计数": bin_counts,
        "分箱总数": int(sum(map(sum, bin_counts))),
        "kde": kde,
        "kde跳过": skipped,
        "kde标签": KDE_LABEL,
        "椭圆": ellipses,
        "椭圆标签": ELLIPSE_LABEL,
        "椭圆半径": ELLIPSE_RADIUS,
        "边际x": marginal(x, mx_grid),
        "边际y": marginal(y, my_grid),
        "免责声明": DISCLAIMER,
        "指标定义": INDICATOR_DEFS,
        "有效样本数": int(len(df)),
    }


def matrix_html(data: dict) -> str:
    """自包含交互页；数据经 safe_embed_json 注入，前端仅用 textContent。"""
    payload = safe_embed_json(json_dumps(data))
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>二维矩阵 · 统计研究中心（公开演示版）</title>
<style>
  body {{ font-family: "Microsoft YaHei", sans-serif; margin: 24px; color: #222; }}
  .disclaimer {{ background: #fff7e6; border: 1px solid #ffd591; padding: 10px 14px;
                 font-size: 13px; margin-bottom: 14px; }}
  .legend {{ display: flex; gap: 16px; margin: 8px 0; font-size: 13px; }}
  .legend span {{ display: inline-block; width: 12px; height: 12px; margin-right: 4px; }}
  #main {{ display: flex; gap: 16px; align-items: flex-start; }}
  canvas {{ border: 1px solid #ccc; }}
  #info {{ width: 300px; font-size: 13px; border: 1px solid #ddd; padding: 10px; background: #fafafa; }}
  #info table {{ border-collapse: collapse; width: 100%; }}
  #info td, #info th {{ border: 1px solid #ddd; padding: 3px 6px; text-align: right; }}
  #info th {{ background: #f0f0f0; }}
  h2 {{ font-size: 15px; margin: 14px 0 4px; }}
  .note {{ color: #666; font-size: 12px; margin-top: 8px; }}
</style>
</head>
<body>
<h1>二维矩阵 · 统计研究中心（公开演示版）</h1>
<div class="disclaimer" id="disc"></div>
<h2>点 = 模拟研究对象（有效样本）；点击任一点查看该对象指标</h2>
<div class="legend" id="legend"></div>
<div id="main">
  <canvas id="cv" width="860" height="660"></canvas>
  <div id="info"><i>点击矩阵中的点查看对象指标。</i></div>
</div>
<div class="note" id="notes"></div>
<script id="matrix-data" type="application/json">{payload}</script>
<script>
(function () {{
  "use strict";
  var D = JSON.parse(document.getElementById("matrix-data").textContent);
  function el(id) {{ return document.getElementById(id); }}
  el("disc").textContent = D.免责声明;
  var legend = el("legend");
  Object.keys(D.颜色).forEach(function (c) {{
    var s = document.createElement("span");
    s.style.background = D.颜色[c];
    var t = document.createElement("span");
    t.textContent = c;
    var w = document.createElement("span");
    w.appendChild(s); w.appendChild(t);
    legend.appendChild(w);
  }});
  var notes = el("notes");
  notes.appendChild(document.createTextNode("椭圆：" + D.椭圆标签 + " ｜ KDE：" + D.kde标签));
  D.kde跳过.forEach(function (s) {{
    var p = document.createElement("div");
    p.textContent = "KDE 跳过：" + s.分组 + " —— " + s.原因;
    notes.appendChild(p);
  }});
  if (D.指标定义) {{
    var p = document.createElement("div");
    p.textContent = "指标定义：" + D.指标定义;
    notes.appendChild(p);
  }}

  var cv = el("cv"), ctx = cv.getContext("2d");
  var P = {{ L: 64, R: 700, T: 30, B: 560 }};   // 绘图区
  var xr = D.x范围, yr = D.y范围;
  function sx(v) {{ return P.L + (v - xr[0]) / (xr[1] - xr[0]) * (P.R - P.L); }}
  function sy(v) {{ return P.B - (v - yr[0]) / (yr[1] - yr[0]) * (P.B - P.T); }}
  function plotPoly(xs, ys, color, width) {{
    ctx.strokeStyle = color; ctx.lineWidth = width || 1.5; ctx.beginPath();
    for (var i = 0; i < xs.length; i++) {{
      var px = sx(xs[i]), py = sy(ys[i]);
      if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }}
    ctx.stroke();
  }}

  // 分箱网格与计数
  var bx = D.x分箱边界, by = D.y分箱边界;
  ctx.font = "11px sans-serif"; ctx.fillStyle = "#888"; ctx.strokeStyle = "#ddd";
  for (var i = 0; i < bx.length; i++) {{
    ctx.beginPath(); ctx.moveTo(sx(bx[i]), P.T); ctx.lineTo(sx(bx[i]), P.B); ctx.stroke();
    if (i < bx.length - 1) ctx.fillText("" + D.分箱计数[0][i], sx(bx[i]) + 3, P.B + 12);
  }}
  for (var j = 0; j < by.length; j++) {{
    ctx.beginPath(); ctx.moveTo(P.L, sy(by[j])); ctx.lineTo(P.R, sy(by[j])); ctx.stroke();
  }}
  for (var i = 0; i < D.分箱数; i++) for (var j = 0; j < D.分箱数; j++) {{
    var xc = sx((bx[i] + bx[i + 1]) / 2), yc = sy((by[j] + by[j + 1]) / 2);
    ctx.fillStyle = "#999"; ctx.fillText("" + D.分箱计数[j][i], xc - 4, yc + 4);
  }}

  // KDE 等值线（密度示意，非分类边界）
  Object.keys(D.kde).forEach(function (g) {{
    var k = D.kde[g];
    k.等值线.forEach(function (lv) {{
      lv.折线.forEach(function (line) {{
        plotPoly(line.x, line.y, "#8888cc", g === "全体" ? 1.2 : 0.8);
      }});
    }});
  }});

  // 均值置信椭圆
  D.椭圆.forEach(function (e) {{
    plotPoly(e.x, e.y, D.颜色[e.分组] || "#333", 1.8);
  }});

  // 边际密度（右缘/上缘）
  var mr = D.边际x, mt = D.边际y;
  ctx.save(); ctx.globalAlpha = 0.5; ctx.fillStyle = "#66aacc";
  var mx = mr.y.map(function (v) {{ return Math.max.apply(null, mr.y) ? v / Math.max.apply(null, mr.y) : 0; }});
  for (var i2 = 0; i2 < mr.x.length; i2++) {{
    var px2 = sx(mr.x[i2]), h = mx[i2] * 46;
    ctx.fillRect(px2 - 1, P.B - h, 2, h);
  }}
  var my = mt.y.map(function (v) {{ return Math.max.apply(null, mt.y) ? v / Math.max.apply(null, mt.y) : 0; }});
  for (var j2 = 0; j2 < mt.x.length; j2++) {{
    var py2 = sy(mt.x[j2]), w = my[j2] * 46;
    ctx.fillRect(P.L - w, py2 - 1, w, 2);
  }}
  ctx.restore();

  // 散点（点击）
  var hit = [];
  D.点.forEach(function (pt) {{
    var px = sx(pt.x), py = sy(pt.y);
    ctx.fillStyle = D.颜色[pt.模拟班级] || "#333";
    ctx.beginPath(); ctx.arc(px, py, 4, 0, 6.2832); ctx.fill();
    hit.push({{ px: px, py: py, pt: pt }});
  }});

  // 轴标签
  ctx.fillStyle = "#333"; ctx.font = "13px sans-serif";
  ctx.fillText(D.x轴, (P.L + P.R) / 2 - 40, cv.height - 8);
  ctx.save(); ctx.translate(14, (P.T + P.B) / 2 + 40); ctx.rotate(-Math.PI / 2);
  ctx.fillText(D.y轴, 0, 0); ctx.restore();
  for (var t = 0; t <= 5; t++) {{
    var v = xr[0] + (xr[1] - xr[0]) * t / 5;
    ctx.fillText(String(Math.round(v)), sx(v) - 8, P.B + 26);
  }}
  for (var t2 = 0; t2 <= 5; t2++) {{
    var v2 = yr[0] + (yr[1] - yr[0]) * t2 / 5;
    ctx.fillText(String(Math.round(v2 * 10) / 10), P.L - 40, sy(v2) + 4);
  }}

  cv.addEventListener("click", function (ev) {{
    var r = cv.getBoundingClientRect();
    var mx2 = ev.clientX - r.left, my2 = ev.clientY - r.top;
    var best = null, bd = 1e9;
    hit.forEach(function (h) {{
      var d = (h.px - mx2) * (h.px - mx2) + (h.py - my2) * (h.py - my2);
      if (d < bd) {{ bd = d; best = h; }}
    }});
    var info = el("info");
    if (!best || bd > 200) {{ info.textContent = "点击矩阵中的点查看对象指标。"; return; }}
    var pt = best.pt;
    var rows = [["学生", pt.学生id], ["班级", pt.模拟班级], ["去向", pt.虚构去向分类],
                ["残差百分位", pt.x.toFixed(2)], ["提交率(%)", pt.y.toFixed(2)],
                ["E(加权考试正确率)", pt.E.toFixed(4)], ["N(已记录作业正确率)", pt.N.toFixed(4)],
                ["失分率", pt.失分率.toFixed(4)], ["缺交率", pt.缺交率.toFixed(4)],
                ["残差", pt.残差.toFixed(4)]];
    info.textContent = "";
    var tb = document.createElement("table");
    rows.forEach(function (rr) {{
      var tr = document.createElement("tr");
      var th = document.createElement("th"); th.textContent = rr[0];
      var td = document.createElement("td"); td.textContent = rr[1];
      tr.appendChild(th); tr.appendChild(td); tb.appendChild(tr);
    }});
    info.appendChild(tb);
    var note = document.createElement("div");
    note.className = "note";
    note.textContent = "本页数据均为独立生成的模拟数据；点击信息仅用于展示统计方法。";
    info.appendChild(note);
  }});
}})();
</script>
</body>
</html>
"""


def matrix_png_distribution(data: dict, path: Path) -> None:
    """分布边界图：散点 + 分箱 + KDE 等值线 + 均值置信椭圆。"""
    img, draw = new_canvas(1000, 760)
    ax = Axes(draw, (90, 40, 830, 660), tuple(data["x范围"]), tuple(data["y范围"]),
              xlabel="残差百分位", ylabel="作业提交率（%）",
              title="二维矩阵：残差百分位 × 作业提交率（分布与 KDE 边界）")
    for j in range(1, data["分箱数"]):
        v = data["y分箱边界"][j]
        draw.line([90, ax.sy(v), 830, ax.sy(v)], fill=(235, 235, 235))
    for i in range(1, data["分箱数"]):
        v = data["x分箱边界"][i]
        draw.line([ax.sx(v), 40, ax.sx(v), 660], fill=(235, 235, 235))
    for i in range(data["分箱数"]):
        for j in range(data["分箱数"]):
            ax.text((data["x分箱边界"][i] + data["x分箱边界"][i + 1]) / 2,
                    (data["y分箱边界"][j] + data["y分箱边界"][j + 1]) / 2,
                    str(data["分箱计数"][j][i]), color=(160, 160, 160))
    for g, k in data["kde"].items():
        for lv in k["等值线"]:
            for line in lv["折线"]:
                ax.polyline(line["x"], line["y"],
                            color=(136, 136, 204) if g != "全体" else (90, 90, 160),
                            width=2 if g == "全体" else 1)
    for e in data["椭圆"]:
        ax.polyline(e["x"], e["y"], color=(60, 60, 60), width=2)
    for cls in sorted(data["颜色"]):
        sub = [p for p in data["点"] if p["模拟班级"] == cls]
        if not sub:
            continue
        ax.scatter([p["x"] for p in sub], [p["y"] for p in sub],
                   color=tuple(int(data["颜色"][cls][i + 1:i + 3], 16) for i in (0, 2, 4)), r=4)
    small = load_font(13)
    draw.text((90, 668), data["椭圆标签"], fill=(80, 80, 80), font=small)
    draw.text((90, 688), data["kde标签"], fill=(80, 80, 80), font=small)
    for n, s in enumerate(data["kde跳过"]):
        draw.text((90, 708 + n * 17), f"KDE 跳过：{s['分组']} —— {s['原因']}", fill=(150, 60, 60), font=small)
    save_png(img, path)


def matrix_png_boundary(data: dict, path: Path) -> None:
    """分类边界图：QDA 决策区域（协方差奇异时回退正则化 LDA，注明“等效分类边界”）。"""
    from research_common import json_dumps  # noqa: PLC0415
    classes = sorted(data["颜色"])
    pts = {c: [] for c in classes}
    for p in data["点"]:
        pts[p["模拟班级"]].append((p["x"], p["y"]))
    use_qda = True
    mus, covs, invs, dets, priors = {}, {}, {}, {}, {}
    pooled = np.zeros((2, 2))
    n_total = 0
    for c in classes:
        arr = np.asarray(pts[c])
        mus[c] = arr.mean(axis=0)
        cov = np.cov(arr.T)
        covs[c] = cov
        n_total += len(arr)
        pooled += cov * (len(arr) - 1)
    pooled = pooled / max(n_total - len(classes), 1)
    pooled_reg = pooled + np.eye(2) * 1e-4
    lam = 1e-6
    for c in classes:
        cov = covs[c]
        if len(pts[c]) < 3 or np.linalg.matrix_rank(cov) < 2 or np.linalg.cond(cov) > 1e10:
            use_qda = False
            cov = pooled_reg
        invs[c] = np.linalg.inv(cov + np.eye(2) * lam)
        dets[c] = np.linalg.det(cov + np.eye(2) * lam)
        priors[c] = len(pts[c]) / max(n_total, 1)
    gx = np.linspace(data["x范围"][0], data["x范围"][1], 220)
    gy = np.linspace(data["y范围"][0], data["y范围"][1], 220)
    img, draw = new_canvas(1000, 760)
    ax = Axes(draw, (90, 40, 830, 660), tuple(data["x范围"]), tuple(data["y范围"]),
              xlabel="残差百分位", ylabel="作业提交率（%）",
              title="分类边界图（QDA）" if use_qda else "分类边界图（等效：正则化 LDA）")
    rgb = {c: tuple(int(data["颜色"][c][i + 1:i + 3], 16) for i in (0, 2, 4)) for c in classes}
    for j in range(len(gy) - 1):
        for i in range(len(gx) - 1):
            xc, yc = (gx[i] + gx[i + 1]) / 2, (gy[j] + gy[j + 1]) / 2
            v = np.array([xc, yc])
            best_c, best_s = None, -np.inf
            for c in classes:
                d = v - mus[c]
                s = -0.5 * d @ invs[c] @ d - 0.5 * math.log(dets[c]) + math.log(priors[c])
                if s > best_s:
                    best_s, best_c = s, c
            color = rgb[best_c]
            color = tuple(int(round(255 * 0.25 + 0.75 * cc)) for cc in color)
            draw.rectangle([ax.sx(gx[i]), ax.sy(gy[j + 1]), ax.sx(gx[i + 1]), ax.sy(gy[j])],
                           fill=color)
    for c in classes:
        sub = [p for p in data["点"] if p["模拟班级"] == c]
        ax.scatter([p["x"] for p in sub], [p["y"] for p in sub], color=rgb[c], r=4)
    small = load_font(13)
    mode = "QDA（二次判别分析）" if use_qda else "等效分类边界：个别分组协方差奇异，已回退正则化 LDA"
    draw.text((90, 668), f"分类方法：{mode}。分类边界仅用于演示统计方法，不代表任何真实教育群体。", fill=(80, 80, 80), font=small)
    draw.text((90, 688), data["kde标签"], fill=(80, 80, 80), font=small)
    save_png(img, path)
