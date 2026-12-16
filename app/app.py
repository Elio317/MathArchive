"""MathArchive 本地题库服务。演示数据库仅以只读方式打开。"""
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
import argparse, csv, hashlib, json, mimetypes, os, re, sqlite3, threading, time

import offline_serve

from locations import APP,ROOT,DATA,DB,ORIG,PATHS
STYLE = """:root{--paper:#f7f2e7;--card:#fffdf7;--ink:#1f1c17;--ink-2:#5d5344;--ink-3:#948873;--line:#e3d8c2;--line-2:#d3c6ae;--red:#b23a2e;--green:#2e7d5b;--blue:#2f5f8a;--gold:#a9772a;--top:#1d1a15;--serif:"Noto Serif SC","Source Han Serif SC","Songti SC","STSong",serif;--sans:"Noto Sans SC","Source Han Sans SC","PingFang SC","Microsoft YaHei",sans-serif;--mono:"JetBrains Mono","Cascadia Code",Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.65 var(--sans)}
a{color:var(--gold);text-underline-offset:3px}
header{background:var(--top);color:#fff3df;padding:11px max(4vw,18px);position:sticky;top:0;z-index:60;display:flex;align-items:center;gap:12px;flex-wrap:wrap;box-shadow:0 2px 16px rgba(31,28,23,.3)}
header .seal{width:34px;height:34px;border-radius:7px;background:var(--gold);color:#fffaf0;display:flex;align-items:center;justify-content:center;font-family:var(--serif);font-size:19px;font-weight:700;box-shadow:0 3px 10px rgba(169,119,42,.35),inset 0 0 0 1px rgba(255,255,255,.18);flex:none}
header strong{font-family:var(--serif);font-size:18px;letter-spacing:.05em;color:#fff3df}
header nav{display:flex;gap:2px;flex-wrap:wrap;margin-left:auto}
header nav a{color:#cfc4ae;text-decoration:none;padding:6px 11px;border-radius:7px;font-size:13px}
header nav a:hover{background:rgba(255,243,223,.08);color:#fff3df}
main{max-width:1180px;margin:auto;padding:24px 22px 70px}
h1{margin:0 0 16px;font:900 32px/1.2 var(--serif);letter-spacing:.01em}
h2{font-size:17px}
article,form,details{background:var(--card);padding:16px 18px;margin:14px 0;border:1px solid var(--line);border-radius:10px;box-shadow:0 1px 0 rgba(31,28,23,.04)}
form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
input,select,button{padding:9px 12px;border:1px solid var(--line-2);border-radius:7px;font:inherit;background:#fffdf8;color:var(--ink)}
input:focus,select:focus{border-color:var(--gold);box-shadow:0 0 0 2px rgba(169,119,42,.12);outline:none}
input{flex:1;min-width:150px}
button{background:var(--gold);border-color:var(--gold);color:#fff;font-weight:700;cursor:pointer}
button:hover{background:#8a6220}
button:disabled{opacity:.45;cursor:default}
button.secondary,.btn.secondary{background:#fffdf8;color:var(--ink);border-color:var(--line-2);font-weight:400}
button.secondary:hover,.btn.secondary:hover{border-color:var(--gold);color:var(--gold)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#fbf6ea;border:1px solid var(--line);border-radius:7px;padding:10px 12px;font:12.5px/1.7 var(--mono);color:var(--ink-2)}
img{max-width:100%;border-radius:6px}
small{color:var(--ink-3)}
mark{background:#ffe9a8;color:inherit;padding:0 1px;border-radius:2px}
iframe{width:100%;height:82vh;border:1px solid var(--line);background:#fff;border-radius:10px}
button:disabled{opacity:.5}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;border-bottom:1px solid var(--line-2);padding-bottom:16px;flex-wrap:wrap}
.kicker{font-size:10px;letter-spacing:.2em;color:var(--gold);font-weight:700;margin-bottom:6px}
h2.title{margin:0;font:900 38px/1.1 var(--serif);letter-spacing:.01em}
.lede{margin:8px 0 0;color:var(--ink-2);font-size:13px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.stat{min-width:112px;background:var(--card);border:1px solid var(--line);border-radius:9px;padding:10px 15px 9px;box-shadow:0 1px 0 rgba(31,28,23,.04);text-align:center}
.stat b{display:block;font-family:var(--serif);font-size:22px;line-height:1.15;color:var(--ink)}
.stat span{display:block;margin-top:3px;font-size:10.5px;letter-spacing:.05em;color:var(--ink-3)}
.panel{margin-top:20px;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 1px 0 rgba(31,28,23,.04)}
.panel-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.panel-head h3{margin:0;font-family:var(--serif);font-size:17px}
.panel-head .hint{font-size:11.5px;color:var(--ink-3)}
.conds{padding:13px 16px 15px}
.chips{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.chip{display:inline-block;border:1px solid #ded0b6;background:#fbf6e9;border-radius:99px;padding:0 7px;font-size:10.5px;color:var(--ink-2);white-space:nowrap}
.chip.more{background:#efe4cf;color:#8a6220}
.chip.hit{background:#ffe9a8;border-color:#e6c76a;color:#8a6220}
.spacer{flex:1}
.qcard{padding:0;overflow:hidden}
.qhead{display:flex;align-items:center;gap:8px;padding:11px 14px;flex-wrap:wrap}
.qid{border:0;border-bottom:1px dashed #c9ad7a;background:transparent;color:var(--gold);font-family:var(--mono);font-size:12.5px;cursor:copy;padding:0 2px;letter-spacing:.02em;font-weight:600}
.qid:hover{background:rgba(169,119,42,.1);border-bottom-style:solid}
.qbody{border-top:1px solid var(--line);padding:10px 14px 12px;background:#fbf6ea}
.qbody summary{cursor:pointer;font-size:12.5px;color:var(--ink-2);white-space:pre-wrap}
.qbody .texbar{display:flex;gap:8px;margin-top:8px}
.qmeta{display:flex;gap:8px;flex-wrap:wrap;padding:8px 14px 11px;font-size:11.5px;color:var(--ink-3);border-top:1px dashed var(--line)}
.btn{display:inline-flex;align-items:center;height:34px;border:1px solid var(--line-2);border-radius:7px;background:#fffdf8;color:var(--ink);padding:0 13px;font-size:12.5px;cursor:pointer;text-decoration:none;font-weight:600}
.btn:hover{border-color:var(--gold);color:var(--gold)}
.btn.primary{background:var(--gold);border-color:var(--gold);color:#fff;font-weight:700}
.btn.primary:hover{background:#8a6220;color:#fff}
.btn.small{height:30px;padding:0 11px;font-size:12px}
.pager{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:11px 15px;border-top:1px solid var(--line);background:#fbf6ea;border-radius:0 0 10px 10px}
.pager a,.pgbtn{padding:5px 12px;border:1px solid var(--line-2);border-radius:7px;background:#fffdf8;color:var(--ink-2);font-size:12px;cursor:pointer;text-decoration:none}
.pager a:hover,.pgbtn:hover{border-color:var(--gold);color:var(--gold)}
.tex-bar{display:flex;gap:6px;margin:7px 0 4px}
.tex-bar button,.tex-bar a{padding:2px 10px;font-size:11.5px;border:1px solid var(--line-2);background:#fff;color:var(--ink-2);border-radius:5px;cursor:pointer;text-decoration:none}
.tex-bar button.on{background:var(--gold);border-color:var(--gold);color:#fff}
.empty{padding:26px 16px;text-align:center;color:var(--ink-3);font-size:13px}
.paper-bar{position:sticky;top:57px;z-index:55;display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:14px 0;box-shadow:0 3px 18px rgba(31,28,23,.14)}
.paper-bar strong{font-family:var(--serif);font-size:16px}
.paper-bar .hint{font-size:12px;color:var(--ink-3)}
@media (max-width:820px){h2.title{font-size:30px}h1{font-size:26px}header nav{gap:0}}
"""
STYLE += """.welcome{padding:1rem 0}.welcome h1{font-family:SimSun,serif;font-size:clamp(2rem,5vw,3.5rem);margin:0}.welcome form{max-width:48rem;margin-left:0}.modules{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:15px}.modules section{background:white;border-top:3px solid #367779;padding:14px 20px}.modules a{display:block;margin:.5rem 0}nav a:focus-visible,button:focus-visible{outline:3px solid #d89239}code{overflow-wrap:anywhere}.tex-bar{display:flex;gap:8px;align-items:center;margin:8px 0}.tex-bar button,.tex-bar a{padding:5px 12px;font-size:14px}.tex-toggle:disabled{background:#3a7b8a;color:white;opacity:.9}.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:12px;margin:6px 0 18px}.stat-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;box-shadow:0 1px 0 rgba(31,28,23,.04);border-top:3px solid var(--gold)}.stat-title{font-size:12px;color:var(--ink-3);letter-spacing:.06em}.stat-big{font:700 21px/1.3 var(--serif);margin:4px 0}.stat-small{font-size:12px;color:var(--ink-2)}"""
STYLE += """
/* ===== 侧栏 + 布局 ===== */
header{display:flex;align-items:center;gap:10px;background:#2e4344;color:#f4eee1;border-bottom:1px solid #1f3031;padding:10px 16px;position:sticky;top:0;z-index:60}
header strong{color:#fff;font-size:15px}
.topbar-status{font-size:11px;color:#e8dcc4;background:rgba(255,243,223,.08);border:1px solid rgba(255,243,223,.22);padding:3px 10px;border-radius:99px}
.topbar-gap{flex:1}
.topbar-right{display:flex;gap:6px}
.topbar-q{display:flex;gap:6px;align-items:center}
.topbar-q input{width:300px;border:1px solid rgba(255,243,223,.35);background:rgba(255,243,223,.1);color:#f4eee1;border-radius:8px;padding:6px 12px;font-size:13px;outline:none}
.topbar-q input::placeholder{color:#9fb3ae}
.topbar-q button{border:0;border-radius:8px;background:var(--gold);color:#fff;font-size:13px;padding:6px 14px;cursor:pointer;font-weight:700}
.navfoot{display:flex;align-items:center;gap:14px;padding:12px 22px;background:#2e4344;color:#b8ad97;font-size:12px;border-top:1px solid #1f3031;flex-wrap:wrap}
.navfoot a{color:#f0c988;text-decoration:none}
.navfoot a:hover{text-decoration:underline}
.navfoot .sp{flex:1}
.topbar-link{color:#e8dcc4;text-decoration:none;font-size:13px;padding:6px 13px;border-radius:7px;border:1px solid rgba(255,243,223,.28);display:inline-flex;align-items:center;gap:6px}
.topbar-link:hover{background:rgba(255,243,223,.12);color:#fff}
.topbar-link.paper-entry{border-color:#f0c988;color:#f0c988;font-weight:700}
.nav-badge{background:var(--red);color:#fff;border-radius:99px;font-size:10px;min-width:18px;height:18px;display:inline-flex;align-items:center;justify-content:center;padding:0 5px}
.layout{display:flex;gap:0;align-items:flex-start;max-width:1480px;margin:0 auto}
.sidebar{width:280px;flex:none;position:sticky;top:0;max-height:100vh;overflow-y:auto;background:#f3ecdd;border-right:1px solid var(--line);padding:16px 14px 40px;box-shadow:2px 0 12px rgba(31,28,23,.05)}
.side-group{margin-bottom:18px}
.side-title{font-size:11px;letter-spacing:.14em;color:var(--ink-3);font-weight:700;margin:0 0 7px 2px}
.side-link{display:block;width:max-content;max-width:100%;padding:4px 10px 4px 6px;border-radius:3px;background:transparent;border:0;color:#35504f;text-decoration:none;font-size:13.5px;line-height:1.55;margin-bottom:1px}
.side-link:hover{background:#e8efec;color:#2e4344}
.side-link.on{border-left:3px solid #b0792e;color:#b0792e;font-weight:600;background:transparent}
.side-form{display:flex;flex-direction:column;gap:7px}
.side-form input,.side-form select{width:100%;padding:8px 10px;font-size:12.5px}
.side-form button{width:100%}
.side-clear{display:block;text-align:center;font-size:12px;margin-top:4px;color:var(--ink-3);text-decoration:none}
.side-clear:hover{color:var(--red)}
main.content{flex:1;min-width:0;max-width:1180px;margin:0 auto;padding:24px 26px 70px}
/* ===== 搜索工具栏 ===== */
.toolbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:14px 0;box-shadow:0 1px 0 rgba(31,28,23,.04)}
.result-count{font-family:var(--serif);font-size:15px;font-weight:700}
.toolbar-gap{flex:1}
.pill{display:inline-flex;align-items:center;gap:5px;border:1px solid #e6c76a;background:#ffe9a8;color:#8a6220;border-radius:99px;padding:2px 8px;font-size:12px}
.pill-x{color:#8a6220;text-decoration:none;font-weight:700;padding:0 2px}
.pill-x:hover{color:var(--red)}
.order-form{margin:0}
.order-form select{padding:7px 10px;font-size:12.5px;width:auto}
/* ===== 卡片 P1 / 素材徽标 ===== */
.card-p1{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:11px;color:var(--ink-3)}
.p1-item{background:#efe4cf;border-radius:99px;padding:0 7px;color:#8a6220}
.mat-badge{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;border-radius:5px;background:#5d5344;color:#fff3df;font-size:10px;font-weight:700;padding:0 4px}
/* ===== 列表视图 ===== */
body[data-view=list] .qcard .qbody{display:none}
body[data-view=list] .qcard .qmeta{display:none}
body[data-view=list] .qcard .card-p1{max-width:420px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
body[data-view=list] .qhead{flex-wrap:nowrap}
body[data-view=list] .qhead .chips{display:none}
@media (max-width:900px){.layout{flex-direction:column}.sidebar{position:static;width:100%;max-height:none;border-right:0;border-bottom:1px solid var(--line)}main.content{padding:16px 14px 60px}}
"""
STYLE += """
/* ===== KJ-UI-003 总览视图（继承独立HTML的信息组织与密度） ===== */
.sidebar{width:250px}
main.content{max-width:1190px;padding:36px 40px 80px}
.side-link b{float:right;color:var(--ink-3);font-weight:400;font-size:11px}
.side-link.on b{color:#cfc4ae}
.ov-hero{margin-bottom:6px}
.ov-stats{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0 20px}
.ov-stat{min-width:118px;background:var(--card);border:1px solid var(--line);border-radius:9px;padding:9px 14px 8px;box-shadow:0 1px 0 rgba(31,28,23,.04);text-align:center}
.ov-stat b{display:block;font-family:var(--serif);font-size:21px;line-height:1.15;color:var(--ink)}
.ov-stat span{display:block;margin-top:3px;font-size:10.5px;letter-spacing:.05em;color:var(--ink-3)}
.ov-search{max-width:520px;margin:0 0 4px}
.ov-search input{width:100%;padding:11px 14px;font-size:14px}
.ov-search .hint{font-size:11.5px;color:var(--ink-3);margin-top:5px}
.ov-group{margin:26px 0 0}
.ov-group>h3{font:900 21px/1.3 var(--serif);border-left:4px solid var(--gold);padding-left:10px;margin:0 0 12px}
.ov-cat,.ov-unit{margin:0 0 22px}
.ov-cat-head,.ov-unit-head{display:flex;align-items:baseline;gap:10px;padding:9px 12px;background:#efe4cf;border:1px solid var(--line-2);border-radius:8px 8px 0 0}
.ov-cat-head h4,.ov-unit-head h4{margin:0;font-family:var(--serif);font-size:15.5px}
.ov-cat-head .cnt,.ov-unit-head .cnt{font-size:12px;color:var(--ink-3)}
.ov-cols{display:flex;flex-wrap:wrap;gap:8px;padding:10px;background:var(--card);border:1px solid var(--line);border-top:0;border-radius:0 0 8px 8px}
.ov-card{display:flex;align-items:center;gap:8px;background:#fbf6ea;border:1px solid #e7dcc6;border-radius:7px;padding:6px 10px;min-width:0;width:256px;flex:none}
.ov-card .nm{font-size:13px;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ov-card .ct{font-size:11.5px;color:var(--ink-3);flex:none}
.ov-card .go{flex:none;margin-left:auto}
.ov-block{margin:10px 2px 2px}
.ov-block>h4{margin:6px 0;font-size:13.5px;color:var(--ink-2)}
.ov-block>h4 small{color:var(--ink-3)}
.d-block{margin:12px 0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:11px 14px}
.d-block .dcode{font-family:var(--mono);font-size:12px;color:var(--gold);font-weight:700}
.d-block .ddesc{font-size:13px;color:var(--ink-2);margin-top:5px}
.ov-kcard{display:flex;align-items:baseline;gap:8px;background:#fbf6ea;border:1px solid #e7dcc6;border-radius:7px;padding:7px 10px;min-width:0;width:256px;flex:none}
.ov-kcard .kcode{font-family:var(--mono);font-size:12px;color:var(--gold);font-weight:700;flex:none}
.ov-kcard .kdesc{font-size:12.5px;color:var(--ink-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ov-kcard .kct{font-size:11.5px;color:var(--ink-3);flex:none;margin-left:auto}
.ov-kcard a.go{font-size:12px;flex:none}
.hide{display:none!important}
@media (max-width:900px){.ov-cols{grid-template-columns:1fr}}
"""
def e(x): return escape(str(x if x is not None else ""))
def link(label, **params): return '<a href="/?'+e(urlencode(params))+'">'+e(label)+'</a>'
def highlight(text, key):
    return ('<mark>'+e(key)+'</mark>').join(e(part) for part in str(text).split(key)) if key else e(text)
def connect():
    c=sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)
    c.row_factory=sqlite3.Row
    return c
def paging(params,page,more):
    buttons=[]
    for label,n,ok in [('上一页',page-1,page>1),('下一页',page+1,more)]:
        if ok: buttons.append(link(label,**(params|{'page':n})))
    return '　'.join(buttons)
def list_excerpt(content):
    text=(content or "")[:260]
    # 来源摘要本身也可能在行内公式中途截断；列表在公式边界收尾。
    if text.count("$") % 2:
        return text.rsplit("$",1)[0].rstrip()+"…"
    return text+("…" if len(content or "")>260 else "")

_TEX_COUNTER=[0]
def tex_block(title,text,kind,qid,extra='',note=''):
    """【编译版】【TeX原文】统一双视图块。"""
    _TEX_COUNTER[0]+=1;g='tv'+str(_TEX_COUNTER[0])
    out=('<details open><summary>'+e(title)+'</summary>'
         '<div class=tex-bar>'
         '<button type=button class=tex-toggle data-group="'+g+'" data-view=compiled disabled>编译版</button>'
         '<button type=button class=tex-toggle data-group="'+g+'" data-view=raw>TeX原文</button>'
         '<a download="'+e(qid)+'.'+e(kind)+'.tex" href="/tex?qid='+e(qid)+'&kind='+e(kind)+e(extra)+'">下载 .tex</a>'
         '<button type=button class=tex-copy data-raw="'+g+'r">复制原文</button></div>'
         '<div data-tv="'+g+'" data-view=compiled><pre data-math>'+e(text)+'</pre></div>'
         '<div data-tv="'+g+'" data-view=raw data-raw="'+g+'r" hidden><pre>'+e(text)+'</pre></div>'
         +('<p><small>'+e(note)+'</small></p>' if note else '')
         +'</details>')
    return out

def question_list(c,p):
    key=p.get('q','').strip(); binds=[]; where=[]
    ucols0=[r[0] for r in c.execute("select name from pragma_table_info('usage_record')") if r[0]!='qid']
    kind=p.get('kind','all')
    labels={'current':'当前题库','tex':'现行 TeX','stem_pdf':'PDF 题干','old':'历史原文'}
    if kind not in {*labels,'all'}: raise ValueError('检索范围无效')
    if key:
        parts=[]
        if kind in ('current','all'):
            parts.append('(q.qid=? or instr(q.content,?)>0)');binds.extend([key,key])
        if kind!='current':
            kinds=('tex','stem_pdf','old') if kind=='all' else (kind,)
            marks=','.join('?' for _ in kinds)
            parts.append(f'q.qid in (select qid from text_source where kind in ({marks}) and instr(text,?)>0)');binds.extend([*kinds,key])
        where.append('('+' or '.join(parts)+')')
    if p.get('tag'):
        where.append('q.qid in(select qid from question_tag where tag=?)');binds.append(p['tag'])
    if p.get('source'):
        where.append('q.qid in(select qid from idx.source where name=?)');binds.append(p['source'])
    if p.get('goal'):
        where.append('q.qid in(select qid from question_goal where code=? and valid=1 and code in(select code from goal where is_current=1))');binds.append(p['goal'])
    asset=p.get('asset','')
    if asset:
        amap={'png':"q.qid in(select qid from asset where kind='png')",
              'tex':"q.qid in(select qid from text_source where kind='tex')",
              'oldtex':"q.qid in(select qid from asset where kind='old_tex')",
              'pdf':"q.qid in(select qid from text_source where kind='stem_pdf')"}
        if asset not in amap: raise ValueError('素材类型无效')
        where.append(amap[asset])
    period=p.get('period','').strip()
    if period:
        if not ucols0: raise ValueError('无使用记录列')
        where.append(f'q.qid in(select qid from usage_record where "{ucols0[0]}" like ?)');binds.append(period+'%')
    page=int(p.get('page','1'));offset=(page-1)*25
    if not 0<=offset<=1000000:raise ValueError('页码无效')
    order='desc' if p.get('order')=='desc' else 'asc'
    rows=c.execute('select q.qid,q.content,q.origin_text from question q '+('where '+' and '.join(where) if where else '')+' order by q.qid '+order+' limit 26 offset ?',[*binds,offset]).fetchall()
    displayed=rows[:25]
    total=c.execute('select count(*) from question').fetchone()[0]
    def stat_n(sql,args=()):return c.execute(sql,args).fetchone()[0]
    stats=[(f'{total:,}','题目总数'),(str(stat_n('select count(distinct name) from idx.source')),'来源'),
           (str(stat_n('select count(*) from lecture')),'讲义'),(str(stat_n('select count(*) from tag')),'标签')]
    if ucols0:stats.append((f'{stat_n("select count(distinct "+ucols0[0]+") from usage_record"):,}','使用班级'))
    ucols=ucols0
    def options(choices,value):return ''.join(f'<option value="{k}" '+('selected' if k==value else '')+'>'+e(v)+'</option>' for k,v in choices.items())
    def sopts(sql,val,first=''):
        o='<option value="">'+e(first or '全部')+'</option>' if first else ''
        for v,label in c.execute(sql):
            o+='<option value="'+e(v)+'" '+('selected' if v==val else '')+'>'+e(label)+'</option>'
        return o
    ucol_period='"'+((ucols0[0]) if ucols0 else '班级')+'"'
    conds=('<form class=panel><div class=panel-head><h3>条件检索</h3><span class=hint>题号 / 关键词 / 检索范围 / 标签 / 来源 / 教学目标 / 素材 / 届别</span></div>'
           '<div class=conds style="display:grid;grid-template-columns:2fr 1fr 1fr;gap:8px">'
           '<input name=q placeholder="题号或关键词，如：000001 / 椭圆" value="'+e(key)+'" aria-label="题号或关键词" style="grid-column:span 3">'
           '<select name=kind aria-label="检索范围">'+sopts('select "all","全部来源" union all select "current","当前题库" union all select "tex","现行 TeX" union all select "stem_pdf","PDF 题干" union all select "old","历史原文"',p.get('kind','all'))+'</select>'
           '<select name=tag aria-label="标签">'+sopts('select tag,tag||"（"||cnt||"）" from tag order by cnt desc limit 300',p.get('tag',''),first='全部标签')+'</select>'
           '<select name=source aria-label="来源">'+sopts('select distinct name,name from idx.source order by name',p.get('source',''),first='全部来源')+'</select>'
           '<select name=goal aria-label="教学目标">'+sopts('select code,code||" · "||substr(description,1,16) from goal where is_current=1 order by code',p.get('goal',''),first='全部目标')+'</select>'
           '<select name=asset aria-label="素材类型">'+sopts('select "png","题目图片" union all select "tex","现行 TeX" union all select "oldtex","历史原文" union all select "pdf","PDF 题干"',p.get('asset',''),first='全部素材')+'</select>'
           '<input name=period placeholder="届别，如 2023届" value="'+e(p.get('period',''))+'" list=periods aria-label="届别" style="grid-column:span 2">'
           '<datalist id=periods>'+''.join('<option value="'+e(r[0])+'">' for r in c.execute('select distinct substr('+ucol_period+',1,7) from usage_record order by 1'))+'</datalist>'
           '<input type=hidden name=view value=search>'
           '<button style="grid-column:span 3">检索</button>'
           '</div></form>')
    body=(conds
          +'<div class=hero><div><div class=kicker>KJ MATH · 题库</div><h2 class=title>题库条件检索</h2>'
          '<p class=lede>'+e(f'当前题库 {total:,} 题 · 顶部条件检索组合筛选；点击题号可复制，展开卡片查看原文与命中。')+'</p>'
          '<div class=stats>'+''.join('<div class=stat><b>'+e(a)+'</b><span>'+e(b)+'</span></div>' for a,b in stats)+'</div></div></div>')
    # 内容区工具栏：结果数 + 卡片/列表切换 + 排序 + 已选筛选胶囊 + 清除
    def pill(field,label):
        params={k:v for k,v in p.items() if k not in (field,'page')}
        return '<span class=pill>'+e(label)+' · '+e(p[field])+'<a class=pill-x title="取消该筛选" href="/?'+e(urlencode(params))+'" onclick="location.href=this.href;return false">×</a></span>'
    pills=''.join(pill(f,lab) for f,lab in (('tag','标签'),('source','来源'),('goal','目标'),('asset','素材'),('period','届别')) if p.get(f))
    if key:pills='<span class=pill>关键词 · '+e(key)+'</span>'+pills
    clear=link('清除筛选',view='search') if pills else ''
    body+=('<div class=toolbar><span class=result-count>共找到 '+e(f'{total:,}')+' 道题</span>'
           '<span class=toolbar-gap></span>'+pills+clear+
           '<button type=button id=view-toggle class="btn secondary small" title="切换卡片/列表显示">卡片视图</button>'
           '<form class=order-form><select name=order aria-label="题号排序" onchange="var u=new URL(location.href);u.searchParams.set(\'order\',this.value);u.searchParams.delete(\'page\');location.href=u">'+options({'asc':'题号升序','desc':'题号降序'},order)+'</select><noscript><button>排序</button></noscript></form></div>')
    ids=[r['qid'] for r in displayed]
    tags={};lecs={};uses={};goals={};vcnt={};assets={}
    if ids:
        marks=','.join('?' for _ in ids)
        for qid,tag in c.execute(f'select qid,tag from question_tag where qid in ({marks}) order by tag',ids):
            tags.setdefault(qid,[]).append(tag)
        for qid,lid,name in c.execute(f'select i.qid,l.lecture_id,l.name from lecture_item i join lecture l on l.lecture_id=i.lecture_id where i.qid in ({marks}) order by l.lecture_id,i.row_no',ids):
            lecs.setdefault(qid,[]).append(name or lid)
        if ucols:
            for qid,u in c.execute(f'select qid,{ucols[0]} from usage_record where qid in ({marks})',ids):
                uses.setdefault(qid,set()).add(u)
        for qid,code in c.execute(f'select qid,code from question_goal where qid in ({marks}) and valid=1 order by code',ids):
            goals.setdefault(qid,[]).append(code)
        for qid,n in c.execute(f'select qid,count(*) from question_version where qid in ({marks}) group by qid',ids):
            vcnt[qid]=n
        for qid,akind in c.execute(f'select qid,kind from asset where qid in ({marks})',ids):
            assets.setdefault(qid,set()).add(akind)
    matches={}
    if key and displayed and kind!='current':
        marks=','.join('?' for _ in ids)
        for hit in c.execute(
            f"select qid,kind,text from text_source where qid in ({marks}) "
            "and kind in ('tex','stem_pdf','old') and instr(text,?)>0 order by qid,kind",
            [*ids,key]
        ):
            if kind in ('all',hit['kind']):
                matches.setdefault(hit['qid'],[]).append((labels[hit['kind']],hit['text']))
    def chips(xs):
        out='<span class=chips>'+''.join('<span class=chip>'+e(x)+'</span>' for x in xs[:4])
        if len(xs)>4:out+='<span class="chip more">+'+str(len(xs)-4)+'</span>'
        return out+'</span>'
    for row in displayed:
        qid,content=row['qid'],row['content'] or ''
        body+='<article class=qcard><div class=qhead>'
        body+='<button type=button class=qid data-q="'+e(qid)+'" title="点击复制题号">'+e(qid)+'</button>'
        body+=chips(tags.get(qid,[]))
        # P1：来源 · 目标编号 · 素材状态徽标
        body+='<span class=card-p1>'
        if row['origin_text']:body+='<span class=p1-item>'+e(row['origin_text'][:12])+'</span>'
        if goals.get(qid):body+='<span class=p1-item>'+e('、'.join(goals[qid][:2]))+'</span>'
        ak=assets.get(qid,set())
        for badge,kindname in (('图','png'),('T','tex'),('答','pdf_answer_crop'),('史','old_tex')):
            if kindname in ak:body+='<span class=mat-badge>'+badge+'</span>'
        body+='</span>'
        body+='<span class=spacer></span>'
        body+='<a class="btn primary small" href="/pdf-engine?expression='+e(qid)+'">导出 PDF</a>'
        body+=select_button(qid)
        body+='<a class="btn secondary small" href="/?view=detail&qid='+e(qid)+'">详情</a></div>'
        body+='<details class=qbody><summary><span data-math>'+highlight(list_excerpt(content),key)+'</span></summary>'
        if key:
            hits=list(matches.get(qid,[]))
            if kind in ('current','all') and (key==qid or key in content):
                hits.insert(0,('当前题库',content if key in content else qid))
            for label,value in hits:
                start=value.find(key)
                excerpt=('…' if start>45 else '')+value[max(0,start-45):start+len(key)+65]
                body+='<p><small>命中 '+e(label)+'</small>　'+highlight(excerpt,key)+'</p>'
        body+='<div class=texbar><a class=btn small href="/tex?qid='+e(qid)+'&kind=content" download="'+e(qid)+'.content.tex">下载 .tex</a></div>'
        body+='</details>'
        meta=[]
        if row['origin_text']:meta.append('来源　'+e(row['origin_text']))
        if lecs.get(qid):meta.append('讲义　'+e('、'.join(lecs[qid][:3])))
        if uses.get(qid):meta.append('使用　'+str(len(uses[qid]))+' 个班')
        if vcnt.get(qid):meta.append('历史版本　'+str(vcnt[qid])+' 个')
        if goals.get(qid):meta.append('目标　'+e('、'.join(goals[qid][:3])))
        if meta:body+='<div class=qmeta>'+'<span>·</span>'.join(meta)+'</div>'
        body+='</article>'
    if rows:body+='<div class=pager>'+paging(p,page,len(rows)>25)+'</div>'
    else:body+='<div class=empty>没有找到符合条件的题目。</div>'
    return body
def select_button(qid):
    return '<button type=button class="btn secondary small" data-select="'+e(qid)+'">加入试卷</button>'

SOURCE_CATS=[
 ('高考真题',['春季高考','秋季高考','全国卷及各省卷']),
 ('模拟卷',['一模','二模','三模','区统考']),
 ('测验·月考·周末卷',['测验/月考/周末卷','测验','月考','周末卷']),
 ('教材与练习册',['代数精编','双基百分百','二期课改练习册','其它教材与练习册','空中课堂','新教材','导学先锋']),
 ('校本与讲义',['复习讲义','校本作业']),
 ('自拟与改编',['自拟题目','改编题目']),
 ('其它',['赋能练习','补充题目','创新班作业','复习与训练','其它']),
]
def source_classify(name):
    for cat,kws in SOURCE_CATS:
        for kw in kws:
            if kw in name:return cat,kw
    return '其它','其它'

LETTER_ORDER=[('G','学案 / 讲义'),('J','复习讲义'),('K','课堂练习'),('I','随堂练习'),('H','校本作业'),('B','补充与冲刺'),('U','假期作业'),('V','寒假作业'),('Y','高三寒假'),('X','高三周末 / 寒假'),('W','周末卷'),('Z','高三周末'),('E','测验卷'),('L','模拟卷'),('T','统考复习'),('A','冲刺 / 守护卷'),('C','小测 / 冲刺C'),('D','冲刺D'),('S','三轮复习'),('P','培优'),('M','中等题'),('F','赋能 / 复习卷'),('N','赋能 / 模拟'),('O','其他')]

def ov_head(title,lede,stats,placeholder,hint=''):
    return ('<div class=ov-hero><div class=kicker>KJ MATH · 题库</div><h2 class=title>'+e(title)+'</h2>'
            '<p class=lede>'+e(lede)+'</p>'
            '<div class=ov-search><input class=ov-filter placeholder="'+e(placeholder)+'" aria-label="页面内筛选">'
            +('<div class=hint>'+e(hint)+'</div>' if hint else '')+'</div>'
            '<div class=ov-stats>'+''.join('<div class=ov-stat><b>'+e(a)+'</b><span>'+e(b)+'</span></div>' for a,b in stats)+'</div></div>')

def render_tags(c,p):
    rows=c.execute('select tag,level,cnt from tag').fetchall()
    from collections import OrderedDict
    units=OrderedDict();cross=OrderedDict();noise=OrderedDict()
    for tag,level,cnt in rows:
        unit=level.split('/',1)[0];block=level.split('/',1)[1] if '/' in level else None
        d=units if unit.startswith('第') else (noise if unit.startswith('噪声') else (cross if unit.startswith('横切') else units))
        d.setdefault(unit,[]).append((block,tag,cnt))
    def unit_sort(item):
        u=item[0];m=re.match(r'第([一二三四五六七八九十]+)单元',u)
        t={'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
        return (0,t.get(m.group(1),99)) if m else (1,u)
    covered=c.execute('select count(distinct qid) from question_tag').fetchone()[0]
    stats=[(f'{len(rows):,}','标签总数'),(str(sum(1 for u in units if u.startswith("第"))),'单元'),(f'{covered:,}','覆盖题目')]
    body=ov_head('标签字典','题库全部标签按「单元 → 分类 → 标签」三级展开，一览无余；点击标签进入题目集合。',stats,'搜索标签，如：椭圆 / 换元法 / 新定义…')
    from urllib.parse import quote as _q
    def card(tag,cnt):
        return ('<div class=ov-card><span class=nm title="'+e(tag)+'">'+e(tag)+'</span><span class=ct>'+e(f'{cnt:,}')+' 题</span>'
                '<a class="btn small secondary go" href="/?view=search&tag='+_q(tag)+'">查看题目</a></div>')
    for gtitle,gdata in [('单元',units),('横切维度',cross),('噪声',noise)]:
        if not gdata:continue
        body+='<section class=ov-group><h3>'+e(gtitle)+'</h3>'
        for unit,items in sorted(gdata.items(),key=unit_sort):
            uname=unit.split('·',1)[1] if '·' in unit else unit
            n=len(items)
            body+='<section class=ov-unit id="u-'+_q(unit)+'"><div class=ov-unit-head><h4>'+e(uname)+'</h4><span class=cnt>'+str(n)+' 个标签</span></div>'
            blocks=OrderedDict();block_order=[]
            for block,tag,cnt in items:
                if block not in blocks:blocks[block]=[];block_order.append(block)
                blocks[block].append((tag,cnt))
            # 仅单元标签块排最前
            block_order=sorted(block_order,key=lambda b:(0 if b is None else 1,str(b)))
            for block in block_order:
                label='仅单元标签（未细分知识点）' if block is None else block
                body+='<div class=ov-block><h4>'+e(label)+' <small>'+str(len(blocks[block]))+'</small></h4><div class=ov-cols>'+''.join(card(t,c) for t,c in blocks[block])+'</div></div>'
            body+='</section>'
        body+='</section>'
    return body

def render_source(c,p):
    rows=c.execute('select name,count(*) from idx.source group by name').fetchall()
    from collections import OrderedDict
    cats=OrderedDict((cat,[]) for cat,_ in SOURCE_CATS)
    for name,cnt in rows:
        cat,grp=source_classify(name)
        year=None
        m=re.match(r'(\d{4})',name)
        if m:year=m.group(1)
        cats[cat].append((grp,year,name,cnt))
    covered=c.execute('select count(distinct qid) from idx.source').fetchone()[0]
    stats=[(f'{len(rows):,}','来源种类'),(str(sum(1 for c in cats if cats[c])),'大类'),(f'{covered:,}','覆盖题目')]
    body=ov_head('来源索引','题库全部来源按「大类 → 分类 → 年份 → 来源」展开；点击来源进入题目集合。',stats,'搜索来源，如：春季高考 / 精编 / 自拟…')
    from urllib.parse import quote as _q
    def card(name,cnt):
        return ('<div class=ov-card><span class=nm title="'+e(name)+'">'+e(name)+'</span><span class=ct>'+e(f'{cnt:,}')+' 题</span>'
                '<a class="btn small secondary go" href="/?view=search&source='+_q(name)+'">查看题目</a></div>')
    for cat,kws in SOURCE_CATS:
        items=cats[cat]
        if not items:continue
        body+='<section class=ov-group><h3>'+e(cat)+'</h3>'
        body+='<section class=ov-cat id="c-'+_q(cat)+'"><div class=ov-cat-head><h4>'+e(cat)+'</h4><span class=cnt>'+str(len(items))+' 个来源</span></div>'
        from collections import OrderedDict as _OD
        grps=_OD()
        for grp,year,name,cnt in items:
            grps.setdefault(grp,[]).append((year,name,cnt))
        for grp,its in grps.items():
            yrs=_OD()
            for year,name,cnt in its:
                yrs.setdefault(year,[]).append((name,cnt))
            body+='<div class=ov-block><h4>'+e(grp)+' <small>'+str(len(its))+' 个来源</small></h4>'
            for year,names in yrs.items():
                if year:
                    body+='<h4 style="margin:8px 2px 4px;font-size:12px;color:var(--ink-3)">'+e(year)+' 年</h4>'
                body+='<div class=ov-cols>'+''.join(card(n,c) for n,c in names)+'</div>'
        body+='</section></section>'
    return body

def render_goal(c,p):
    from collections import OrderedDict
    us=OrderedDict()
    for unit,name,desc in c.execute('select unit,name,description from goal_unit order by unit'):
        us.setdefault(name,[]).append((unit,desc))
    goals=c.execute('select code,unit,description,declared_count from goal where is_current=1 order by code').fetchall()
    by_unit=OrderedDict()
    for code,unit,desc,decl in goals:
        by_unit.setdefault(unit,[]).append((code,desc,decl))
    unit_name={r[0]:r[1] for r in c.execute('select unit,name from goal_unit')}
    covered=c.execute('select count(distinct qid) from question_goal where valid=1').fetchone()[0]
    used_codes=c.execute('select count(distinct code) from question_goal where valid=1').fetchone()[0]
    unit_total=c.execute('select count(*) from goal_unit').fetchone()[0]
    stats=[(str(len(goals)),'课时目标'),(str(unit_total),'单元目标'),(f'{covered:,}','已映射题目'),(str(used_codes),'有题的课时目标')]
    body=ov_head('教学目标','题库教学目标体系：单元目标（D 码）全文 + 课时目标（K 码）列表；点击课时目标进入题目集合。',stats,'搜索目标，如：集合 / 导数 / 概率…')
    from urllib.parse import quote as _q
    for name,dlist in us.items():
        kcount=0;ucodes=[d[0] for d in dlist]
        for ucode in ucodes:kcount+=len(by_unit.get(ucode,[]))
        body+='<section class=ov-group><h3>'+e(name)+'</h3><section class=ov-unit id="u-'+_q(name)+'"><div class=ov-unit-head><h4>'+e(name)+'</h4><span class=cnt>'+str(len(dlist))+' 个单元目标 · '+str(kcount)+' 个课时目标</span></div>'
        for ucode,desc in dlist:
            body+='<div class=d-block><div class=dcode>'+e(ucode)+'</div><div class=ddesc>'+e(desc)+'</div>'
            kc=by_unit.get(ucode,[])
            if kc:
                body+='<div class=ov-block><div class=ov-cols>'
                for code,d,decl in kc:
                    head=d.strip()
                    body+=('<div class=ov-kcard><span class=kcode>'+e(code)+'</span><span class=kdesc title="'+e(head)+'">'+e(head)+'</span>'
                           '<span class=kct>'+e(f'{decl:,}')+' 题</span><a class="btn small secondary go" href="/?view=search&goal='+_q(code)+'">查看题目</a></div>')
                body+='</div></div>'
            body+='</div>'
        body+='</section></section>'
    return body

def render_lectures(c,p):
    from collections import OrderedDict
    rows=c.execute('select lecture_id,name from lecture').fetchall()
    by_letter=OrderedDict()
    for lid,name in rows:
        by_letter.setdefault(lid[0],[]).append((lid,name))
    order={l:i for i,(l,_) in enumerate(LETTER_ORDER)}
    covered=c.execute('select count(distinct qid) from lecture_item').fetchone()[0]
    stats=[(f'{len(rows):,}','讲义份数'),(str(len([l for l in by_letter if l in order])),'字母'),(f'{covered:,}','覆盖题目')]
    body=ov_head('讲义索引','题库全部讲义按字母（教学环节）与年份展开；点击讲义查看题目条目与原件。',stats,'搜索讲义，如：集合 / 讲义 / 2026…')
    from urllib.parse import quote as _q
    for letter in sorted(by_letter,key=lambda l:order.get(l,99)):
        label=dict(LETTER_ORDER).get(letter,letter+' 类')
        items=by_letter[letter]
        body+='<section class=ov-group><h3>'+e(letter)+' · '+e(label)+'</h3><section class=ov-cat id="c-'+letter+'"><div class=ov-cat-head><h4>'+e(letter)+' · '+e(label)+'</h4><span class=cnt>'+str(len(items))+' 份</span></div>'
        from collections import OrderedDict as _OD
        yrs=_OD()
        for lid,name in sorted(items):
            yrs.setdefault(lid[1:5],[]).append((lid,name))
        for year,its in yrs.items():
            body+='<div class=ov-block><h4>'+e(year)+' 年 <small>'+str(len(its))+' 份</small></h4><div class=ov-cols>'
            for lid,name in its:
                body+=('<div class=ov-card><span class=nm title="'+e(name or lid)+'"><b>'+e(lid)+'</b>　'+e(name or '')+'</span>'
                       '<a class="btn small secondary go" href="/?view=lectures&lecture='+_q(lid)+'">查看讲义</a></div>')
            body+='</div></div>'
        body+='</section></section>'
    return body

def sidebar(c, p, view):
    """左侧栏：纯导航/目录（恒定导航 + 当前视图的目录树与计数，锚点跳转）。"""
    def grp(title, items, extra=''):
        out=('<section class=side-group><div class=side-title>'+e(title)+'</div>'
             +''.join('<a class="side-link'+(' on' if it[1]==view else '')+'" href="'+it[2]+'">'+it[0]+'</a>' for it in items)
             +extra+'</section>')
        return out
    def sl(t,v,anchor=''):
        href='/?view='+e(v)+anchor
        return (t,v,href)
    nav=[sl('首页','home'),sl('全部题目','search'),sl('来源索引','source'),sl('标签字典','tags'),sl('教学目标','goal'),sl('讲义索引','lectures')]
    archive=[sl('学习档案','learning'),sl('历史档案','history'),sl('统计研究','research')]
    system=[sl('数据健康','health'),sl('系统维护','maintenance')]
    out=grp('题库导航',nav)
    # 当前视图的目录树（带计数 + 锚点）
    from urllib.parse import quote as _q
    if view=='tags':
        units=[];others=[]
        for level,n in c.execute('select level,count(*) from tag group by level'):
            unit=level.split('/',1)[0]
            if unit not in [x[0] for x in units+others]:
                (units if unit.startswith('第') else others).append([unit,n])
        def _tu(item):
            m=re.match(r'第([一二三四五六七八九十]+)单元',item[0])
            t={'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
            return (0,t.get(m.group(1),99)) if m else (1,0)
        units.sort(key=_tu);others.sort(key=lambda x:x[0])
        def _du(u):return u.split('·',1)[1] if '·' in u else u
        dirs=[('<b>'+e(str(n))+'</b>'+e(_du(u)),'tags','#u-'+_q(u)) for u,n in units]
        dirs+=[] if not others else [('<b>'+e(str(n))+'</b>'+e(u),'tags','#u-'+_q(u)) for u,n in others]
        out+=grp('单元目录',[(a,'tags','/?view=tags'+b) for a,_,b in dirs])
    if view=='source':
        from collections import OrderedDict
        cats=OrderedDict((cat,0) for cat,_ in SOURCE_CATS)
        for name, in c.execute('select distinct name from idx.source'):
            cat,_=source_classify(name)
            cats[cat]+=1
        cats=[(cat,n) for cat,n in cats.items() if n]
        if cats:
            out+=grp('来源大类',[('<b>'+e(str(n))+'</b>'+e(cat),'source','/?view=source#c-'+_q(cat)) for cat,n in cats])
    if view=='goal':
        units=[(r[0],r[1]) for r in c.execute('select name,count(*) from goal_unit group by name order by min(unit)')]
        if units:
            out+=grp('单元目录',[('<b>'+e(str(n))+'</b>'+e(u),'goal','/?view=goal#u-'+_q(u)) for u,n in units])
    if view=='lectures':
        ls=[(r[0],r[1]) for r in c.execute('select substr(lecture_id,1,1),count(*) from lecture group by 1 order by 1')]
        if ls:
            out+=grp('字母目录',[('<b>'+e(str(n))+'</b>'+e(a),'lectures','/?view=lectures#c-'+a) for a,n in ls])
    out+=grp('档案与研究',archive)+grp('系统管理',system)
    return '<aside class=sidebar>'+out+'</aside>'

def topbar(p, view):
    # 模块导航统一放在侧栏，顶栏只保留搜索与组卷入口（避免与侧栏条目重复、显得“拆成两个”）
    nav=('<span class=topbar-right>'
         '<form class=topbar-q action="/" method=get><input type=hidden name=view value=search>'
         '<input type=text name=key placeholder="输入题号、关键词或数学题干…" autocomplete=off>'
         '<button type=submit>搜索</button></form>'
         '<a class="topbar-link paper-entry" href="/?view=paper">组卷工作台<span id=nav-paper-count class=nav-badge hidden>0</span></a>'
         '</span>')
    return ('<header><span class=seal>题</span><strong>MathArchive · 本地题库</strong>'
            '<span class=topbar-status>实时数据库</span>'
            '<span class=topbar-gap></span>'+nav+'</header>')

def footer(c, view):
    ver=sha='—'
    row=c.execute("select key,value from meta where key in ('built_at','manifest_sha256')").fetchall()
    vals={r[0]:r[1] for r in row}
    if 'built_at' in vals:ver=vals['built_at']
    if 'manifest_sha256' in vals:sha=vals['manifest_sha256'][:8]
    off={'tags':'标签字典.html','source':'来源索引.html','goal':'教学目标.html',
         'lectures':'讲义索引.html','search':'题库检索.html','learning':'学生错题.html',
         'paper':'PDF导出.html'}.get(view)
    lnk='<a href="/open-offline?view='+view+'">打开独立网页 ↗</a>' if off else ''
    return ('<footer class=navfoot><span>实时数据库 · 数据版本 <b>'+e(ver)+'</b>（'+e(sha)+'）</span>'
            '<a href="/?view=health">数据健康</a>'+lnk+
            '<span class=sp></span><span>独立网页可离线双击使用；本页数据来自实时数据库</span></footer>')

def detail(c,p):
    q=p.get('qid','');row=c.execute('select * from question where qid=?',(q,)).fetchone()
    if not row:return '<p>找不到该题。</p>'
    out='<h1>题目 '+e(q)+'</h1><article>'+tex_block('题目正文',row['content'] or '','content',q,note='编译版为本地公式渲染；完整文档请下载原件或查看对应 PDF。')+'<p>来源　'+e(row['origin_text'])+'</p>'
    out+='　'.join(link(t[0],tag=t[0]) for t in c.execute('select tag from question_tag where qid=?',(q,)))+'</article>'
    asset_labels={'png':'当前题图','pdf_crop':'题干原件（编译版 PDF 裁片）','pdf_answer_crop':'答案/解答原件（编译版 PDF 裁片）','old_tex':'历史 TeX 原件'}
    for a in c.execute('select asset_id,kind,rel_path from asset where qid=?',(q,)):
        url='/asset?'+urlencode({'id':a[0]})
        if a[1]=='png':
            out+='<article><b>当前题图</b><br><img alt="当前题图" src="'+url+'"></article>'
        else:
            out+='<article><a href="'+url+'">'+e(asset_labels.get(a[1],a[1]))+'</a> · '+e(a[2])+'</article>'
    for r in c.execute('select kind,text from text_source where qid=? order by kind',(q,)):
        label={'old':'历史旧版原文','stem_pdf':'PDF 题干文本','tex':'现行 TeX','answer':'答案','answer_tex':'答案 TeX'}.get(r[0],r[0])
        if r[0]=='answer':
            out+='<details><summary>答案</summary><pre>'+e(r[1])+'</pre></details>'
        else:
            out+=tex_block(label,r[1] or '',r[0],q,note=('编译版为行内公式渲染；完整文档请下载原件。' if r[0]=='old' else ''))
    for r in c.execute('select l.lecture_id,l.name,i.pos from lecture_item i join lecture l using(lecture_id) where i.qid=? order by l.lecture_id,i.row_no',(q,)):
        out+='<p>'+link(r[1] or r[0],view='lectures',lecture=r[0])+' · 第 '+e(r[2])+' 项</p>'
    goals=[r for r in c.execute("select g.unit,g.code,g.description||(case when g.is_current=0 then '（历史）' else '' end) from question_goal qg join goal g on g.code=qg.code where qg.qid=? and qg.valid=1 order by g.unit,g.code",(q,))]
    if goals:out+='<article><b>教学目标</b>'+''.join('<p>'+e(u)+' · '+e(c)+'　'+e(d)+'</p>' for u,c,d in goals)+'</article>'
    for v,kind in c.execute('select version_no,kind from question_version where qid=? order by version_no',(q,)):
        out+='<p>'+link('对照历史档案 · '+kind,view='compare',qid=q,version=v)+'</p>'
    notes={'000001':'（演示勘误）历史旧稿曾把集合 B 写为 {x | y=√(x-4)}，与现行题干不符，已按现行版修正。','000002':'（演示勘误）历史旧稿曾将左焦点误写为右焦点坐标，本版已改正，仅作勘误展示。','000003':'（演示勘误）历史旧稿分布列中 X=1 与 X=2 的概率曾颠倒，现行解答已勘正。'}
    return select_button(q)+out+('<article>独立审计勘误　'+notes[q]+'</article>' if q in notes else '')
def lecture_original(lecture):
    """解析讲义原件 PDF：直接文件 → 数据库/讲义原件 → 讲义原件对应.json（并入其他 G 文件时返回起始页）。"""
    direct=ROOT/'题目'/f'{lecture}.pdf'
    if direct.is_file():return direct,0,True
    alt=ROOT/'数据库'/'讲义原件'/f'{lecture}.pdf'
    if alt.is_file():return alt,0,True
    mapf=Path(PATHS['objectives']).parent/'讲义原件对应.json'
    if mapf.is_file():
        m=json.loads(mapf.read_text(encoding='utf-8'))
        if lecture in m:
            name,page0=m[lecture]
            p=ROOT/'题目'/name
            if not p.is_file():p=ROOT/'数据库'/'讲义原件'/name
            if p.is_file():return p,page0,False
    return None,None,None

def browse(c,p):
    view=p.get('view','search' if p else 'home');page=int(p.get('page',1))
    if not 1<=page<=40001:raise ValueError('页码无效')
    if view in ('home','offline','maintenance'):
        import home
        if view=='home':return home.home(c,link)
        return home.offline() if view=='offline' else home.maintenance()
    if view=='research':
        import research
        return research.render(p,link)
    if view in ('history','compare'):
        import archives
        return archives.catalog(c,p,page,paging,link) if view=='history' else archives.compare(c,p,link)
    if view=='learning':
        import learning
        return learning.render(c,p,page,paging,link,select_button)
    if view=='search':return question_list(c,p)
    if view=='detail':return detail(c,p)
    if view=='lecture-print':
        from lectures import ordered
        lecture = p.get('lecture','')
        sequence = [(row[0],row[2]) for row in ordered(c,lecture)]
        if not sequence:return '<h1>找不到这份讲义</h1>'
        return ('<h1>导出讲义 · '+e(lecture)+'</h1><p>'+str(len(sequence))+' 个条目 · '
                +link('返回讲义',view='lectures',lecture=lecture)+'</p>'
                +'<div class=paper-bar><strong>讲义导出</strong><span class=hint id=paper-count data-fixed=1>共 '+str(len(sequence))+' 题</span><span class=spacer></span>'
                +'<button id=prepare class=primary data-lecture="'+e(lecture)+'" data-sequence="'+e(json.dumps(sequence,ensure_ascii=False))+'">载入 PDF 导出设置</button></div>'
                +'<p role=status id=paper-status></p><section id=engine></section>')
    if view=='paper':return ('<div class=paper-bar><strong>组卷工作台</strong><span class=hint id=paper-count role=status>已选 0 题</span><span class=spacer></span>'
                             +'<button type=button id=clear-paper class=secondary>清空试卷</button>'
                             +'<button id=prepare class=primary>载入 PDF 导出设置</button></div>'
                             +'<section id=selection></section><p role=status id=paper-status></p><section id=engine></section>')
    if view=='tags':return render_tags(c,p)
    if view=='lectures':
        if p.get('lecture'):
            from lectures import ordered
            offset = (page-1)*50
            sequence = ordered(c,p['lecture'])
            data = sequence[offset:offset+51]
            items=[link(r[0],view='detail',qid=r[0])+'　'+e(r[1])+'　'+e(r[2])+'　'+e(r[3]) for r in data[:50]];title=p['lecture']
            action = link('导出这份讲义',view='lecture-print',lecture=p['lecture'])
            lecture_goals=''
            lg=[r for r in c.execute('select g.unit,g.code,g.description from lecture_goal lg join goal g on g.code=lg.code where lg.lecture_id=? and lg.valid=1 order by g.unit,g.code',(p['lecture'],))]
            if lg:lecture_goals='<article><b>课时目标</b>'+''.join('<p>'+e(u)+' · '+e(c)+'　'+e(d)+'</p>' for u,c,d in lg)+'</article>'
            lf,lp,ldir=lecture_original(p['lecture'])
            if lf:
                label='查看原版 PDF' if ldir else f'查看原版 PDF（{lf.name}，自第 {lp+1} 页起）'
                lecture_goals+='<article><b>讲义原件（编译版）</b><p><a href="/lecture-pdf?lecture='+e(p['lecture'])+'">'+label+'</a>　<small>本讲义为原件文档，无独立 TeX 源；各题 TeX 见题目详情。</small></p></article>'
            return '<h1>'+e(title)+'</h1>'+lecture_goals+action+''.join('<article>'+item+'</article>' for item in items)+paging(p,page,len(data)>50)
        return render_lectures(c,p)
    if view=='source':return render_source(c,p)
    if view=='goal':return render_goal(c,p)
    if view=='health':
        import health
        return health.render(c,p,page,link,paging,root=ROOT)
    raise ValueError('页面不存在')
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_bytes(self,data,ctype,status=200):
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':return self.send_error(403)
        url=urlsplit(self.path);p={k:v[0] for k,v in parse_qs(url.query).items()}
        try:
            with closing(connect()) as c:
                from relations import INDEX
                c.execute('attach database ? as idx',(INDEX.as_uri()+'?mode=ro',))
                c.execute('begin')
                if url.path=='/ready':
                    c.execute('select qid from question limit 1').fetchone()
                    self.send_response(200)
                    self.send_header('Content-Type','text/plain')
                    self.send_header('Access-Control-Allow-Origin','*')
                    self.send_header('Content-Length',str(len(self.server.identity)))
                    self.end_headers()
                    self.wfile.write(self.server.identity.encode())
                    return
                if url.path=='/open-offline':
                    off_map={'tags':'标签字典.html','source':'来源索引.html','goal':'教学目标.html',
                             'lectures':'讲义索引.html','search':'题库检索.html','learning':'学生错题.html',
                             'paper':'PDF导出.html'}
                    fname=off_map.get(p.get('view',''))
                    if not fname:return self.send_error(404)
                    pub=Path(PATHS['publish'])
                    target=pub/fname
                    if not target.is_file():return self.send_error(404,'离线文件不存在')
                    import os
                    os.startfile(str(target))
                    return self.send_bytes(('已打开 '+e(fname)+'（本机默认浏览器）。').encode('utf-8'),'text/plain;charset=utf-8')
                if url.path=='/research-chart':
                    from research import study_chart
                    result = study_chart(p.get("key"),p.get("version"))
                    if result is None:
                        return self.send_error(404)
                    return self.send_bytes(result[0],result[1])
                if url.path=='/research-paper':
                    folder=Path(os.environ.get('KJ_RESEARCH',str(APP.parent/'研究成果')))/'论文'
                    if not (folder/'manifest.json').is_file() or not (folder/'论文.pdf').is_file():
                        return self.send_error(404,'Paper unavailable')
                    content=(folder/'论文.pdf').read_bytes()
                    if hashlib.sha256(content).hexdigest()!=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))['pdf']:
                        return self.send_error(409,'Paper version mismatch')
                    return self.send_bytes(content,'application/pdf')
                if url.path=='/katex.js':
                    return self.send_bytes(PATHS['math_script'].read_bytes(),'text/javascript;charset=utf-8')
                if url.path=='/math.js':
                    return self.send_bytes((APP/'math.js').read_bytes(),'text/javascript;charset=utf-8')
                if url.path=='/paper.js':
                    return self.send_bytes((APP/'paper.js').read_bytes(),'text/javascript;charset=utf-8')
                if url.path=='/pdf-engine':
                    src=APP/'pdf_engine'
                    def script(name):
                        body=(src/name).read_text('utf-8').replace('</script','<\\/script')
                        return '<script>'+body+'</script>'
                    template=(src/'导出表单.html.in').read_text('utf-8')
                    template=template.replace('<!--FORM_STYLE-->','<style>'+(src/'form.css').read_text('utf-8')+'</style>')
                    template=template.replace('<!--LAYOUT_FIELDS-->',(src/'排版设置.html.in').read_text('utf-8'))
                    runtime=''.join([script('numbering.js'),script('vendor/jspdf-4.2.0.umd.min.js'),
                        script('vendor/pdf-lib.min.js'),
                        '<script>window.KJ_EXPRESSION='+json.dumps(p.get('expression',''),ensure_ascii=False)+';</script>',
                        '<script>window.KJ_VERSION='+json.dumps(p.get('version','current'))+';</script>',
                        script('live-data.js'),script('originals.js'),script('pdf.js'),script('export.js')])
                    template=template.replace('<!--EXPORT_RUNTIME-->',runtime)
                    template=template.replace('<!--FORM_SCRIPT-->',script('form.js'))
                    return self.send_bytes(template.encode('utf-8'),'text/html;charset=utf-8')
                if url.path=='/pdf-bank':
                    import pdf_engine_data
                    try:
                        payload=pdf_engine_data.build_payload(c,p.get('expression',''),p.get('version','current'))
                    except ValueError as ve:
                        return self.send_bytes(json.dumps({'error':str(ve)},ensure_ascii=False).encode('utf-8'),'application/json;charset=utf-8',400)
                    except pdf_engine_data.ManifestDriftError:
                        return self.send_bytes(json.dumps({'error':'数据版本漂移：题库刚完成更新，请刷新页面后重试'},ensure_ascii=False).encode('utf-8'),'application/json;charset=utf-8',503)
                    except pdf_engine_data.ExportConflictError:
                        return self.send_bytes(json.dumps({'error':'导出冲突：请稍后重试'},ensure_ascii=False).encode('utf-8'),'application/json;charset=utf-8',503)
                    return self.send_bytes(json.dumps(payload,ensure_ascii=False).encode('utf-8'),'application/json;charset=utf-8')
                if url.path=='/pdf-original':
                    import pdf_engine_data
                    return self.send_bytes(pdf_engine_data.resolve_book(p.get('book','')).read_bytes(),'application/pdf')
                if url.path=='/tex':
                    qid=p.get('qid','');kind=p.get('kind','')
                    if kind=='content':
                        row=c.execute('select content from question where qid=?',(qid,)).fetchone()
                        if not row:return self.send_error(404)
                        data=(row[0] or '').encode('utf-8');fname=qid+'.tex'
                    elif kind=='old':
                        v=int(p.get('version','0'))
                        row=c.execute('select kind,asset_id from question_version where qid=? and version_no=?',(qid,v)).fetchone()
                        if not row:return self.send_error(404)
                        asset_id=row[1];rel=None
                        if not asset_id and row[0]=='old_2022':
                            matches=c.execute("select asset_id,rel_path from asset where qid=? and kind='old_tex'",(qid,)).fetchall()
                            versions=c.execute("select count(*) from question_version where qid=? and kind='old_2022'",(qid,)).fetchone()[0]
                            if versions==1 and len(matches)==1:asset_id,rel=matches[0]
                        if asset_id and rel is None:
                            rel=c.execute("select rel_path from asset where asset_id=? and qid=? and kind='old_tex'",(asset_id,qid)).fetchone()
                            rel=rel[0] if rel else None
                        if not rel:return self.send_error(404)
                        path=(ORIG/rel).resolve()
                        if not path.is_relative_to(ORIG.resolve()) or not path.is_file():return self.send_error(404)
                        raw=path.read_bytes()
                        for enc in ('utf-8-sig','gb18030'):
                            try:data=raw.decode(enc).encode('utf-8');break
                            except UnicodeDecodeError:continue
                        else:data=raw
                        fname=f'{qid}.v{v}.tex'
                    else:
                        if kind not in ('tex','answer_tex','stem_pdf','answer'):return self.send_error(404)
                        row=c.execute('select text from text_source where qid=? and kind=?',(qid,kind)).fetchone()
                        if not row:return self.send_error(404)
                        data=(row[0] or '').encode('utf-8');fname=f'{qid}.{kind}.tex'
                    self.send_response(200)
                    self.send_header('Content-Type','text/plain;charset=utf-8')
                    self.send_header('Content-Disposition','attachment; filename="'+fname+'"')
                    self.send_header('Content-Length',str(len(data)))
                    self.end_headers();self.wfile.write(data)
                    return
                if url.path=='/lecture-pdf':
                    lecture=p.get('lecture','')
                    if not re.fullmatch(r'[GHK]\d{8}',lecture):return self.send_error(404)
                    path,page0,direct=lecture_original(lecture)
                    if not path:return self.send_error(404)
                    return self.send_bytes(path.read_bytes(),'application/pdf')
                if url.path=='/question-image':
                    asset=c.execute("select asset_id from asset where kind='png' and qid=?",(p.get('qid',''),)).fetchone()
                    if not asset:return self.send_error(404)
                    p['id']=asset[0]
                if url.path in ('/asset','/question-image'):
                    r=c.execute('select kind,rel_path from asset where asset_id=?',(p.get('id',''),)).fetchone()
                    if not r:return self.send_error(404)
                    root=PATHS['images'] if r[0]=='png' else ORIG
                    rel=Path(r[1])
                    if r[0]=='png':
                        head = tuple(rel.parts[:2]) if len(rel.parts) >= 2 else tuple(rel.parts[:1])
                        if head not in {('timu_images',), ('题目图片',), ('assets', 'question_images')}:return self.send_error(404)
                        rel = Path(*rel.parts[2:]) if head == ('assets', 'question_images') else Path(*rel.parts[1:])
                    path=(root/rel).resolve()
                    if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in {'.png','.pdf','.tex'} or not path.is_file():return self.send_error(404,'Material unavailable')
                    return self.send_bytes(path.read_bytes(),{'.png':'image/png','.pdf':'application/pdf','.tex':'text/plain;charset=utf-8'}[path.suffix.lower()])
                if url.path!='/':return self.send_error(404)
                if p.get('view') in ('tags','source','goal','lectures','wrong') and 'lecture' not in p:
                    from offline_serve import serve as ov_serve, page_size as ov_size
                    self.send_response(200)
                    self.send_header('Content-Type','text/html;charset=utf-8')
                    self.send_header('Content-Length',str(ov_size(p['view'])))
                    self.send_header('Cache-Control','no-store')
                    self.end_headers()
                    ov_serve(self.wfile,p['view'],wrapped=True)
                    return
                view=p.get('view','home')
                body=browse(c,p)
                self.send_bytes(('<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>MathArchive 本地题库</title><link rel="icon" href="data:,"><style>'+STYLE+'</style>'+topbar(p,view)+'<div class=layout>'+sidebar(c,p,view)+'<main class=content>'+body+'</main></div>'+footer(c,view)+'<script src=/katex.js></script><script src=/math.js></script><script src=/paper.js></script><script>document.addEventListener("click",function(ev){var b=ev.target.closest(".qid");if(!b)return;var t=b.dataset.q;if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t)}else{var ta=document.createElement("textarea");ta.value=t;document.body.appendChild(ta);ta.select();document.execCommand("copy");ta.remove()}b.textContent="已复制";setTimeout(function(){b.textContent=t},900)});(function(){var tg=document.getElementById("view-toggle");if(!tg)return;var apply=function(mode){document.body.dataset.view=mode;tg.textContent=(mode==="list"?"列表视图":"卡片视图")};apply(localStorage.getItem("kj-view")==="list"?"list":"card");tg.addEventListener("click",function(){var m=document.body.dataset.view==="list"?"card":"list";apply(m);localStorage.setItem("kj-view",m)})})();(function(){function applyOv(){var inp=document.querySelector(".ov-filter");if(!inp)return;var q=inp.value.trim();document.querySelectorAll(".ov-card,.ov-kcard").forEach(function(card){card.classList.toggle("hide",!!q&&card.textContent.indexOf(q)<0)});document.querySelectorAll(".ov-block,.ov-unit,.ov-cat").forEach(function(sec){var cards=sec.querySelectorAll(".ov-card,.ov-kcard");if(!cards.length)return;var vis=!q||Array.prototype.some.call(cards,function(x){return !x.classList.contains("hide")});sec.classList.toggle("hide",!vis)});document.querySelectorAll(".ov-group").forEach(function(g){var secs=g.querySelectorAll(".ov-unit,.ov-cat");if(!secs.length)return;var vis=!q||Array.prototype.some.call(secs,function(x){return !x.classList.contains("hide")});g.classList.toggle("hide",!vis)})}document.addEventListener("input",function(ev){if(ev.target.classList&&ev.target.classList.contains("ov-filter"))applyOv()})})();</script></html>').encode(),'text/html;charset=utf-8')
        except ValueError:self.send_error(400,'Invalid input')
        except FileNotFoundError:self.send_error(404,'Material unavailable')
        except sqlite3.Error:self.send_error(503,'Database unavailable')
        except Exception as ex:
            import pdf_engine_data
            if isinstance(ex,pdf_engine_data.ManifestDriftError):
                return self.send_error(503,'Data version drift')
            if isinstance(ex,pdf_engine_data.ExportConflictError):
                return self.send_error(503,'Export conflict, retry')
            raise

def _warm_pdf_cache():
    """后台预热 PDF 引擎数据缓存（公式排版、讲义目标扫描、字体子集）。"""
    try:
        import pdf_engine_data
        started=time.time()
        with closing(connect()) as c:
            first = c.execute("select qid from question order by qid limit 1").fetchone()
            pdf_engine_data.build_payload(c, first[0] if first else '')
        print('pdf-bank 预热完成',round(time.time()-started,1),'秒',flush=True)
    except Exception as ex:
        print('pdf-bank 预热失败：',repr(ex),flush=True)


def _warm_offline_live():
    """后台预热六页实时数据构建器（重页 wrong/search 首次请求才构建会卡很久）。"""
    try:
        import offline_live, offline_serve
        started=time.time()
        for page in ('tags','source','goal','lectures','search','wrong'):
            t0=time.time()
            data=offline_serve.live_json(page)
            print(f'offline-live 预热 {page}: {len(data)}B {round(time.time()-t0,1)}s',flush=True)
        print('offline-live 预热完成',round(time.time()-started,1),'秒',flush=True)
    except Exception as ex:
        print('offline-live 预热失败：',repr(ex),flush=True)
offline_serve.init(ROOT/'独立网页')
try:
    import offline_live, offline_serve as _os
    _os.set_live_builder('tags', offline_live.build_tags)
    _os.set_live_builder('source', offline_live.build_source)
    _os.set_live_builder('goal', offline_live.build_goal)
    _os.set_live_builder('lectures', offline_live.build_lectures)
    _os.set_live_builder('search', offline_live.build_search)
    _os.set_live_builder('wrong', offline_live.build_wrong)
except Exception as ex:
    print('offline-live 构建器注册失败：', repr(ex), flush=True)
threading.Thread(target=_warm_pdf_cache,daemon=True).start()
threading.Thread(target=_warm_offline_live,daemon=True).start()
