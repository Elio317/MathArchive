"""Inline previews from released library content only. No client-supplied TeX."""
from pathlib import Path
from collections import OrderedDict
import tempfile, threading, re, hashlib, json
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
import fitz
from PIL import Image, ImageChops
from 统一数据访问层 import session, KINDS
from 统一数据访问层.bank import qid
from 讲义排版引擎 import engine as eng

router=APIRouter()
lock=threading.Lock()
cache=OrderedDict()
MAX_BYTES=48*1024*1024

def digest(item):
    content={k:item.get(k) for k in ['version','sha256','sequence','parts','dependencies','scope']}
    return hashlib.sha256(json.dumps(content,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def released(item):
    return item.get('status')=='ok' and item.get('source')=='TeX'

def draw(page):
    # Rasterize the complete PDF page, trimming only white margin, including TikZ paths.
    rendered=page.get_pixmap(matrix=fitz.Matrix(2.7,2.7),alpha=False,colorspace=fitz.csRGB)
    im=Image.frombytes('RGB',(rendered.width,rendered.height),rendered.samples)
    box=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
    if not box:return None
    x,y,r,z=box
    if x<2 or y<2 or r>=im.width-1 or z>=im.height-1:raise ValueError('内容触及页边，请查看完整排版')
    import io
    buf=io.BytesIO()
    im.crop((max(0,x-6),max(0,y-8),min(im.width,r+6),min(im.height,z+8))).save(buf,format='PNG')
    return buf.getvalue()

def compile_parts(q,items):
    with eng.compiler.workspace(None,eng.prepare_template) as (_,folder,worker):
        job=eng.Job(eng.Request.parse({'qid':q}),folder)
        lines=[r'\input{handout.tex}',r'\def\KJdraft{1}\KJhead{}',r'\begin{document}\KJbody{10}{19}']
        for i,(k,m) in enumerate(items.items()):
            if i:lines.append(r'\clearpage')
            lines.extend([r'\typeout{KJCOLUMN='+str(i)+r':\thepage}',r'\begin{KJquestion}',job.render_one(q,k,m),r'\end{KJquestion}'])
        if job.issues:raise ValueError(job.issues[0]['message'])
        lines.append(r'\end{document}')
        (folder/'main.tex').write_text('\n'.join(lines),'utf8')
        eng.compile_tex(folder,inline=True,worker=worker)
        log=(folder/'main.log').read_text('utf8',errors='replace')
        marks=re.findall(r'(?m)^KJCOLUMN=(\d+):(\d+)',log)
        with eng._render_lock,fitz.open(folder/'main.pdf') as pdf:
            if [int(i) for i,_ in marks]!=list(range(len(items))):raise ValueError('未能定位栏目')
            starts=[int(n)-1 for _,n in marks]+[len(pdf)]
            if starts[0]!=0 or len(pdf)>80 or any(y<=x for x,y in zip(starts,starts[1:])):raise ValueError('预览分页异常')
            data={}
            for i,k in enumerate(items):
                images=[draw(pdf[j]) for j in range(starts[i],starts[i+1])]
                data[k]=[v for v in images if v]
                if not data[k]:raise ValueError('当前栏目没有可见内容')
            return data

def preview(q,k,sig):
    if k not in KINDS:raise ValueError('无此栏目')
    with lock,session() as b:
        if not b.detail(qid(q),materials=False):raise HTTPException(404)
        m=b.material(q,k,'content')
        if not released(m) or digest(m)!=sig:raise HTTPException(409,'资料已变化，请刷新页面')
        key=(q,k,sig)
        if key not in cache:
            items={k:m}
            for other in KINDS:
                if other==k:continue
                v=b.material(q,other,'content')
                if released(v) and (q,other,digest(v)) not in cache:items[other]=v
            try:
                try:data=compile_parts(q,items)
                except (eng.ExportError,ValueError):
                    if len(items)==1:raise
                    data=compile_parts(q,{k:m})
            except (OSError,ValueError,eng.ExportError) as exc:
                raise HTTPException(422,'此栏目未能完整排版，请查看原文或完整教师版') from exc
            b.check()
            for name,images in data.items():cache[q,name,digest(items[name])]=images
            cache.move_to_end(key)
            while len(cache)>1 and sum(len(pic) for group in cache.values() for pic in group)>MAX_BYTES:
                cache.popitem(last=False)
        cache.move_to_end(key)
        return cache[key]

@router.get('/api/library/tex/{q}/{kind}/{sig}')
def manifest(q:str,kind:str,sig:str):
    return {'pages':len(preview(q,kind,sig))}

@router.get('/api/library/tex/{q}/{kind}/{sig}/{number}')
def image(q:str,kind:str,sig:str,number:int):
    pages=preview(q,kind,sig)
    if not 1<=number<=len(pages):raise HTTPException(404)
    return Response(pages[number-1],media_type='image/png')
