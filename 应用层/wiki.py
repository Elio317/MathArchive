"""Read-only presentation adapter. No imports or execution of archived programs."""
from pathlib import Path
from fastapi import APIRouter
from 统一数据访问层 import session
from 讲义排版引擎.engine import Job,Request
router=APIRouter(prefix='/api/wiki')
GUIDES=("README.md","接口说明.md")
def pages(fn,*a,**kw):
    if fn.__name__ in ('catalog','search','paper','lecture'):
        yield from fn.__self__.collect(fn,*a,**kw)
        return
    offset=0
    while True:
        p=fn(*a,**kw,limit=100,offset=offset)
        yield from p['items']
        offset=p['next']
        if offset is None:break

@router.get('/archive/{idx}')
def document(idx:int):
    if not 0<=idx<len(GUIDES):raise ValueError("资料不存在")
    path=Path(__file__).resolve().parent.parent/GUIDES[idx]
    if path.is_symlink() or not path.is_file():raise ValueError("资料不可用")
    return dict(text=path.read_text("utf8"),path=path.name)

@router.get('/catalog/{kind}')
def catalog(kind:str):
    if kind=="archive":
        return [dict(idx=i,title=name,path=name,group="项目指南") for i,name in enumerate(GUIDES)]
    if kind not in ('tags','goals','series','papers','lectures'):raise ValueError('目录无效')
    with session(data_only=True) as b:return list(pages(b.catalog,kind))

@router.post('/questions/{kind}')
def questions(kind:str,d:dict):
    with session(data_only=True) as b:
        if kind=='lectures':
            job=Job(Request.parse(dict(lecture=d['lecture_no'],lecture_name=d['lecture_name'],lecture_category=d['lecture_cat'])),Path(__file__).parent/'jobs')
            _,_,parts=job.sections(b)
            return dict(parts=parts,notes=[i['message'] for i in job.issues])
        if kind=='papers':
            rows=pages(b.paper,d['试卷名称'],series=d['系列'],category=d['浏览分类'])
            return dict(parts=[[d['试卷名称'],[r['题号'] for r in rows]]])
        if kind=='series':kw=dict(series=d['系列'],category=d['浏览分类'])
        elif kind=='tags':kw=dict(tag=d['name'],descendants=d.get('children') is True)
        elif kind=='goals':kw=dict(goal=d['code'],include_children=d.get('children') is True)
        else:raise ValueError('目录无效')
        return dict(parts=[['题目',[r['qid'] for r in pages(b.search,**kw)]]])
