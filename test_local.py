"""Run on a disposable public copy, never change the source."""
import tempfile,shutil,sqlite3,subprocess,sys,json
from pathlib import Path
import fitz
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parent

def run():
 import local_update as u
 from 统一数据访问层 import session
 from 讲义排版引擎 import generate
 assert (ROOT/'.test-copy').exists()
 box=u.BOX;box.mkdir(exist_ok=True)
 p=Image.new('RGB',(600,150),'white')
 ImageDraw.Draw(p).text((10,10),'Solve x+2=5',fill='black')
 p.save(box/'900001.png')
 (box/'900001.答案.tex').write_text('$x=3$','utf8')
 (box/'900001.预览.txt').write_text('一元一次方程','utf8')
 for file,lines in [('900002',['2+3=?']),('900001.解答',['x+2=5','x=3']),('900001.答案',['3'])]:
  with fitz.open() as pdf:
   for line in lines:pdf.new_page(width=300,height=100).insert_text((20,40),line)
   pdf.save(box/(file+'.pdf'))
 before=u.read(ROOT/u.MAN)
 u.update()
 snap=u.read(ROOT/u.MAN)
 u.update();assert snap==u.read(ROOT/u.MAN)
 assert all(u.digest(ROOT/k)==v for k,v in snap.items())
 with session(students=True) as b:
  assert b.find_students('安柏')['items']
  assert b.material('900001','答案')['source']=='TeX'
  assert b.search(text='一元一次方程')['items']
  assert b.image('900002')['status']=='ok'
  assert b.material('900001','解答')['source']=='PDF'
 bad=box/'900003.答案.tex';bad.write_text('test','utf8')
 try:u.update()
 except ValueError:pass
 else:raise AssertionError('accepted orphan')
 assert snap==u.read(ROOT/u.MAN)
 bad.unlink()
 (box/'900001.答案.tex').write_text('$x=5-2=3$','utf8')
 u.update()
 u.update(True);u.update(True)
 with session(students=True) as b:
  assert not b.find_students('安柏')['items']
  assert not b.catalog('classes')['items']
  assert b.catalog('tags')['items']
  assert not b.records(q='025548')['items']
  assert not b.wrong('202399900')['items']
  assert not b.class_rates('025548')['items']
  assert not b.statistics('025548')['rates']
  assert b.dashboard()['counts']['question']==26
  assert b.material('900001','答案')['parts']==['$x=5-2=3$']
  assert b.image('025548')['status']=='ok'
 print('import/empty OK')
 if '--tex' in sys.argv:
  r=generate(dict(qids=['900001','900002','025548']),ROOT/'result',on_demand=True)
  print(r['status'],r['issues'])
  assert r['status']=='ok' and any(x['source']=='PDF' for x in r['materials'])
  import healthcheck
  healthcheck.run(3)

if __name__=='__main__':
 if '--child' in sys.argv:run()
 else:
  with tempfile.TemporaryDirectory() as temp:
   dest=Path(temp)
   files=json.loads((ROOT/'demo.json').read_text('utf8'))
   for name in [*files,'demo.json','healthcheck.py','local_update.py','test_local.py']:
    (dest/name).parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(ROOT/name,dest/name)
   shutil.copyfile(ROOT/'数据清洗/local.py',dest/'数据清洗/local.py')
   for name in ['统一数据访问层','讲义排版引擎','fonts']:
    shutil.copytree(ROOT/name,dest/name)
   (dest/'.test-copy').touch()
   subprocess.run([sys.executable,'-B','-X','utf8',str(dest/'test_local.py'),'--child',*sys.argv[1:]],cwd=dest,check=True)
