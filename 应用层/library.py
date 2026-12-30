"""Private local library. All official facts come from the read-only access layer."""
import json,re,random,sqlite3,secrets,contextlib,datetime,math
from pathlib import Path
from collections import Counter,defaultdict
from 讲义排版引擎.engine import formal_tag
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse,Response
from 统一数据访问层 import session
from 统一数据访问层.bank import qid,source_display
from 统一数据访问层.浏览 import browse,student_topics,tags_for,tag_relations

import texview
router=APIRouter()
router.include_router(texview.router)
HERE=Path(__file__).resolve().parent
def install(app,expand_ids,draft_api):
    global expand,lecture_draft
    expand,lecture_draft=expand_ids,draft_api
    app.include_router(router)
PERSONAL=HERE.parent/'个人数据.sqlite'
@router.get('/library')
def home():return FileResponse(HERE/'static/library.html')

def pages(fn,*a,**kw):
    if fn.__name__ in ('catalog','search','paper','lecture'):
        yield from fn.__self__.collect(fn,*a,**kw)
        return
    n=0
    while n is not None:
        d=fn(*a,**kw,limit=100,offset=n)
        yield from d['items']
        n=d['next']

def checked(ids,cap=5000):
    if not isinstance(ids,list) or len(ids)>cap:raise ValueError('题单过长或格式无效')
    return [qid(q) for q in ids]

def string(s,n=100):
    if not isinstance(s,str) or len(s)>n:raise ValueError('文字过长或格式无效')
    return s.strip()

@contextlib.contextmanager
def private(write=False):
    with contextlib.closing(sqlite3.connect(PERSONAL,timeout=6)) as c:
        c.row_factory=sqlite3.Row
        c.executescript("""
        create table if not exists note(q text primary key,body text not null,stars integer,correct text);
        create table if not exists favorite(folder text,q text,primary key(folder,q));
        create table if not exists history(q text primary key,at text);
        create table if not exists draft(id text,rev integer,title text,at text,payload text,primary key(id,rev));
        create table if not exists preset(title text primary key,payload text);""")
        with c:
            c.execute('begin immediate' if write else 'begin')
            yield c

def now():return datetime.datetime.now().isoformat(timespec='seconds',sep=' ')
def note(c,q):
    r=c.execute('select * from note where q=?',(q,)).fetchone()
    return dict(r or {})|dict(folders=[v[0] for v in c.execute('select folder from favorite where q=? order by folder',(q,))])

@router.get('/api/library/mine')
def mine():
    with private() as c:
        folders=defaultdict(list)
        for row in c.execute('select * from favorite order by rowid desc'):folders[row[0]].append(row[1])
        return dict(folders=folders,notes=[dict(x) for x in c.execute('select * from note order by q')],
                    history=[x[0] for x in c.execute('select q from history order by rowid desc limit 150')],
                    drafts=[dict(x) for x in c.execute('select id,rev,title,at from draft order by rowid desc')],
                    presets=[dict(title=t,data=json.loads(y)) for t,y in c.execute('select * from preset order by title')])

@router.post('/api/library/save')
def save(d:dict):
    action=d.get('action')
    with private(True) as c:
        if action=='clearHistory':c.execute('delete from history')
        elif action=='preset':
            title=string(d['title'])
            if not title:raise ValueError('请填写筛选名称')
            if d.get('remove'):c.execute('delete from preset where title=?',(title,))
            else:c.execute('insert or replace into preset values(?,?)',(title,json.dumps(d['data'])))
        elif action=='folder':
            folder=string(d['folder'],60)
            if not folder:raise ValueError('请填写收藏夹名')
            ids=checked(d['ids'])
            c.executemany('delete from favorite where folder=? and q=?' if d.get('remove') else
                'insert or ignore into favorite values(?,?)',[(folder,q) for q in ids])
        elif action=='note':
            q=qid(d['q']);stars=d.get('stars',0)
            if type(stars)!=int or not 0<=stars<=5:raise ValueError('评分无效')
            values=string(d['body'],8000),stars,string(d['correct'],8000)
            c.execute('delete from note where q=?',(q,))
            if any(values):c.execute('insert into note values(?,?,?,?)',(q,*values))
        elif action=='visit':
            c.execute('insert or replace into history values(?,?)',(qid(d['q']),now()))
        elif action=='draft':
            title=string(d['title'],120)
            if not title:raise ValueError('请填写试卷名称')
            sections=d.get('sections')
            if not sections and d.get("expr"):
                value=string(d["expr"],60000)
                if re.fullmatch("[a-zA-Z][0-9]{8}",value):
                    sections=[dict(title=t,qids=qs) for t,qs in lecture_draft({"expr":value})["parts"] if qs]
                else:sections=[dict(title="",qids=expand(value))]
            if not isinstance(sections,list) or len(sections)>500:raise ValueError('请检查板块')
            parts=[dict(title=string(s['title'],120),qids=checked(s['qids'])) for s in sections if isinstance(s,dict) and 'title' in s and 'qids' in s]
            if len(parts)!=len(sections) or any(not s['qids'] for s in parts) or not 1<=sum(len(s['qids']) for s in parts)<=5000:
                raise ValueError('每个板块要有题目，全卷限 1 至 5000 题次')
            ids=[q for part in parts for q in part['qids']]
            with session(data_only=True) as b:
                missing=set(ids)-{r['qid'] for r in browse(b,within=ids)}
                if missing:raise ValueError('题号不存在 · '+','.join(sorted(missing)[:6]))
            opts=d.get('options',{})
            if not isinstance(opts,dict):raise ValueError('设置格式错误')
            key=d.get('id') or secrets.token_hex(12)
            if not re.fullmatch('[0-9a-f]{24}',key):raise ValueError('试卷编号错误')
            prev=c.execute('select max(rev) from draft where id=?',(key,)).fetchone()[0] or 0
            if prev!=d.get('rev',0):raise ValueError('此卷已有新版本，请先刷新或另存为新卷')
            payload=json.dumps(dict(sections=parts,options=opts),ensure_ascii=False)
            c.execute('insert into draft values(?,?,?,?,?)',(key,prev+1,title,now(),payload))
            return dict(id=key,rev=prev+1)
        else:raise ValueError('操作无效')
    return {'ok':True}

@router.get('/api/library/draft/{key}/{rev}')
def draft(key:str,rev:int):
    with private() as c:
        r=c.execute('select title,payload from draft where id=? and rev=?',(key,rev)).fetchone()
        if not r:raise HTTPException(404,'找不到这份试卷')
        return dict(title=r[0],**json.loads(r[1]))

@router.post('/api/library/backup')
def backup():
    with private() as c,contextlib.closing(sqlite3.connect(':memory:')) as out:
        c.backup(out)
        return Response(out.serialize(),media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename=personal-'+datetime.date.today().isoformat()+'.sqlite'})

@router.get('/api/library/question/{q}')
def question(q:str):
    with session() as b:
        r=b.detail(qid(q))
        if r is None:raise HTTPException(404,'正式题库中没有这个题号')
        r['source_display']=source_display(r)
        for k in ['origin_raw','run','src_id','src_table']:r.pop(k,None)
        for k,v in r['materials'].items():
            if v.get('source')=='TeX' and v['status']=='ok':
                item=b.material(q,k,'content')
                r['materials'][k]={a:x for a,x in item.items() if a!='dependencies'}
                if texview.released(item):r['materials'][k]['render']=texview.digest(item)
        with private() as c:r['personal']=note(c,q)
        return r

@router.get('/api/library/pdf/{q}/{kind}')
def material(q:str,kind:str):
    with session() as b:
        if not b.detail(qid(q),materials=False):raise HTTPException(404)
        if b.material(q,kind).get('source')!='PDF':raise HTTPException(404)
        data=b.material(q,kind,'export')
        if data['status']!='ok' or data.get('source')!='PDF':raise HTTPException(409,'资料暂不可用')
        return Response(data['data'],media_type='application/pdf')

@router.get('/api/library/catalog')
def catalogs(formal:bool=False):
    with session(data_only=True) as b:
        data={k:list(pages(b.catalog,k)) for k in ['lectures','tags','goals','papers','series','classes']}
        for x in data['lectures']:x['pick']=lecture_label(x)
        for x in data['papers']:x['pick']=paper_label(x)
        if formal:data['tags']=[t for t in data['tags'] if formal_tag(t)]
        return data

def formal_names(b):
    return {t['name'] for t in pages(b.catalog,'tags') if formal_tag(t)}


def search(b,d):
    text=string(d.get('text',''),150)
    ids=checked(d['ids'],100000) if d.get('ids') is not None else None
    for k in ('tag','goal','class_name','lecture','unit','series','paper','category'):
        if d.get(k):
            rows={v['qid'] for v in pages(b.search,**{k:string(d[k],240)})}
            ids=sorted(rows) if ids is None else [q for q in ids if q in rows]
    exact=bool(re.fullmatch('[0-9]{1,6}',text)) and not d.get('partial')
    rows=browse(b,text=text.zfill(6) if exact else text,within=ids,exact=exact,exclude=string(d.get('exclude','')),
                order=d.get('order','编号'),minimum=int(d.get('minimum',0)),low=float(d.get('low',0)),high=float(d.get('high',100)),
                metric=d.get('metric','确定题日'))
    if ids is not None and d.get('keep'):
        by={r['qid']:r for r in rows}
        rows=[by[q] for q in ids if q in by]
    return rows

def summary(rows):
    known=[r for r in rows if r['n']]
    counts=Counter(r['qid'] for r in rows)
    return dict(total=len(rows),distinct=len(counts),known=len(known),
        mean=sum(r['pct'] for r in known)/len(known) if known else None,
        bins=[sum(int(min(4,math.floor(r['pct']*5)))==i for r in known) for i in range(5)],
        repeated={q:n for q,n in counts.items() if n>1})

# Only the last non-private result, never a student's list or task history.
# A new input file identity or query invalidates it. No persisted search index.
_last_listing=None

def browse_page(b,d):
    global _last_listing
    key=None
    if 'ids' not in d and not d.get('analysis'):
        query=json.dumps({k:v for k,v in d.items() if k not in ('offset','all')},sort_keys=True)
        if len(query)<=1024:
            key=(b.token,query)
            cached=_last_listing
            if cached and cached[0]==key:
                b.check()
                return cached[1],dict(cached[2])
    rows=search(b,d)
    result=summary(rows)
    if key is not None:
        b.check()
        _last_listing=key,rows,dict(result)
    return rows,result

@router.post('/api/library/browse')
def listing(d:dict):
    with session(data_only=True) as b:
        rows,result=browse_page(b,d)
        start=max(0,int(d.get('offset',0)))
        if d.get('all'):result['ids']=[r['qid'] for r in rows]
        if d.get('tag') or d.get('analysis'):names=formal_names(b)
        if d.get('tag'):
            if d.get('analysis') and d['tag'] not in names:raise ValueError('请使用正式标签开展统计')
            result['relations']=[x for x in tag_relations(b,d['tag']) if x['name'] in names][:20]
        if d.get('analysis'):
            result['tags']=Counter(t['name'] for t in tags_for(b,sorted({r['qid'] for r in rows})) if t['name'] in names)
        return dict(result,items=[dict(r,source=source_display(r)) for r in rows[start:start+30]])

@router.post('/api/library/profile')
def profile(d:dict):
    sid=string(d.get('sid',''),32)
    with session(students=True,data_only=True) as b:
        s=b.student(sid)
        if not s:raise ValueError('无可用记录')
        rows=list(pages(b.wrong,sid))
        metrics={r['qid']:r for r in browse(b,within=[r['qid'] for r in rows])}
        for x in rows:
            r=metrics.get(x['qid'],{})
            x.update(pct=r.get('pct'),n=r.get('n'))
        names=formal_names(b)
        return dict(student=s,wrong=rows,topics=[t for t in student_topics(b,sid) if t['name'] in names])


RULES={'tag':'直接标签','tree':'标签及下级','text':'题目预览','source':'原始出处','series':'来源系列',
       'category':'来源分类','paper':'试卷','lecture':'讲义','goal':'教学目标','goalTree':'目标及下级',
       'unit':'单元','class_name':'使用班级','ids':'题号范围','folder':'收藏夹'}

def pool_rules(b,rows):
    """Resolve each condition once within this read session. Never silently drop invalid filters."""
    from functools import lru_cache
    tags=formal_names(b)
    @lru_cache(None)
    def catalog(k):
        return list(pages(b.catalog,k))

    @lru_cache(maxsize=100)
    def matches(field,v):
        if field=='text':return {x['qid'] for x in rows if v.casefold() in (x['content'] or '').casefold()}
        if field=='source':return {x['qid'] for x in rows if v.casefold() in source_display(x).casefold()}
        if field=='ids':
            result=set()
            for part in re.split('[,，]',v):
                match=re.fullmatch(r'\s*([0-9]{1,6})(?:\s*[:-]\s*([0-9]{1,6}))?\s*',part)
                if not match:raise ValueError('题号范围请填写 1:5,7,12')
                a,z=int(match[1]),int(match[2] or match[1])
                if a>z:raise ValueError('题号范围起点不能大于终点')
                result.update(x['qid'] for x in rows if a<=int(x['qid'])<=z)
            return result
        if field=='folder':
            with private() as c:
                result={row[0] for row in c.execute('select q from favorite where folder=?',(v,))}
            if not result:raise ValueError('未找到收藏夹 · '+v)
            return result
        if field=='lecture':
            found=[x for x in catalog('lectures') if v.upper()==x['lecture_no'] or v==lecture_label(x)]
            if len(found)!=1:raise ValueError('请选择唯一的讲义编号与名称 · '+v)
            x=found[0]
            return {r['base_qid'] for r in pages(b.lecture,x['lecture_no'],name=x['lecture_name'],category=x['lecture_cat'])}
        if field=='paper':
            found=[x for x in catalog('papers') if v in (x['试卷名称'],paper_label(x))]
            if len(found)!=1:raise ValueError('请选择唯一的试卷 · '+v)
            x=found[0]
            return {r['题号'] for r in pages(b.paper,x['试卷名称'],series=x['系列'],category=x['浏览分类'])}
        if field in ('tag','tree'):
            if v not in tags:raise ValueError('未找到正式标签 · '+v)
            kw=dict(tag=v,descendants=field=='tree')
        elif field in ('goal','goalTree'):
            if v.upper() not in {x['code'] for x in catalog('goals')}:raise ValueError('未找到目标 · '+v)
            kw=dict(goal=v.upper(),include_children=field=='goalTree')
        else:
            group,col={'unit':('goals','unit_no'),'category':('series','浏览分类'),'series':('series','系列'),
                       'class_name':('classes','class_name')}[field]
            if v not in {str(x[col]) for x in catalog(group) if x[col]!=None}:raise ValueError('未找到'+RULES[field]+' · '+v)
            kw={field:v}
        return {x['qid'] for x in pages(b.search,**kw)}

    def resolve(g):
        rules=g.get('rules',[])
        if not isinstance(rules,list) or len(rules)>12:raise ValueError('每组条件最多 12 条')
        if g.get('tag'):rules=[dict(field='tag',value=g['tag'])]+rules
        ids={r['qid'] for r in rows};labels=[]
        for rule in rules:
            if not isinstance(rule,dict) or rule.get('field') not in RULES or type(rule.get('exclude',False))!=bool:
                raise ValueError('条件类型无效')
            f=rule['field'];v=string(rule.get('value'),500 if f=='ids' else 240)
            if not v:raise ValueError('请填好'+RULES[f]+'或移除此条件')
            subset=matches(f,v)
            if rule.get('exclude'):ids.difference_update(subset)
            else:ids.intersection_update(subset)
            labels.append(('排除' if rule.get('exclude') else '')+v)
        return ids,' · '.join(labels)
    return resolve

def lecture_label(x):
    return x['lecture_no']+' '+x['lecture_name']+'〔'+x['lecture_cat']+'〕'

def paper_label(x):
    return x['试卷名称']+'〔'+x['系列']+' / '+x['浏览分类']+'〕'

@router.post('/api/library/pick')
def pick(d:dict):
    groups=d.get('groups')
    if not isinstance(groups,list) or not 1<=len(groups)<=20:raise ValueError('请设置 1 至 20 个配额')
    seed=string(d.get('seed',''),50) or secrets.token_hex(4)
    rng=random.Random(seed)
    taken=set(checked(d.get('avoid',[])));images={};checks={};pools=[];work=0
    with session() as b:
        classes=string(d.get('exclude',''))
        if classes and not any(x['class_name']==classes for x in pages(b.catalog,'classes')):raise ValueError('请选择目录中的班级')
        size=0
        allrows=search(b,dict(exclude=classes,minimum=int(d.get('minimum',0))))
        resolve=pool_rules(b,allrows)
        for g in groups:
            ids,label=resolve(g)
            a,z,n=float(g['low']),float(g['high']),int(g['count'])
            size+=n
            if not 0<=a<=z<=100 or not 1<=n<=100 or size>100:raise ValueError('请检查百分比，每次抽取 1 到 100 题')
            pool=[r for r in allrows if r['qid'] not in taken and r['n'] and a<=100*r['pct']<=z and (ids is None or r['qid'] in ids)]
            rng.shuffle(pool)
            pools.append(dict(title=string(g.get('title',''),80) or label[:80] or f'正确率 {a:g}–{z:g}%',count=n,rows=pool,picked=[],skips=0))
        def fingerprint(q):
            if q not in images:images[q]=b.image(q).get('sha256')
            return images[q]
        used=set()
        if d.get('dedup') and taken:
            for r in browse(b,within=sorted(taken)):used.add(fingerprint(r['qid']))
        # Prefer scarce pools and then candidates outside the other quotas.
        target=d.get('target')
        if target not in (None,''):
            target=float(target)/100
            if not 0<=target<=1:raise ValueError('平均正确率应在 0 至 100 之间')
        else:target=None
        locked=checked(d.get('locked',[]),100)
        if set(locked)-taken:raise ValueError('锁定题号错误')
        fixed=[r['pct'] for r in allrows if r['qid'] in locked]
        pending=(size+len(fixed))*target-sum(fixed) if target is not None else None
        remaining=sum(p['count'] for p in pools)
        overlap=Counter(r['qid'] for g in pools for r in g['rows'])
        ordered=sorted(pools,key=lambda g:len(g['rows'])-g['count'])
        for i,g in enumerate(ordered):
            # Reserve the attainable interval of future groups before centring this one.
            pool=g['rows']
            if pending is not None and pool:
                rest=[p for p in ordered[i+1:] if p['rows']]
                low=sum(min(r['pct'] for r in p['rows'])*p['count'] for p in rest)
                high=sum(max(r['pct'] for r in p['rows'])*p['count'] for p in rest)
            remaining-=g['count']
            if pending is not None and pool:
                aim=(pending-min(high,max(low,remaining*target)))/g['count']
                pool.sort(key=lambda r:abs(r['pct']-aim)+rng.random()*.018)
            for r in sorted(pool,key=lambda r:overlap[r['qid']]):
                q=r['qid']
                if q in taken:continue
                if work>=1200:break
                work+=1
                h=fingerprint(q)
                if not h or h in used:continue
                kinds=[k for k in ['备注','答案','解答','提示'] if d.get(k)]
                if q not in checks:checks[q]=all(b.material(q,k)['status']=='ok' for k in kinds)
                if not checks[q]:continue
                g['picked'].append(r);taken.add(q)
                if pending is not None:pending-=r['pct']
                if d.get('dedup'):used.add(h)
                if len(g['picked'])==g['count']:break
        return dict(seed=seed,limited=work>=1200,parts=[dict(title=g['title'],count=g['count'],available=len(g['rows']),
                    items=[dict(qid=r['qid'],pct=r['pct'],n=r['n']) for r in g['picked']]) for g in pools])


@router.post('/api/library/answers')
def answers(d:dict):
    from 统一数据访问层.浏览 import student_answers
    with session(students=True,data_only=True) as b:
        return student_answers(b,qid(d.get('q')),text=string(d.get('text',''),40),
            class_name=string(d.get('class_name','')),state=string(d.get('state',''),16),offset=d.get('offset',0))
