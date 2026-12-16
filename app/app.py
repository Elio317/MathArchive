"""MathArchive 本地题库服务。演示数据库仅以只读方式打开。"""
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
import argparse, csv, hashlib, json, mimetypes, os, re, sqlite3, threading, time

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
    page=int(p.get('page','1'));offset=(page-1)*25
    if not 0<=offset<=1000000:raise ValueError('页码无效')
    order='desc' if p.get('order')=='desc' else 'asc'
    rows=c.execute('select q.qid,q.content,q.origin_text from question q '+('where '+' and '.join(where) if where else '')+' order by q.qid '+order+' limit 26 offset ?',[*binds,offset]).fetchall()
    displayed=rows[:25]
    total=c.execute('select count(*) from question').fetchone()[0]
    def stat_n(sql,args=()):return c.execute(sql,args).fetchone()[0]
    stats=[(f'{total:,}','题目总数'),(str(stat_n('select count(distinct name) from idx.source')),'来源'),
           (str(stat_n('select count(*) from lecture')),'讲义'),(str(stat_n('select count(*) from tag')),'标签')]
    ucols=[r[0] for r in c.execute("select name from pragma_table_info('usage_record')") if r[0]!='qid']
    if ucols:stats.append((f'{stat_n("select count(distinct "+ucols[0]+") from usage_record"):,}','使用班级'))
    def options(choices,value):return ''.join(f'<option value="{k}" '+('selected' if k==value else '')+'>'+e(v)+'</option>' for k,v in choices.items())
    body=('<div class=hero><div><div class=kicker>KJ MATH · 题库</div><h2 class=title>题库条件检索</h2>'
          '<p class=lede>'+e(f'当前题库 {total:,} 题 · 题号 / 关键词 / 标签 / 来源 / 教学目标组合筛选；点击题号可复制，展开卡片查看原文与命中。')+'</p>'
          '<div class=stats>'+''.join('<div class=stat><b>'+e(a)+'</b><span>'+e(b)+'</span></div>' for a,b in stats)+'</div></div></div>')
    body+='<section class=panel><div class=panel-head><h3>检索条件</h3><div class=hint>组合筛选 · 题号排序</div></div><div class=conds><form>'
    body+='<input name=q aria-label="题号或关键词" placeholder="输入题号或关键词" value="'+e(key)+'"><select aria-label="检索范围" name=kind>'+options({'all':'全部来源',**labels},kind)+'</select><select aria-label="题号排序" name=order>'+options({'asc':'题号升序','desc':'题号降序'},order)+'</select>'
    for field,label in (('tag','标签'),('source','来源'),('goal','教学目标')):
        if p.get(field):body+='<input type=hidden name='+field+' value="'+e(p[field])+'"><span class="chip hit">'+e(label)+' · '+e(p[field])+'</span>'
    body+='<button>检索</button></form></div></section>'
    ids=[r['qid'] for r in displayed]
    tags={};lecs={};uses={}
    if ids:
        marks=','.join('?' for _ in ids)
        for qid,tag in c.execute(f'select qid,tag from question_tag where qid in ({marks}) order by tag',ids):
            tags.setdefault(qid,[]).append(tag)
        for qid,lid,name in c.execute(f'select i.qid,l.lecture_id,l.name from lecture_item i join lecture l on l.lecture_id=i.lecture_id where i.qid in ({marks}) order by l.lecture_id,i.row_no',ids):
            lecs.setdefault(qid,[]).append(name or lid)
        if ucols:
            for qid,u in c.execute(f'select qid,{ucols[0]} from usage_record where qid in ({marks})',ids):
                uses.setdefault(qid,set()).add(u)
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
        if meta:body+='<div class=qmeta>'+'<span>·</span>'.join(meta)+'</div>'
        body+='</article>'
    if rows:body+='<div class=pager>'+paging(p,page,len(rows)>25)+'</div>'
    else:body+='<div class=empty>没有找到符合条件的题目。</div>'
    return body
def select_button(qid):
    return '<button type=button class="btn secondary small" data-select="'+e(qid)+'">加入试卷</button>'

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
    notes={'900001':'（演示勘误）历史旧稿曾把集合 B 写为 {x | y=√(x-4)}，与现行题干不符，已按现行版修正。',
           '900002':'（演示勘误）历史旧稿曾将左焦点误写为右焦点坐标，本版已改正，仅作勘误展示。',
           '900003':'（演示勘误）历史旧稿分布列中 X=1 与 X=2 的概率曾颠倒，现行解答已勘正。'}
    return select_button(q)+out+('<article>独立审计勘误　'+notes[q]+'</article>' if q in notes else '')
def lecture_original(lecture):
    """解析讲义原件 PDF：直接文件 → 数据库/讲义原件 → 讲义原件对应.json（并入其他 G 文件时返回起始页）。"""
    direct=ROOT/'题目'/f'{lecture}.pdf'
    if direct.is_file():return direct,0,True
    alt=ROOT/'database'/'讲义原件'/f'{lecture}.pdf'
    if not alt.is_file():alt=ROOT/'数据库'/'讲义原件'/f'{lecture}.pdf'
    if alt.is_file():return alt,0,True
    mapf=Path(PATHS['objectives']).parent/'讲义原件对应.json'
    if mapf.is_file():
        m=json.loads(mapf.read_text(encoding='utf-8'))
        if lecture in m:
            name,page0=m[lecture]
            p=ROOT/'题目'/name
            if not p.is_file():p=ROOT/'database'/'讲义原件'/name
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
    if view=='tags':
        data=c.execute('select tag,count(*) from question_tag group by tag order by tag limit 51 offset ?',((page-1)*50,)).fetchall()
        items=[link(r[0],tag=r[0])+'　'+str(r[1])+' 题' for r in data[:50]];title='标签字典'
    elif view=='lectures':
        if p.get('lecture'):
            from lectures import ordered
            offset = (page-1)*50
            sequence = ordered(c,p['lecture'])
            data = sequence[offset:offset+51]
            items=[link(r[0],view='detail',qid=r[0])+'　'+e(r[1])+'　'+e(r[2])+'　'+e(r[3]) for r in data[:50]];title=p['lecture']
        else:
            data=c.execute('select lecture_id,name from lecture order by lecture_id limit 51 offset ?',((page-1)*50,)).fetchall()
            items=[link(r[0]+'　'+(r[1] or ''),view='lectures',lecture=r[0]) for r in data[:50]];title='讲义索引'
    elif view in ('source','goal'):
        if view=='source':
            sql='select name,name,count(*) from idx.source group by name order by name'
        else:
            sql="select g.code,g.unit||' · '||g.code||' · '||g.description||(case when g.is_current=0 then '（历史）' else '' end),(select count(*) from question_goal qg where qg.code=g.code and qg.valid=1) from goal g order by g.code"
        data=c.execute(sql+' limit 51 offset ?',((page-1)*50,)).fetchall()
        items=[link(r[1],**{view:r[0]})+'　'+str(r[2])+' 题' for r in data[:50]];title='来源索引' if view=='source' else '教学目标'
    elif view=='health':
        import health
        return health.render(c,p,page,link,paging,root=ROOT)
    else: raise ValueError('页面不存在')
    action = ''
    if view=='lectures' and p.get('lecture') and sequence:
        action = link('导出这份讲义',view='lecture-print',lecture=p['lecture'])
    lecture_goals=''
    if view=='lectures' and p.get('lecture'):
        lg=[r for r in c.execute('select g.unit,g.code,g.description from lecture_goal lg join goal g on g.code=lg.code where lg.lecture_id=? and lg.valid=1 order by g.unit,g.code',(p['lecture'],))]
        if lg:lecture_goals='<article><b>课时目标</b>'+''.join('<p>'+e(u)+' · '+e(c)+'　'+e(d)+'</p>' for u,c,d in lg)+'</article>'
        lf,lp,ldir=lecture_original(p['lecture'])
        if lf:
            label='查看原版 PDF' if ldir else f'查看原版 PDF（{lf.name}，自第 {lp+1} 页起）'
            lecture_goals+='<article><b>讲义原件（编译版）</b><p><a href="/lecture-pdf?lecture='+e(p['lecture'])+'">'+label+'</a>　<small>本讲义为原件文档，无独立 TeX 源；各题 TeX 见题目详情。</small></p></article>'
    return '<h1>'+e(title)+'</h1>'+lecture_goals+action+''.join('<article>'+item+'</article>' for item in items)+paging(p,page,len(data)>50)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_bytes(self,data,ctype,status=200):
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':return self.send_error(403)
        url=urlsplit(self.path);p={k:v[0] for k,v in parse_qs(url.query).items()}
        try:
            with closing(connect()) as c:
                from relations import INDEX, build
                if not INDEX.exists():
                    build()
                c.execute('attach database ? as idx',(INDEX.as_uri()+'?mode=ro',))
                c.execute('begin')
                if url.path=='/ready':
                    c.execute('select qid from question limit 1').fetchone()
                    return self.send_bytes(self.server.identity.encode(),'text/plain')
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
                        if rel.parts[:1] not in {('timu_images',),('题目图片',)}:return self.send_error(404)
                        rel=Path(*rel.parts[1:])
                    path=(root/rel).resolve()
                    if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in {'.png','.pdf','.tex'} or not path.is_file():return self.send_error(404,'Material unavailable')
                    return self.send_bytes(path.read_bytes(),{'.png':'image/png','.pdf':'application/pdf','.tex':'text/plain;charset=utf-8'}[path.suffix.lower()])
                if url.path!='/':return self.send_error(404)
                nav=''.join(link(label,view=v) for v,label in [('home','首页'),('search','检索'),('tags','标签'),('source','来源'),('goal','教学目标'),('lectures','讲义'),('paper','组卷工作台'),('learning','学习档案'),('history','历史档案'),('research','统计研究'),('health','数据健康'),('maintenance','系统维护')])
                body=browse(c,p)
                self.send_bytes(('<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>数学题库（演示版）</title><link rel="icon" href="data:,"><style>'+STYLE+'</style><header><span class=seal>题</span><strong>数学题库（演示版）</strong><nav>'+nav+'</nav></header><main>'+body+'</main><script src=/katex.js></script><script src=/math.js></script><script src=/paper.js></script><script>document.addEventListener("click",function(ev){var b=ev.target.closest(".qid");if(!b)return;var t=b.dataset.q;if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t)}else{var ta=document.createElement("textarea");ta.value=t;document.body.appendChild(ta);ta.select();document.execCommand("copy");ta.remove()}b.textContent="已复制";setTimeout(function(){b.textContent=t},900)});</script></html>').encode(),'text/html;charset=utf-8')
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
            row=c.execute("select qid from question order by rowid limit 1").fetchone()
            if row is None:
                return
            pdf_engine_data.build_payload(c,row[0])
        print('pdf-bank 预热完成',round(time.time()-started,1),'秒',flush=True)
    except Exception as ex:
        print('pdf-bank 预热失败：',repr(ex),flush=True)
threading.Thread(target=_warm_pdf_cache,daemon=True).start()
