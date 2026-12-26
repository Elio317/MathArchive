"""Offline public edition maintenance. Never talks to a school server."""
from pathlib import Path
from contextlib import ExitStack,closing,contextmanager
import sqlite3, hashlib, json, os, re, shutil, io, sys, tempfile, time
from PIL import Image,ImageOps
from 数据清洗.local import sync_questions
import fitz
from 讲义排版引擎.engine import checked_tex

ROOT=Path(__file__).resolve().parent
BOX=ROOT/'本地导入'
DB=['题库.sqlite','数据清洗/数据清洗.sqlite','图片索引.sqlite','TeX内容/TeX内容.sqlite','TeX内容/PDF索引.sqlite']
MAN='demo.json'
STATE='本地记录.json'
PENDING=ROOT/'.pending.json'
TABLES=['correction_raw class_question class','sub_question attempt_version attempt_group qid_date_judge student_question_status student_daily student_stat student_class_observation student_name attempt_raw student class_usage class question_stat sub_question_stat rate_extra rate_basis grade_basis']
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
 with p.open('rb') as f:
  return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_text('utf8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),'utf8')
def validate(ok,msg):
 if not ok:raise ValueError(msg)

@contextmanager
def exclusive():
 with (ROOT/'.local.lock').open('a+b') as f:
  f.seek(0)
  try:
   if os.name=='nt':
    import msvcrt
    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
   else:
    import fcntl
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except OSError:raise RuntimeError('题库服务或维护程序正在运行，请先关闭再更新。')
  yield

def fingerprint(dbs):
 h=hashlib.sha256()
 for d,names in zip(dbs,TABLES):
  for name in names.split():
   h.update(name.encode())
   for row in sorted(str(r) for r in d.execute('select * from '+name)):
    h.update(row.encode())
 return h.hexdigest()

def scan():
 BOX.mkdir(exist_ok=True)
 files={}
 for p in sorted(BOX.rglob('*')):
  if not p.is_file() or p.suffix.lower() not in ('.jpg','.jpeg','.png','.pdf','.tex','.txt'):continue
  if p.name=='使用说明.txt':continue
  validate(p.resolve().is_relative_to(BOX.resolve()),'不允许外部链接')
  m=re.fullmatch(r'([0-9]{6})(?:[._-](题干|备注|答案|解答|提示|预览))?',p.stem)
  validate(m,f'{p.name} 请按 900001.png 或 900001.答案.tex 命名')
  q,k=m.groups();ext=p.suffix.lower()
  k=k or ('题干' if ext not in ('.tex','.txt') else '预览' if ext=='.txt' else '')
  validate(k and ((k=='题干' and ext in ('.jpg','.jpeg','.png','.pdf')) or (k=='预览' and ext=='.txt') or (k not in ('预览','题干') and ext in ('.tex','.pdf'))),f'{p.name} 请明确栏目及格式')
  key=q+'.'+k+('' if k in ('题干','预览') else ext)
  validate(key not in files,'重复文件 '+key)
  files[key]=(p,digest(p))
 return files

def pdf(data,stem):
 with fitz.open(stream=data,filetype='pdf') as doc,fitz.open() as out:
  validate(not doc.needs_pass and 1<=len(doc)<=100 and (not stem or len(doc)==1),'题干 PDF 限一页，栏目 PDF 限 100 页，不支持加密')
  for page in doc:
   w,h=page.rect.width,page.rect.height
   validate(1<w<=3000 and 1<h<=3000,'PDF 页面尺寸异常')
   validate(not page.first_widget and not page.first_annot,'PDF 含表单或批注，请先扁平化')
   pix=page.get_pixmap(dpi=180 if stem else 72,colorspace=fitz.csRGB)
   validate(min(pix.samples)<250,'PDF 中有空白页')
   if stem:return pix.tobytes('png')
   if page.rotation:page.remove_rotation()
   out.new_page(width=w,height=h).show_pdf_page(fitz.Rect(0,0,w,h),doc,page.number)
  return out.tobytes(garbage=4,deflate=True)

def apply(dbs,folder,delta,manifest):
 raw,c,im,t,ix=dbs
 ix.execute('create table if not exists local_pdf(qid text,kind text,body blob,primary key(qid,kind))')
 for key,(path,signature) in sorted(delta.items(),key=lambda x:'题干' not in x[0]):
  q,k,*_=key.split('.')
  data=path.read_bytes()
  validate(sha(data)==signature,'导入时文件发生变化 '+key)
  exists=c.execute('select data_status from question where qid=?',(q,)).fetchone()
  validate(not exists or exists[0]=='local',q+' 是内置题号，请改用其他题号')
  validate(exists or k=='题干',q+' 缺题干，请一并放入同号图片或单页 PDF')
  if path.suffix.lower()=='.pdf':data=pdf(data,k=='题干')
  if k=='题干':
   rel='timu_images/'+q+'.png'
   validate(exists or not (ROOT/rel).exists(),rel+' 已存在未登记图片')
   with Image.open(io.BytesIO(data)) as src:
    validate(src.width*src.height<=40000000 and not getattr(src,'is_animated',False),'图片过大或含动画')
    pic=ImageOps.exif_transpose(src).convert('RGBA')
    bg=Image.new('RGB',pic.size,'white');bg.paste(pic,mask=pic.getchannel('A'))
    validate(bg.convert('L').getextrema()[0]<250,'题图为空白')
    bg.save(folder/rel,dpi=(300,300))
   manifest[rel]=digest(folder/rel)
   im.execute('insert or replace into image values(?,?,?,?,?,1,0,"new")',(q,q+'.png',manifest[rel],*bg.size))
   if not exists:
    raw.execute("insert into question values(?,'{}','',datetime('now'))",(q,))
    sync_questions(raw,c,[q])
  elif k=='预览':
   value=data.decode('utf-8-sig').strip()
   raw.execute('update question set content=? where id=?',(value,q))
   sync_questions(raw,c,[q])
  elif path.suffix.lower()=='.tex':
   value=data.decode('utf-8-sig').strip()
   validate(value,'空 TeX '+key)
   checked_tex(value)
   validate(not re.search(r'\\(?:input|include|write|read|openin|openout|catcode|csname|special|directlua|usepackage|documentclass)\b',value),'不支持文件命令或完整文档')
   t.execute('insert or replace into 现行补充内容 values(?,?,?)',(q,k,json.dumps(dict(status='ok',source='TeX',scope=None,parts=[value],dependencies=[]),ensure_ascii=False)))
  else:
   ix.execute('insert or replace into local_pdf values(?,?,?)',(q,k,data))
   ix.execute('delete from 已核验 where qid=? and kind=?',(q,k))
   ix.execute('insert into 已核验 values(?,?,1)',(q,k))
  print('已解析',path.name)

def recover():
 if not PENDING.exists():return
 j=read(PENDING);old=Path(j['backup'])
 validate(old.resolve().parent==(ROOT/'本地备份').resolve(),'回滚目录不正确')
 for name in j['files']:
  validate(name in DB+[MAN,STATE] or re.fullmatch(r'timu_images/[0-9]{6}\.png',name),'回滚路径不正确')
  target=ROOT/name
  if (old/name).exists():shutil.copyfile(old/name,target)
  else:target.unlink(missing_ok=True)
 PENDING.unlink()
 print('已恢复上次未完成操作前的数据')

def trial(folder,delta):
 # The service has not started. Bind this process to the staged snapshot for validation only.
 qs=sorted({k[:6] for k in delta if k.endswith('.tex')})
 if not qs:return
 from 统一数据访问层 import materials
 from 讲义排版引擎 import generate
 from unittest.mock import patch
 if (ROOT/'runtime/Python/python.exe').exists() and sys.executable.lower()==str(ROOT/'runtime/Python/python.exe').lower():
  import portable
  portable.prepare()
 for q in qs:
  name=q+'.png'
  if not (folder/'timu_images'/name).exists():
   shutil.copyfile(ROOT/'timu_images'/name,folder/'timu_images'/name)
 with patch.object(materials,'FILES',[folder/DB[i] for i in (1,3,4,2)]),patch.object(materials,'IMAGES',folder/'timu_images'):
  print('试排新增或变化的 TeX',len(qs),'题')
  r=generate({'qids':qs},folder/'trial',on_demand=True)
  validate(r['status']=='ok' and not any(x.get('code','').startswith('TEX_') for x in r['issues']),str(r['issues'][:3]))

def update(clear=False):
 recover()
 manifest=read(ROOT/MAN)
 state=read(ROOT/STATE) if (ROOT/STATE).exists() else {}
 files={} if clear else scan()
 delta={k:v for k,v in files.items() if state.get(k)!=v[1]}
 if not clear and not delta:
  print('本地导入没有变化');return
 for name in DB:
  for end in ('-wal','-journal'):
   p=ROOT/(name+end)
   validate(not p.exists() or not p.stat().st_size,'有未完成事务，请先关闭题库')
 for name,expected in manifest.items():
  validate((ROOT/name).resolve().is_relative_to(ROOT) and digest(ROOT/name)==expected,'原文件变化 '+name)
 with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
  folder=Path(tmp)
  (folder/'timu_images').mkdir()
  with ExitStack() as stack:
   dbs=[]
   for name in DB:
    p=folder/name;p.parent.mkdir(exist_ok=True)
    shutil.copyfile(ROOT/name,p)
    dbs.append(stack.enter_context(closing(sqlite3.connect(p))))
   if clear:
    if not any(d.execute('select 1 from '+n+' limit 1').fetchone() for d,names in zip(dbs,TABLES) for n in names.split()):
     print('演示班级已经清除');return
    validate(fingerprint(dbs)==DEMO,'班级或统计含非原版数据，已取消清除')
    for d,names in zip(dbs,TABLES):
     for table in names.split():d.execute('delete from '+table)
   else:
    apply(dbs,folder,delta,manifest)
    state.update({k:v[1] for k,v in delta.items()})
   dbs[0].commit()
   dbs[1].execute('update rule_config set source_sha=?',(digest(folder/DB[0]),))
   for d in dbs:
    d.commit()
    validate(d.execute('pragma integrity_check').fetchall()==[('ok',)] and not d.execute('pragma foreign_key_check').fetchone(),'结构校验失败')
  if not clear:trial(folder,delta)
  for name in DB:manifest[name]=digest(folder/name)
  write(folder/STATE,state);manifest[STATE]=digest(folder/STATE)
  write(folder/MAN,manifest)
  names=DB+['timu_images/'+key[:6]+'.png' for key in delta if key.endswith('.题干')]+[STATE,MAN]
  backups=ROOT/'本地备份';backups.mkdir(exist_ok=True)
  old=Path(tempfile.mkdtemp(dir=backups,prefix=time.strftime('%Y%m%d-%H%M%S-')))
  for name in names:
   if (ROOT/name).exists():
    (old/name).parent.mkdir(exist_ok=True);shutil.copyfile(ROOT/name,old/name)
  journal=folder/'journal';write(journal,dict(backup=str(old),files=names));journal.replace(PENDING)
  try:
   for name in names:(folder/name).replace(ROOT/name)
   PENDING.unlink()
  except BaseException:
   recover();raise
  print('演示班级及成绩已清除，题目与结构保留' if clear else f'已更新 {len(delta)} 个文件','备份',old)

DEMO='78d1b86736550cc45a2bf88b47795a6546b145417f3d8a90ad2f37dcfdcd2c0d'
if __name__=='__main__':
 try:
  with exclusive():
   if sys.argv[1:]==['clear']:
    if input('只清除虚构班级、学生、作答和统计，保留全部题目。输入 Y 确认：').strip().upper()=='Y':update(True)
    else:print('已取消')
   else:update()
 except Exception as e:
  print('操作失败：',e);sys.exit(1)
