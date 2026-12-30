from pathlib import Path
import json,sys,re,secrets,threading,webbrowser,shutil,time
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import FileResponse,Response,JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(ROOT.parent)]
from 统一数据访问层.bank import source_display
from 统一数据访问层 import session
from 讲义排版引擎 import generate,status
from 讲义排版引擎.engine import preview_page,Job,Request as Spec
import os,tempfile
base=ROOT/'jobs'
base.mkdir(exist_ok=True)
if 'KJ_JOB_DIR' in os.environ:
    WORK=Path(os.environ['KJ_JOB_DIR'])
    if WORK.resolve().parent!=base or not WORK.name.startswith('session-') or any(WORK.iterdir()):
        raise RuntimeError('任务工作区无效')
else:
    _temporary=tempfile.TemporaryDirectory(prefix='session-',dir=base)
    WORK=Path(_temporary.name)
SESSION_ID=WORK.name
tasks={}
gate=threading.RLock()
URL='http://127.0.0.1:18797'
app=FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
pool=ThreadPoolExecutor(2)
jobs={}
from wiki import router as wiki_routes
app.include_router(wiki_routes)
app.mount('/static',StaticFiles(directory=ROOT/'static'))

@app.middleware('http')
async def local(req:Request,call_next):
    if req.headers.get('host')!=URL[7:] or req.headers.get('origin',URL)!=URL or req.headers.get('sec-fetch-site')=='cross-site':
        return Response(status_code=403)
    if req.method=='POST' and (req.headers.get('content-type')!='application/json' or int(req.headers.get('content-length','9999999'))>500000):
        return Response(status_code=400)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'"
    return r

@app.exception_handler(ValueError)
async def invalid(req,e):
    return JSONResponse({'detail':str(e)},400)

def expand(expr):
    ids=[]
    for item in re.split('[,，]',expr.strip()):
        m=re.fullmatch(r'\s*([0-9]{1,6})(?:\s*[:-]\s*([0-9]{1,6}))?\s*',item)
        if not m: raise ValueError('题号格式错误，请使用 1:5,7,7')
        a,b=int(m[1]),int(m[2] or m[1])
        if b<a or b-a+len(ids)>=1000000: raise ValueError('题号范围无效')
        ids.extend(f'{i:06}' for i in range(a,b+1))
    return ids

def choice(s):
    s=s.strip().upper()
    return {'lecture':s} if re.fullmatch('[A-Z][0-9]{8}',s) else {'qids':expand(s)}

@app.get('/intro-options')
def intro_options():
    from 讲义排版引擎 import reference
    return {}

@app.get('/defaults/{edition}')
def defaults(edition:str):
    spec=Spec.parse(dict(qid='000001',edition=edition))
    return sorted(spec.fields)

@app.post('/draft')
def draft(d:dict):
    expr=d.get('expr','').strip().upper()
    if not re.fullmatch('[A-Z][0-9]{8}',expr):raise ValueError('无效 ID 或无板块组成，请填写讲义编号')
    job=Job(Spec.parse(choice(expr)),WORK)
    with session(data_only=True) as b:
        try:no,title,parts=job.sections(b)
        except ValueError as e:raise ValueError('无效 ID 或无板块组成 · '+str(e))
        return dict(title=title,parts=parts,issues=job.issues)

@app.get('/relations/{q}')
def relations(q:str):
    with session(data_only=True) as b:
        item=b.detail(q,materials=False)
        if not item:raise HTTPException(404,'题号不存在')
        return item['lectures']

@app.get('/image/{q}')
def image(q:str):
    with session(data_only=True) as b:
        try:im=b.image(q)
        except KeyError:raise HTTPException(404,'题号不存在')
        if not im.get('data'): raise HTTPException(404,'题图缺失')
        return Response(im['data'],media_type='image/png')

def rows(fn,*args,**kw):
    if fn.__name__ in ('catalog','search','paper','lecture'):
        yield from fn.__self__.collect(fn,*args,**kw)
        return
    n=0
    while n is not None:
        p=fn(*args,limit=100,offset=n,**kw)
        yield from p['items']
        n=p['next']

def expression(keys):
    parts=[]
    for q in keys:
        if parts and int(parts[-1][-1])+1==int(q): parts[-1]=[parts[-1][0],q]
        else: parts.append([q])
    return ','.join(':'.join(p) for p in parts)

def matches(b,allrows,key,val):
    if key=='讲义编号':
        return {r['qid'] for r in rows(b.search,lecture=val.upper())}
    if key=='正确率':
        parts=val.split(',')
        if len(parts)!=3: raise ValueError('请填写口径,最低,最高，例如 确定题日,0.5,1')
        return {r['qid'] for r in rows(b.search,metric=parts[0],min_rate=float(parts[1]),max_rate=float(parts[2]))}
    if len(val)>150 or re.search(r'[(){}]|(?:[+*].*){4}',val):
        raise ValueError('仅支持简单正则，复杂分组与重复请拆分条件')
    try: rx=re.compile(val)
    except re.error as e: raise ValueError(str(e))
    if key in ('内容','出处'):
        if key=='内容':
            return {q for q,r in allrows.items() if rx.search(r['content'] or '')}
        return {q for q,r in allrows.items() if rx.search(r['source_name'] or '') or rx.search(source_display(r))}
    cat,col,arg={'标签':('tags','name','tag'),'目标编号':('goals','code','goal'),'使用记录':('classes','class_name','class_name')}[key]
    values={r[col] for r in rows(b.catalog,cat) if rx.search(r[col])}
    if len(values)>150: raise ValueError('匹配目录项超过150，请缩小条件')
    return {r['qid'] for v in values for r in rows(b.search,**{arg:v})}

@app.post('/find')
def find(d:dict):
    with session(data_only=True) as b:
        if d.get('count'):return b.question_count()
        data={r['qid']:r for r in rows(b.search)}
        keep=set(data)
        if d.get('base'): keep.intersection_update(expand(d['base']))
        for k,v,inc in d['filters']:
            if not v: continue
            m=matches(b,data,k,v)
            keep=keep&m if inc else keep-m
        keys=sorted(keep)
        n=int(d['offset'])
        return dict(total=len(data),count=len(keys),expr=expression(keys),items=[dict(data[k],source_display=source_display(data[k])) for k in keys[n:n+50]])

def build(key,d):
    start=time.monotonic()
    jobs[key]={'status':'running','start':start,'tick':start}
    try:
        notices=[]
        def report(msg):
            if msg.startswith("资料预检 · "):
                notices.extend(json.loads(msg.split(" · ",1)[1]))
                msg="已检查所选资料"
            if (WORK/'closing').exists():raise InterruptedError('关闭题库')
            jobs[key]={'status':'running','progress':msg,'preflight':notices,'start':start,'tick':time.monotonic()}
        r=generate(d,WORK/key,progress=report,on_demand=True)
        jobs[key]={k:r[k] for k in ('status','pages','question_count','seconds','on_demand','dpi','pixel_only')}|{'warnings':sum(i['code'] not in ('LAYOUT','FIT','RECOVERED') for i in r['issues']),'layout_count':sum(i['code'] in ('LAYOUT','FIT','RECOVERED') for i in r['issues']),'edge_pages':sum(i['code']=='EDGE' for i in r['issues'])}
    except Exception as e:
        jobs[key]={'status':'failed','message':str(e)[:700]}

@app.post('/build')
def submit(d:dict):
    if 'expr' in d:
        selection=choice(d.pop('expr'))
        if 'sections' not in d or 'lecture' in selection: d.update(selection)
    d['png']=True
    sid=d.pop('mistake_sid',None)
    if sid and isinstance(d.get('mistake_dates'),dict):
        picked=d.get('qids') or [q for part in d.get('sections',[]) for q in part['qids']]
        d['mistake_dates']={q:d['mistake_dates'][q] for q in picked if q in d['mistake_dates']}
        if not d['mistake_dates']:sid=None
    Spec.parse(d)
    student_file=None
    if sid is not None:
        if not isinstance(sid,str) or not d.get('mistake_dates'):
            raise ValueError('错题导出需要有效学号和失分日期')
        with session(students=True,data_only=True) as b:
            found=b.find_students(sid,limit=1)['items']
            if not found or found[0]['sid']!=sid or not found[0]['names']:
                raise ValueError('未找到该学号对应的姓名')
            student_file=sid+'_'+found[0]['names'][0]


    key=secrets.token_hex(16)
    name=d.get('title') or d.get('qid') or d.get('lecture') or '自由组卷'
    if not student_file and not d.get('title') and d.get('qids'):
        qs=d['qids']
        name=qs[0] if len(qs)==1 else f'自由组卷_{qs[0]}起_{len(qs)}题'
    edition={'teacher':'教师版','student':'学生版','teacher_simple':'教师精简版','teacher_sols':'答案解答版','withanswer':'题目答案版'}[d.get('edition','teacher')]
    with gate:
        if (WORK/'closing').exists():raise ValueError('题库正在关闭')
        if sum(x['status'] in ('queued','running') for x in jobs.values())>=5:raise ValueError('已有五个进行中或排队的任务，请稍后提交')
        (WORK/(key+'.name')).write_text(re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',student_file or name+'_'+edition)[:110].rstrip(' .'),'utf8')
        (WORK/(key+'.request')).write_text(json.dumps(dict(d,mistake_sid=sid) if sid else d,ensure_ascii=False),'utf8')
        jobs[key]={'status':'queued'}
        tasks[key]=dict(key=key,name=name,edition=edition,qid=d.get('qid'),created=time.strftime('%H:%M:%S'),
                        first=(d.get('qids') or [None])[0])
        pool.submit(build,key,d)
    return key

@app.get('/api/tasks')
def task_list():
    with gate:
        items=[]
        for key,info in reversed(tasks.items()):
            r=jobs[key]
            row=info|{k:r[k] for k in ('status','progress','pages','seconds','pixel_only','warnings','layout_count','edge_pages','question_count','message') if k in r}
            if r['status']=='running':row['elapsed']=int(time.monotonic()-r['start'])
            items.append(row)
        return dict(session=SESSION_ID,items=items)

@app.post('/retry/{key}')
def retry(key:str):
    if not re.fullmatch('[0-9a-f]{32}',key):raise HTTPException(404)
    req=WORK/(key+'.request')
    if not req.exists():raise ValueError('旧任务未保存题单，请返回重新填写')
    return submit(json.loads(req.read_text('utf8')))

@app.get('/job/{key}/{item}')
def job(key:str,item:str):
    if not re.fullmatch('[0-9a-f]{32}',key): raise HTTPException(404)
    path=WORK/key
    r=jobs.get(key) or status(path)
    if item=='status' and r['status'] in ('ok','partial'):r=status(path)
    if r['status']=='pending': raise HTTPException(404,'任务不存在或已过期')
    if item=='status' and r['status']=='failed':return dict(r,can_retry=(WORK/(key+'.request')).is_file())
    if item=='status' and r['status']=='running':
        return dict(status='running',progress=r.get('progress'),preflight=r.get('preflight',[]),elapsed=int(time.monotonic()-r['start']),quiet=int(time.monotonic()-r['tick']))
    if item=='status': return {k:v for k,v in r.items() if k in ('status','progress','message','seconds','pages','issues','question_count','pixel_only')}
    if r['status'] in ('ok','partial'):
        if item in ('main.pdf','tex.zip'):
            if item=='tex.zip' and (r.get('pixel_only') or not (path/item).is_file()):raise HTTPException(404)
            file=WORK/(key+'.name')
            stem=file.read_text('utf8') if file.exists() else '题库'
            return FileResponse(path/item,filename=stem+('_像素版.pdf' if r.get('pixel_only') else '.pdf' if item=='main.pdf' else '_TeX.zip'))
        if re.fullmatch('[0-9]+',item) and 1<=int(item)<=r['pages']:
            return FileResponse(preview_page(path,int(item),r))
    raise HTTPException(404)

@app.post('/students')
def students(d:dict):
    with session(students=True,data_only=True) as b:
        return b.find_students(str(d.get('text','')),offset=int(d.get('offset',0)))

@app.post('/mistakes')
def mistakes(d:dict):
    sid=str(d.get('sid','')).strip()
    offset=int(d.get('offset',0))
    if not sid or len(sid)>32 or offset<0:raise ValueError('请填写有效学号')
    with session(students=True,data_only=True) as b:
        if not b.student(sid):raise ValueError('未找到该学号的订正记录')
        if d.get('dated'):
            return [[r['qid'],r['last_wrong_date']] for r in rows(b.wrong,sid)]
        if d.get('all'):return [r['qid'] for r in rows(b.wrong,sid)]
        return b.wrong(sid,limit=40,offset=offset)

@app.get('/api/monitor')
def monitor():
    with session() as b:return b.dashboard()

@app.get('/api/class-rates/{q}')
def per_class(q:str):
    with session(data_only=True) as b:return dict(b.class_rates(q),inferred=b.inferred_rates(q))

@app.get('/settings/app')
def settings_app():return FileResponse(ROOT/'static/settings.html')

import library
library.install(app,expand,draft)

@app.get('/')
@app.get('/{page}')
def pages(page:str='index'):
    if page not in ('index','wiki','single','group','filter','lecture','result','wrong','settings','monitor','tasks'): raise HTTPException(404)
    return FileResponse(ROOT/'static'/(page+'.html'))

if __name__=='__main__':
    service=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18797,access_log=False))
    def watch():
        while not service.should_exit:
            if (WORK/'closing').is_file():
                pool.shutdown(wait=False,cancel_futures=True)
                service.should_exit=True
                return
            time.sleep(.3)
    threading.Thread(target=watch,daemon=True).start()
    from local_update import exclusive,update
    with exclusive():
        update()
        if '--open' in sys.argv: threading.Timer(1.5,lambda:webbrowser.open(URL)).start()
        from 讲义排版引擎 import engine as eng
        eng.compiler.start(WORK,eng.prepare_template)
        try:service.run()
        finally:eng.compiler.stop()
