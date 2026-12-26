"""Local diagnostics. No downloads, repairs or database writes."""
import sqlite3,hashlib,json,sys,time,tempfile
from pathlib import Path
from contextlib import closing
R=Path(__file__).resolve().parent
RAW=R/'题库.sqlite'
LIVE=R/'数据清洗/数据清洗.sqlite'
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def ro(p):
 con=sqlite3.connect(p.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
 con.execute('pragma query_only=on')
 return closing(con)
def require(ok,msg):
 if not ok:raise RuntimeError(msg)
def stamp(files):
 return [(f.stat().st_size,f.stat().st_mtime_ns) if f.exists() else None for f in files]
def deep(c):
 def scalar(sql):return c.execute(sql).fetchone()[0]
 c.execute("attach database ? as raw",(RAW.as_uri()+'?mode=ro&immutable=1',))
 print('逐条比较原始订正与清洗作答…',flush=True)
 count=scalar('select count(*) from raw.correction_raw')
 require(count==scalar('select count(*) from attempt_raw'),'订正行数不一致')
 diff=c.execute('''select a.id from attempt_raw a left join raw.correction_raw r on r.id=a.src_id
 where r.id is null or a.sid is not r.student_id or a.qid is not r.question_id or
 a.class_raw is not r.class_name or a.name_raw is not r.student_name or
 a.scores_raw is not r.scores or a.date_raw is not r.exam_date limit 1''').fetchone()
 require(not diff,'原始订正映射有差异，作答ID '+str(diff))
 print('核对逐小题位置、得分和总量…',flush=True)
 require(scalar('select coalesce(sum(sub_count),0) from attempt_raw')==scalar('select count(*) from sub_question'),'小题总量不平衡')
 diff=c.execute("""select s.attempt_id from sub_question s left join attempt_raw a on s.attempt_id=a.id
 where a.id is null or s.qid is not a.qid or s.sid is not a.sid or s.src_id is not a.src_id or s.sub_idx not between 0 and a.sub_count-1
 or s.score_num is not json_extract(a.scores_norm,'$['||s.sub_idx||']') limit 1""").fetchone()
 require(not diff,'小题位置或成绩不一致 '+str(diff))
 for table,col,parent,key in [('attempt_raw','sid','student','sid'),('class_usage','question_id','question','qid'),('tag_question_direct','question_id','question','qid'),('goal_question_direct','question_id','question','qid'),('lecture_item','base_qid','question','qid')]:
  require(not c.execute(f'select 1 from {table} s left join {parent} p on s.{col}=p.{key} where p.{key} is null limit 1').fetchone(),table+' 孤立关系')
 print('已检查订正记录',count)
def run(level):
 from 统一数据访问层 import session
 from 讲义排版引擎 import generate
 demo=(R/'demo.json').exists()
 files=[RAW,LIVE,R/'图片索引.sqlite',R/'TeX内容/TeX内容.sqlite',R/'TeX内容/PDF索引.sqlite']
 watch=[p for f in files for p in [f,Path(str(f)+'-wal'),Path(str(f)+'-journal')]]
 before=stamp(watch)
 for f in watch:
  if f.suffix!='.sqlite' and f.exists() and f.stat().st_size:raise RuntimeError('有未合并事务，请待维护完毕再检查，勿手动删除 WAL')
 if level>1:
  print('检查发布指纹…',flush=True)
  if demo:
   for k,v in json.loads((R/'demo.json').read_text('utf8')).items():
    require(digest(R/k)==v,k+' 指纹改变')
  else:
   from 统一数据访问层 import materials as m
   active=json.loads(m.ACTIVE.read_text('utf8'))
   with ro(LIVE) as c:batch,sha=c.execute('select run_id,source_sha from rule_config').fetchone()
   require(digest(RAW)==sha,'原始库指纹改变，请停止更新并与备份比对')
   require(active['run']==batch and digest(LIVE)==active['sha'],'清洗库指纹或版本改变')
  with ro(RAW) as r,ro(LIVE) as c:
   ids={x[0] for x in r.execute('select id from question')}
   require(ids=={x[0] for x in c.execute('select qid from question')},'两库题号不一致')
  if not demo:
   from 讲义排版引擎 import stems
   with ro(files[2]) as c:images=dict(c.execute("select qid,sha256 from image where source='new'"))
   checks=[(R/'timu_images',q+'.png',images.get(q)) for q in ids]
   for folder,qry,db in [('tex','select path,sha from files where active',files[3]),('pdf','select path,sha from file',files[4])]:
    with ro(db) as c:checks.extend((R/folder,n,h) for n,h in c.execute(qry))
   for q,v in stems.records().items():
    checks.extend([(stems.NEW,q+'.png',v['new']),(stems.OLD,q+'.png',v['old'])])
   bad=[]
   for i,(base,name,h) in enumerate(checks):
    if i%10000==0:print('核对题图和资料',i,'/',len(checks),flush=True)
    p=(base/name).resolve()
    if not p.is_relative_to(base.resolve()) or not p.is_file() or digest(p)!=h:bad.append(name)
   require(not bad,'文件缺失或变化 '+str(len(bad))+' 项，前五项 '+str(bad[:5]))
  if level==3:
   for f in files:
    print('SQLite 完整性检查',f.name,flush=True)
    with ro(f) as c:
     require(c.execute('pragma integrity_check').fetchall()==[('ok',)],f.name+' 结构异常')
     require(not c.execute('pragma foreign_key_check').fetchone(),f.name+' 外键异常')
   with ro(LIVE) as c:deep(c)
 with session() as b:
  require(not b.notice,str(b.notice))
  q=b.search(limit=1)['items'][0]['qid'] if demo else '000150'
  require(b.image(q)['status']=='ok','题图读取失败')
  print('访问层、资料版本、样例题图正常')
 with tempfile.TemporaryDirectory() as t:
  r=generate({'qid':q if demo else '030535'},Path(t)/'test')
  require(r['status']=='ok','样例试排异常 '+str(r['issues'][:2]))
 require(before==stamp(watch),'检查期间数据库发生变化，结果作废')
 print('自检通过，档位',level,'。快速模式不验证全库指纹。')
if __name__=='__main__':
 try:
  mode=sys.argv[1] if len(sys.argv)>1 else input('1 快速试排   2 完整指纹及文件（默认）   3 深度检查（耗时较长）   0 退出\n请选择：').strip() or '2'
  if mode=='0':sys.exit()
  require(mode in ('1','2','3'),'无效选择')
  run(int(mode))
 except Exception as e:
  print('自检未通过：',e);sys.exit(1)
