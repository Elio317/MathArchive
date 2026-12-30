import sqlite3,hashlib,json
from contextlib import closing,nullcontext
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
IMAGES=ROOT/'timu_images'
FILES=[ROOT/p for p in ('数据清洗/数据清洗.sqlite','TeX内容/TeX内容.sqlite','TeX内容/PDF索引.sqlite','图片索引.sqlite')]
KINDS=('备注','答案','解答','提示')
class Updating(RuntimeError):pass
def stamp(p):
 if p.exists():
  s=p.stat()
  return s.st_ino,s.st_size,s.st_mtime_ns
class Outputs:
 count={}
 def batch(self):return nullcontext()
class Assets:
 def connect(self,stack):
  def ro(p):
   c=stack.enter_context(closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)))
   c.row_factory=sqlite3.Row
   c.execute('pragma query_only=on')
   return c
  self._db,tx,ix,self._images=map(ro,FILES)
  self._src=(tx,ix,self._db)
  self.notice=None
  self.outputs=Outputs()
  self.run=self.rule='demo'
  self.token=list(map(stamp,FILES))
 def check(self):
  if list(map(stamp,FILES))!=self.token:raise Updating('演示库变化，请重开')
 def health(self):return dict(run='demo',rule='demo',image_index=True,materials='本地示例')
 def _material(self,q,k,mode='summary',group=None):
  if self._data_only:raise ValueError('资料查询需要完整会话')
  row=self._src[0].execute('select data from 现行补充内容 where 题号=? and 类别=?',(q,k)).fetchone()
  if row:return json.loads(row[0])
  ix=self._src[1]
  if ix.execute("select 1 from 已核验 where qid=? and kind=? and selected=1",(q,k)).fetchone():
   result=dict(status='ok',source='PDF',scope=None)
   if mode!='summary':
    result['data']=ix.execute('select body from local_pdf where qid=? and kind=?',(q,k)).fetchone()[0]
   return result
  return dict(status='missing',source=None)

 def _picture(self, q, data=False):
     if self._images is None:
         return {'status':'stale'}
     rows = self._images.execute("""select filename,sha256,width,height,decodable,is_blank
          from image where source='new' and qid=?""", (q,)).fetchall()
     p = IMAGES / (q+'.png')
     if not p.is_file():
         return {'status':'missing'}
     if len(rows)!=1 or rows[0][0]!=p.name or not rows[0][4] or rows[0][5]:
         return {'status':'stale'}
     _, sha, width, height, *_ = rows[0]
     try:
         if p.resolve().parent != IMAGES.resolve():
             return {'status':'stale'}
         b = p.read_bytes()
     except OSError:
         return {'status':'unavailable'}
     if hashlib.sha256(b).hexdigest()!=sha:
         return {'status':'stale'}
     result = dict(status='ok', file=p.name, sha256=sha, width=width, height=height)
     if data:
         result['data'] = b
     return result
