# -*- coding: utf-8 -*-
"""KJ-UI-004 照搬离线页实时数据版：模板字节服务层。

原离线HTML = 骨架 + var DATA = {...}; + 导出运行时（jsPDF/字体/静态题库缓存）。
本模块在字节流上做三件事，其余字节一字不动：
  1) 把 DATA 字面量替换为实时数据库构建的 JSON；
  2) 把页面内导航链接（X.html → /?view=…）与 PDF导出 链接改到应用路由；
  3) 注入：右下角「组卷工作台」浮动入口（带已选计数）+ exportButton 重定向到
     应用实时导出页（/pdf-engine），保证导出用的是实时数据而非页内旧缓存。
"""
import json
import base64
import gzip
import threading
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent

PAGES = {
    "tags": ("标签字典.html", "var DATA = "),
    "source": ("来源索引.html", "var DATA = "),
    "goal": ("教学目标.html", "const DATA = "),
    "lectures": ("讲义索引.html", "var DATA = "),
    "wrong": ("学生错题.html", None),
}
# 离线页相对链接 → 应用路由
LINK_MAP = {
    "标签字典.html": "/?view=tags",
    "来源索引.html": "/?view=source",
    "教学目标.html": "/?view=goal",
    "讲义索引.html": "/?view=lectures",
    "题库检索.html": "/?view=search",
    "学生错题.html": "/?view=learning",
    "PDF导出.html": "/pdf-engine",
}

FLOAT_HTML = (
    '<div id="kj-float" style="position:fixed;right:22px;bottom:22px;z-index:99999;font-family:'
    '"Noto Sans SC",sans-serif"><a href="/?view=paper" style="display:inline-flex;align-items:center;'
    'gap:8px;background:#c63d2a;color:#fff;text-decoration:none;padding:11px 18px;border-radius:24px;'
    'font-size:14px;font-weight:700;box-shadow:0 6px 18px rgba(0,0,0,.28)">组卷工作台'
    '<span id="kj-float-cnt" style="background:#fff;color:#c63d2a;border-radius:14px;padding:1px 9px;'
    'font-size:12px;min-width:22px;text-align:center">0</span></a></div>'
    '<script>(function(){try{var s=JSON.parse(sessionStorage.getItem("kj-question-selection")||"[]");'
    'var n=Array.isArray(s)?s.length:0;var el=document.getElementById("kj-float-cnt");'
    'if(el)el.textContent=n;window.addEventListener("storage",function(){})}catch(e){}})();'
    '/* KJ-UI-005 上下文跳转：Ctrl+点击标签卡 → 实时题库检索该标签 */'
    '(function(){document.addEventListener("click",function(ev){if(!ev.ctrlKey)return;'
    'var el=ev.target.closest(".tcard");if(!el||el.getAttribute("data-i")==null)return;'
    'var i=+el.getAttribute("data-i");var nm=(window.DATA&&DATA.tags&&DATA.tags[i])?'
    '(DATA.tags[i].name||DATA.tags[i].path||"").split("\u00b7").pop():"";'
    'if(nm){window.open("/?view=search&tag="+encodeURIComponent(nm),"_blank")}},true)})();'
    '</script>'
)

# KJ-UI-005 统一导航壳：独立实现的顶栏+模块标签+页脚（不复制离线页源码）。
# 顶部仅负责全局职责；页面自身侧栏继续承担页内目录定位。
CHROME_HEAD = (
    '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
'<title>MathArchive 本地题库</title><link rel="icon" href="data:,">'
    '<style>'
    'html,body{margin:0;padding:0}body{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif}'
    '.kj-top{position:sticky;top:0;z-index:61;display:flex;align-items:center;gap:12px;padding:10px 22px;background:#f7f2e7;color:#22302f;'
    'border-bottom:2px solid #c63d2a}'
    '.kj-brand{display:flex;align-items:center;gap:10px;font-size:16px;font-weight:700;white-space:nowrap}'
    '.kj-seal{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;'
    'border-radius:7px;background:#c63d2a;color:#fff;font-size:14px}'
    '.kj-live{font-size:11px;color:#5d5344;border:1px solid #d3c6ae;background:#efe6d2;border-radius:99px;padding:2px 9px;white-space:nowrap}'
    '.kj-q{flex:1;display:flex;justify-content:center}.kj-q form{display:flex;gap:6px;width:min(560px,100%)}'
    '.kj-q input{flex:1;border:1px solid #d3c6ae;background:#fffdf8;color:#22302f;'
    'border-radius:8px;padding:7px 12px;font-size:13px;outline:none}'
    '.kj-q button{border:0;border-radius:8px;background:var(--gold,#a9772a);color:#fff;font-size:13px;padding:7px 14px;cursor:pointer;font-weight:700}'
    '.kj-paper{display:inline-flex;align-items:center;gap:8px;background:var(--gold,#a9772a);color:#fff;text-decoration:none;'
    'padding:8px 14px;border-radius:9px;font-size:13px;font-weight:700;white-space:nowrap}'
    '.kj-paper .cnt{background:#fff;color:#a9772a;border-radius:12px;padding:0 8px;font-size:12px;min-width:20px;text-align:center}'
    '.kj-tabs{position:sticky;top:57px;z-index:60;display:flex;gap:4px;padding:5px 16px;background:#f7f2e7;border-bottom:1px solid #e3d8c2;overflow-x:auto}'
    '.kj-tabs a{color:#5d5344;text-decoration:none;font-size:13px;padding:7px 13px;background:transparent;'
    'border-radius:9px 9px 0 0;border-bottom:2px solid transparent;white-space:nowrap}'
    '.kj-tabs a:hover{color:#22302f;background:#efe6d2}'
    '.kj-tabs a.on{color:#22302f;background:#f0c988;border-bottom:2px solid #f0c988;font-weight:700}'
    '.side{top:99px !important;height:calc(100vh - 99px) !important}'
    '.kj-foot{display:flex;align-items:center;gap:14px;padding:12px 22px;background:#f7f2e7;color:#5d5344;font-size:12px;'
    'border-top:1px solid #e3d8c2;flex-wrap:wrap}'
    '.kj-foot a{color:#a9772a;text-decoration:none}.kj-foot a:hover{text-decoration:underline}'
    '.kj-foot .sp{flex:1}'
    '/* 用户反馈修复：单元目标头实底卡片；侧栏选中金色高亮（原黑/红太丑） */'
    '.dhead{background:#fffdf6;border:1px solid #d9cebb;border-radius:10px;padding:10px 12px;margin-bottom:8px;cursor:pointer}'
    '.dhead:hover{border-color:#b18442}'
    '.side a:hover{background:rgba(240,201,136,.16);color:#fff}'
    '.side a.active{background:#f0c988 !important;color:#22302f !important;font-weight:600}'
    '.side a.active small{color:#5b5345 !important}'
    '/* K 级目标卡头部同样实底，避免透明可点区 */'
    '.khead{background:#f7f2e6;border:1px solid #e5d9c3;border-radius:8px;padding:6px 10px;margin-bottom:4px}'
    '</style>'
    '<header class="kj-top">'
'<span class="kj-brand"><span class="kj-seal">题</span><span>MathArchive · 本地题库</span></span>'
    '<span class="kj-live">实时数据库</span>'
    '<span class="kj-q"><form action="/" method="get"><input type="hidden" name="view" value="search">'
    '<input type="text" name="key" placeholder="输入题号、关键词或数学题干…" autocomplete="off">'
    '<button type="submit">搜索</button></form></span>'
    '<a class="kj-paper" href="/?view=paper">组卷工作台<span class="cnt" id="kj-paper-cnt">0</span></a>'
    '</header>'
    '<nav class="kj-tabs" id="kj-tabs">'
    '<a href="/?view=home">首页</a><a href="/?view=search">题库检索</a>'
    '<a href="/?view=tags">标签字典</a><a href="/?view=source">来源索引</a>'
    '<a href="/?view=goal">教学目标</a><a href="/?view=lectures">讲义索引</a>'
    '<a href="/?view=learning">学习档案</a><a href="/?view=research">统计研究</a>'
    '</nav>'
    '<div class="kj-body">'
)
CHROME_FOOT = (
    '</div>'
    '<footer class="kj-foot">'
    '<span>实时数据库 · 数据版本 <b class="kj-ver">—</b>（<span class="kj-sha">—</span>）</span>'
    '<a href="/?view=health">数据健康</a>'
    '<a href="/open-offline?view={view}" class="kj-off">打开独立网页 ↗</a>'
    '<span class="sp"></span>'
    '<span>独立网页可离线双击使用；本页数据来自实时数据库</span>'
    '<span>{hint}</span>'
    '</footer>'
    '<script>(function(){try{var s=JSON.parse(sessionStorage.getItem("kj-question-selection")||"[]");'
    'var n=Array.isArray(s)?s.length:0;var el=document.getElementById("kj-paper-cnt");'
    'if(el)el.textContent=n;'
    'var t=document.getElementById("kj-tabs");if(t){var p=new URLSearchParams(location.search).get("view");'
    'var as=t.querySelectorAll("a");for(var i=0;i<as.length;i++){as[i].className=((as[i].getAttribute("href").indexOf("view="+p)>=0)&&p)?"on":""}}'
    '}catch(e){}})();'
    '(function(){var KV="{view}";'
    '/* 侧栏选中态：点击高亮（金色），替换原黑色/红色选中 */'
    'document.addEventListener("click",function(ev){var a=ev.target.closest?ev.target.closest(".side a"):null;'
    'if(!a)return;var grp=a.parentElement;if(!grp)return;'
    'Array.prototype.forEach.call(grp.querySelectorAll("a"),function(x){x.classList.remove("active")});'
    'a.classList.add("active");},true);'
    '})();</script>'
)
# 各页自身重复标题的隐藏选择器（保留页内目录侧栏与统计头）
HIDE_SELECTORS = {
    "tags": ".side .brand{display:none}",
    "source": ".side .brand{display:none}",
    "goal": ".side .brand{display:none}",
    "lectures": ".side .brand{display:none}",
    "wrong": "#searchPage .card h1{display:none}",
}
_HIDE_STYLE = ('<style id="kj-hide" data-kj-ui="005">'
               '{sel}</style>').format
_FOOT_RE = __import__("re").compile(r"\{(view|hint)\}")
_HINTS = {"tags": "提示：Ctrl+点击标签卡可在题库检索中查看该标签题目",
          "goal": "提示：Ctrl+点击目标卡可在题库检索中查看该目标题目"}

_index = {}          # page -> {"file", "js", "je", "patches": [(pos, oldlen, newbytes)], "size"}
_lock = threading.Lock()
_cache = {}
TTL = 60.0
# 重数据页缓存更久（构建器代价高）；数据库仅在显式重建时变化，期间缓存即事实来源
TTL_MAP = {"wrong": 1800.0, "search": 1800.0, "tags": 1800.0}
_builders = {}


def _probe_decl(html_bytes, candidates):
    for decl in candidates:
        b = decl.encode("utf-8")
        i = html_bytes.find(b)
        if i >= 0:
            return decl, i + len(b)
    return None, -1


def _scan_json_end(html_bytes, start):
    depth = 0
    instr = False
    esc = False
    i = start
    n = len(html_bytes)
    while i < n:
        c = html_bytes[i]
        if instr:
            if esc:
                esc = False
            elif c == 0x5C:
                esc = True
            elif c == 0x22:
                instr = False
        else:
            if c == 0x22:
                instr = True
            elif c in (0x7B, 0x5B):
                depth += 1
            elif c in (0x7D, 0x5D):
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    raise ValueError("JSON 括号不闭合")


def _build_patches(raw, page):
    """导航链接改写 + 浮动入口/导出重定向注入 + 页面自身重复标题隐藏。返回 [(pos, oldlen, newbytes)]。"""
    patches = []
    # 1) 相对页链接 → 应用路由（href="X.html" 与 href="X.html#..."）
    for fname, target in LINK_MAP.items():
        b = fname.encode("utf-8")
        i = 0
        while True:
            i = raw.find(b, i)
            if i < 0:
                break
            # 前一个字符须为 " 或 ' 或 =
            prev = raw[i - 1:i]
            if prev in (b'"', b"'", b'='):
                tb = target.encode("utf-8")
                patches.append((i, len(b), tb))
                i += len(b)
            else:
                i += len(b)
    # 2) 浮动组卷入口：插到 <body ...> 之后
    m = raw.find(b"<body")
    gt = raw.find(b">", m)
    if m >= 0 and gt >= 0:
        hide = HIDE_SELECTORS.get(page)
        extra = FLOAT_HTML + (_HIDE_STYLE(sel=hide) if hide else "")
        patches.append((gt + 1, 0, extra.encode("utf-8")))
    patches.sort(key=lambda x: x[0])
    return patches


def init(off_dir):
    global _index
    for page, (fname, decl) in PAGES.items():
        f = Path(off_dir) / fname
        if not f.exists():
            print(f"[offline_serve] 缺少模板 {f}")
            continue
        raw = f.read_bytes()
        decl_name, ds = _probe_decl(raw, [decl] if decl else ["var DATA = ", "const D = ", "var RAW = "])
        if ds < 0:
            print(f"[offline_serve] 未找到 {page} 数据声明")
            # 尝试 <script id="payload"> 打包载荷（学生错题页：base64+gzip）
            m = raw.find(b'<script id="payload">')
            ps = raw.find(b'>', m) + 1 if m >= 0 else -1
            pe = raw.find(b'</script>', ps) if ps > 0 else -1
            if ps > 0 and pe > 0:
                _index[page] = {"file": f, "js": ps, "je": pe, "patches": _build_patches(raw, page),
                                "size": len(raw), "decl_ok": True, "payload": True}
                print(f"[offline_serve] {page}: payload {ps}..{pe} ({pe - ps}B) patches={len(_index[page]['patches'])}")
            else:
                # 完全找不到数据载体：整页原样服务，只做导航/浮动补丁
                _index[page] = {"file": f, "js": -1, "je": -1, "patches": _build_patches(raw, page),
                                "size": len(raw), "decl_ok": False}
            continue
        je = _scan_json_end(raw, ds)
        patches = _build_patches(raw, page)
        _index[page] = {"file": f, "js": ds, "je": je, "patches": patches, "size": len(raw),
                        "decl_ok": True}
        print(f"[offline_serve] {page}: data {ds}..{je} ({je - ds}B) patches={len(patches)}")


def set_live_builder(page, fn):
    _builders[page] = fn


def live_json(page):
    now = time.time()
    ttl = TTL_MAP.get(page, TTL)
    with _lock:
        hit = _cache.get(page)
        if hit and now - hit[1] < ttl:
            return hit[0]
    fn = _builders.get(page)
    if fn is None:
        ent = _index.get(page)
        if not ent:
            return b"{}"
        if not ent.get("decl_ok"):
            return b""
        with open(ent["file"], "rb") as f:
            f.seek(ent["js"])
            data = f.read(ent["je"] - ent["js"])
        with _lock:
            _cache[page] = (data, now)
        return data
    obj = fn()
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if _index.get(page, {}).get("payload"):
        data = base64.b64encode(gzip.compress(data))
    with _lock:
        _cache[page] = (data, now)
    return data


def _chrome(view):
    hint = _HINTS.get(view, "")
    return (CHROME_HEAD.encode("utf-8"),
            _FOOT_RE.sub(lambda m: view if m.group(1) == "view" else hint,
                         CHROME_FOOT).encode("utf-8"))


def serve(wfile, page, wrapped=True):
    """流式写出整页（含补丁与实时数据）。wrapped=True 时套统一导航壳。返回总字节数。"""
    ent = _index.get(page)
    if not ent:
        return 0
    data = live_json(page)
    js, je, size = ent["js"], ent["je"], ent["size"]
    head = foot = b""
    if wrapped:
        head, foot = _chrome(page)
        wfile.write(head)
    total = len(head)

    # 构建有序片段：('f', a, b) 文件字节区间（已绕开数据区）与 ('p', newb) 补丁字节。
    segs = []
    cur = 0

    def file_seg(s, e):
        a, b = s, min(e, js)
        if a < b:
            segs.append(("f", a, b))
        a, b = max(s, je), e
        if a < b:
            segs.append(("f", a, b))

    for pos, oldlen, newb in ent["patches"]:
        if pos < cur:
            continue
        file_seg(cur, pos)
        segs.append(("p", newb))
        cur = pos + oldlen
    file_seg(cur, size)
    # 在数据区起点插入实时数据标记
    if ent.get("decl_ok"):
        data_seg = False
        for i, seg in enumerate(segs):
            if seg[0] == "f" and seg[1] > js:
                segs.insert(i, ("d",))
                data_seg = True
                break
        if not data_seg:
            segs.append(("d",))

    with open(ent["file"], "rb") as f:
        pos = 0
        for seg in segs:
            if seg[0] == "p":
                wfile.write(seg[1])
                total += len(seg[1])
            elif seg[0] == "d":
                wfile.write(data)
                total += len(data)
            else:
                _, a, b = seg
                if pos != a:
                    f.seek(a)
                    pos = a
                while pos < b:
                    chunk = f.read(min(1 << 20, b - pos))
                    if not chunk:
                        break
                    wfile.write(chunk)
                    total += len(chunk)
                    pos += len(chunk)
    if wrapped:
        wfile.write(foot)
        total += len(foot)
    return total


def page_size(page):
    """估算响应总长（含统一导航壳）。"""
    ent = _index.get(page)
    if not ent:
        return 0
    head, foot = _chrome(page)
    delta = sum(len(n) - o for _p, o, n in ent["patches"])
    if not ent.get("decl_ok"):
        return len(head) + len(foot) + ent["size"] + delta
    return len(head) + len(foot) + ent["js"] + len(live_json(page)) + (ent["size"] - ent["je"]) + delta
