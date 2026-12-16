"""统计研究中心页面与图表服务（MA-004C-06 / MA-004C-07 前端部分）。

- 研究数据一律读公共路径 app/研究数据/，成果读 app/研究成果/（不再依赖 KJ_* 环境变量）；
- 页面顶部固定显示免责声明原文；指标定义公开；
- 现行版本.json 指针损坏时显示版本异常、不静默回退，允许用户主动选择有效历史版本；
  用户正在查看的研究版本明确标注；
- chart_version(requested) 保留 (folder, manifest, entries, prefix) 四元组契约
  （app/maintenance.py 的 _current_research_label 依赖）。
"""
import hashlib
import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

from app import APP, DATA  # noqa: F401 —— DATA 供旧调用兼容

from research_common import (DISCLAIMER, INDICATOR_DEFS, RESEARCH_DATA, RESEARCH_OUT,
                             safe_embed_json)

VERSION_RE = re.compile(r"\d{8}_\d{6}_[0-9a-f]{8}")

CHART_FILES = {
    "means": "均值置信图.png",
    "distribution": "分布边界图.png",
    "boundary": "分类边界图.png",
    "map": "二维矩阵交互.html",
    "report": "研究报告.html",
    "results": "研究结果.json",
    "summary": "研究指标汇总.csv",
}
CONTENT_TYPES = {
    "map": "text/html;charset=utf-8",
    "report": "text/html;charset=utf-8",
    "results": "application/json;charset=utf-8",
    "summary": "text/csv;charset=utf-8",
}


def _list_versions(base: Path) -> list[Path]:
    runs = base / "重算版本"
    if not runs.is_dir():
        return []
    return sorted((p for p in runs.iterdir()
                   if p.is_dir() and VERSION_RE.fullmatch(p.name)), reverse=True)


def version_state(requested=None, base=None) -> dict:
    """完整版本状态。指针损坏 → anomaly 文本（不静默回退）。"""
    base = Path(base) if base is not None else RESEARCH_OUT
    versions = _list_versions(base)
    current = None
    anomaly = None
    ptr = base / "现行版本.json"
    if ptr.is_file():
        try:
            data = json.loads(ptr.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not data.get("现行版本"):
                anomaly = "现行版本.json 指针损坏：缺少“现行版本”字段。"
            else:
                cur = str(data["现行版本"])
                if not VERSION_RE.fullmatch(cur) or not (base / "重算版本" / cur / "版本.json").is_file():
                    anomaly = f"现行版本.json 指向的版本目录无效（{escape(cur)}）。"
                else:
                    current = cur
        except ValueError as exc:
            anomaly = f"现行版本.json 指针损坏：无法解析（{exc}）。"
        except OSError as exc:
            anomaly = f"现行版本.json 读取失败（{exc}）。"
    else:
        anomaly = "现行版本.json 指针缺失。"

    effective = requested
    note = ""
    if effective and effective not in [v.name for v in versions]:
        note = f"请求的版本“{escape(effective)}”不存在或无效，已忽略该请求。"
        effective = None
    if effective is None:
        if requested is None and current is not None:
            effective = current
        elif versions:
            effective = versions[0].name
            note += "未指定有效版本，展示最新历史版本（仅用于浏览，不改动现行版本指针）。"

    folder = manifest = entries = None
    if effective:
        folder = base / "重算版本" / effective
        mf = folder / "版本.json"
        if mf.is_file():
            try:
                manifest = json.loads(mf.read_text(encoding="utf-8"))
                if manifest.get("version") != effective:
                    anomaly = (anomaly or "") + f"版本 {escape(effective)} 的版本.json 中 version 字段与目录名不符。"
                    manifest = None
                else:
                    entries = manifest.get("outputs") or {}
            except ValueError as exc:
                anomaly = (anomaly or "") + f"版本 {escape(effective)} 的版本.json 无法解析（{exc}）。"
                manifest = None
    return {
        "versions": [v.name for v in versions],
        "current": current,
        "anomaly": anomaly,
        "requested": requested,
        "effective": effective,
        "effective_note": note,
        "folder": folder,
        "manifest": manifest,
        "entries": entries,
    }


def chart_version(requested=None, base=None):
    """旧契约：返回 (folder, manifest, entries, prefix)；无有效版本返回 None。"""
    st = version_state(requested=requested, base=base)
    if st["effective"] and st["folder"] is not None and st["manifest"] is not None:
        return st["folder"], st["manifest"], st["entries"], ""
    return None


def render(params, link):
    o = []
    o.append("<style>.research-disclaimer{background:#fff7e6;border:1px solid #ffd591;"
             "padding:10px 14px;margin:8px 0}.research-warn{background:#fdecea;"
             "border:1px solid #e0a3a0;padding:10px 14px;margin:8px 0;color:#8a2c26}"
             ".research-note{color:#666;font-size:13px}.research-disclaimer,"
             ".research-warn,.research-note{max-width:60rem}details{margin:6px 0}"
             "details summary{cursor:pointer;color:var(--ink-2)}</style>")
    o.append("<h1>统计研究中心（公开演示版）</h1>")
    o.append(f"<div class='research-disclaimer'>{escape(DISCLAIMER)}</div>")
    o.append("<p class='research-note'>公开版演示配置，不声称与原学校研究一致。"
             "研究数据全部为独立生成的模拟数据（app/研究数据/），与题库演示数据完全隔离。</p>")

    # 指标定义（页面公开）
    o.append("<details><summary>研究指标定义</summary><ul>")
    for name, desc in INDICATOR_DEFS:
        o.append(f"<li>{escape(name)}＝{escape(desc)}</li>")
    o.append("</ul><p class='research-note'>注意：本页“作业提交率”＝已记录作业小题数÷应交小题数，"
             "不等于原研究“提交稳定度”指标；原稳定度指标仅作可选保留，本公开版不计算。</p></details>")

    # 研究数据说明
    o.append("<details><summary>研究数据说明（模拟数据）</summary><ul>")
    if RESEARCH_DATA.is_dir():
        for f in sorted(RESEARCH_DATA.glob("*.csv")):
            raw = f.read_bytes()
            o.append(f"<li>{escape(f.name)} · {len(raw)} 字节 · SHA-256 "
                     f"{hashlib.sha256(raw).hexdigest()[:16]}…</li>")
        db = RESEARCH_DATA / "research.sqlite"
        if db.is_file():
            o.append(f"<li>research.sqlite · {db.stat().st_size} 字节</li>")
    else:
        o.append("<li>app/研究数据/ 目录不存在（尚未生成模拟研究数据）。</li>")
    o.append("</ul></details>")

    # 版本状态（指针异常必须显式展示；不静默回退）
    st = version_state(requested=params.get("version"))
    if st["anomaly"]:
        o.append(f"<div class='research-warn'>版本异常：{escape(st['anomaly'])}"
                 " 现行版本指针未改动；请从下方有效历史版本中主动选择。</div>")
    o.append("<h2>研究版本</h2>")
    if st["effective"]:
        if st["effective"] == st["current"]:
            o.append(f"<p><b>您正在查看的研究版本：{escape(st['effective'])}（现行版本）</b></p>")
        else:
            o.append(f"<p><b>您正在查看的研究版本：{escape(st['effective'])}（历史版本）</b>"
                     f"；现行版本为 {escape(st['current'] or '（指针缺失）')}。</p>")
        if st["effective_note"]:
            o.append(f"<p class='research-note'>{escape(st['effective_note'])}</p>")
    else:
        o.append("<p>尚无有效研究版本。请运行 app/research_run.py 生成并激活。</p>")

    # 研究成果入口（当前查看版本内）
    if st["effective"] and st["folder"] is not None:
        ver = st["effective"]
        o.append("<ul>")
        for key, label in [("report", "研究报告.html"), ("map", "二维矩阵交互.html"),
                           ("results", "研究结果.json"), ("summary", "研究指标汇总.csv"),
                           ("means", "均值置信图"), ("distribution", "分布边界图"),
                           ("boundary", "分类边界图")]:
            o.append(f"<li><a href='/research-chart?key={escape(key)}&amp;version={escape(ver)}'>"
                     f"{escape(label)}</a>（版本 {escape(ver)}）</li>")
        o.append("</ul>")
        o.append(f"<details><summary>查看均值置信图（版本 {escape(ver)}）</summary>"
                 f"<img loading='lazy' style='max-width:100%;height:auto' "
                 f"src='/research-chart?key=means&amp;version={escape(ver)}' alt='均值置信图'></details>")
        o.append(f"<details><summary>查看分布边界图（版本 {escape(ver)}）</summary>"
                 f"<img loading='lazy' style='max-width:100%;height:auto' "
                 f"src='/research-chart?key=distribution&amp;version={escape(ver)}' alt='分布边界图'></details>")
        o.append(f"<details><summary>查看分类边界图（版本 {escape(ver)}）</summary>"
                 f"<img loading='lazy' style='max-width:100%;height:auto' "
                 f"src='/research-chart?key=boundary&amp;version={escape(ver)}' alt='分类边界图'></details>")
        o.append(f"<details><summary>二维矩阵交互页（版本 {escape(ver)}）</summary>"
                 f"<iframe title='二维矩阵交互页' style='width:100%;height:760px;border:1px solid #ccc' "
                 f"src='/research-chart?key=map&amp;version={escape(ver)}'></iframe></details>")

    # 有效历史版本列表（用户主动选择）
    if st["versions"]:
        o.append("<details><summary>有效历史版本列表（点击切换查看，不改动现行版本指针）</summary><ul>")
        for v in st["versions"]:
            mark = "（现行版本）" if v == st["current"] else "（历史版本）"
            o.append(f"<li><a href='{escape(link('查看', view='research', version=v))}'>"
                     f"{escape(v)}</a> {mark}</li>")
        o.append("</ul></details>")

    # 历史研究成果（修复前口径的残留证据，仅存在时展示）
    evidence = APP.parent / "evidence" / "研究残留逐件核验.json"
    if evidence.is_file():
        try:
            report = json.loads(evidence.read_text(encoding="utf-8"))
            o.append("<h2>历史研究成果</h2>"
                     "<p>以下文件属于修复前口径。核查时间 " + escape(str(report.get("checked", "未知"))) + "。</p>"
                     "<details><summary>查看逐件版本清单（" + str(len(report.get("files", []))) + "）</summary><ul>")
            for r in report.get("files", []):
                o.append("<li>" + escape(str(r.get("file", ""))) + " · "
                         + escape(str(r.get("comparison", ""))) + "</li>")
            o.append("</ul></details>")
        except (ValueError, OSError):
            pass

    o.append("<p class='research-note'>图表与报告的免责声明与本页一致：全部为独立生成的模拟数据，"
             "仅用于展示统计方法，不代表任何真实教育群体，不能据此判定个人作弊或推断因果关系。</p>")
    return "\n".join(o)


def study_chart(key, requested=None, base=None):
    st = version_state(requested=requested, base=base)
    if key not in CHART_FILES or st["effective"] is None or st["folder"] is None:
        return None
    rel = CHART_FILES[key]
    path = st["folder"] / rel
    if not path.is_file():
        return None
    data = path.read_bytes()
    expected = (st["entries"] or {}).get(rel)
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("研究输出与版本清单不符（sha256 校验失败）")
    ctype = CONTENT_TYPES.get(key, "image/png")
    return data, ctype
