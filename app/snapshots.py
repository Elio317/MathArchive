import kjenv  # 单一配置入口（matharchive.json → MA_* 环境）
"""本地快速版本库：双库事务快照、文件内容寻址、整组发布及隔离恢复。"""
from contextlib import ExitStack,closing
from datetime import datetime
from pathlib import Path,PurePosixPath
from uuid import uuid4
import argparse,hashlib,json,os,re,shutil,sqlite3,tempfile

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(4*1024*1024),b''):h.update(block)
    return h.hexdigest()

def relative(value):
    p=PurePosixPath(value)
    if p.is_absolute() or not p.parts or any(part in ('.','..') or ':' in part or '\\' in part for part in p.parts):raise ValueError('无效清单路径')
    return Path(*p.parts)

def store(repo,path):
    checksum=digest(path);target=repo/'objects'/checksum[:2]/checksum
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if target.stat().st_size!=path.stat().st_size or digest(target)!=checksum:raise ValueError('存量对象校验失败')
    else:
        tmp=target.with_suffix('.'+uuid4().hex)
        try:
            shutil.copyfile(path,tmp)
            if digest(tmp)!=checksum:raise ValueError('备份期间文件变化')
            os.replace(tmp,target)
        finally:tmp.unlink(missing_ok=True)
    return dict(sha256=checksum,size=target.stat().st_size)

def quick(root,repo,files,databases,*,external=None,scope="quick",notes=None):
    root=root.resolve();repo=repo.resolve()
    if repo.is_relative_to(root):raise ValueError('版本库须位于工程外')
    repo.mkdir(parents=True,exist_ok=True)
    version=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:12]
    paths={key:root/relative(key) for key in files}
    for key,path in (external or {}).items():
        relative(key)
        if key in paths or key in databases:raise ValueError('归档路径重复')
        paths[key]=path
    manifest={'format':1,'notes':notes or {},'scope':scope,'version':version,'created':datetime.now().astimezone().isoformat(),'entries':{}}
    with tempfile.TemporaryDirectory(dir=repo) as tmp,ExitStack() as stack:
        sources=[]
        for key in databases:
            path=root/relative(key);c=stack.enter_context(closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)))
            marker=c.execute('pragma data_version').fetchone()
            c.execute('begin');c.execute('select count(*) from sqlite_schema').fetchone()
            sources.append((key,c,marker))
        for key,p in paths.items():
            manifest['entries'][key]=store(repo,p)
        for i,(key,c,_) in enumerate(sources):
            target=Path(tmp)/str(i)
            with closing(sqlite3.connect(target)) as dest:
                c.backup(dest,pages=4096)
                if dest.execute('pragma quick_check').fetchall()!=[('ok',)]:raise ValueError('备份数据库未通过检查')
            manifest['entries'][key]=store(repo,target)|{'sqlite':True}
            target.unlink()
        for key,p in paths.items():
            if digest(p)!=manifest['entries'][key]['sha256']:raise ValueError('生成快照时源文件改变')
        for key,c,marker in sources:
            c.rollback()
            if c.execute('pragma data_version').fetchone()!=marker:raise ValueError('生成快照期间数据库提交了其他更新')
    folder=repo/'versions';folder.mkdir(exist_ok=True)
    temp=folder/(version+'.pending')
    temp.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.rename(folder/(version+'.json'))
    return version

def restore(repo,version,target):
    if not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[a-f0-9]{12}',version):raise ValueError('无效版本号')
    repo=repo.resolve();target=target.resolve()
    if target.exists() or target.is_relative_to(repo) or repo.is_relative_to(target):raise ValueError('请选择版本库之外尚不存在的恢复目录')
    m=json.loads((repo/'versions'/(version+'.json')).read_text(encoding='utf-8'))
    if m.get('format')!=1 or m.get('version')!=version or not m.get('entries'):raise ValueError('清单格式错误')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)/'restored';stage.mkdir()
        for key,entry in m['entries'].items():
            h=entry['sha256']
            if not re.fullmatch('[0-9a-f]{64}',h):raise ValueError('无效对象摘要')
            out=stage/relative(key);out.parent.mkdir(parents=True,exist_ok=True)
            with out.open('xb') as dest,(repo/'objects'/h[:2]/h).open('rb') as src:shutil.copyfileobj(src,dest,4*1024*1024)
            if out.stat().st_size!=entry['size'] or digest(out)!=h:raise ValueError('恢复对象与清单不符')
            if entry.get('sqlite'):
                with closing(sqlite3.connect(out.as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
                    if c.execute('pragma quick_check').fetchall()!=[('ok',)]:raise ValueError('恢复数据库检查失败')
        stage.rename(target)
    return len(m['entries'])
def database_keys(root):
    from locations import PATHS
    return [PATHS[key].relative_to(root).as_posix() for key in ("facts","records")]

def installed_files(root):
    app=Path(__file__).resolve().parent
    if not app.is_relative_to(root):raise ValueError('程序必须位于工程目录内')
    product=app.parent
    pub=Path(os.environ.get('KJ_PUBLISH',str(root/'独立网页')))
    rprog=Path(os.environ.get('KJ_RESEARCH_PROG',str(product/'研究程序')))
    rdir=Path(os.environ.get('KJ_RESEARCH',str(product/'研究成果')))
    cat=Path(os.environ.get('KJ_CAT',str(root/'项目资料/题库题目分类')))
    evd=Path(os.environ.get('KJ_EVIDENCE',str(root/'项目资料/交接核验/核验20261212')))
    paths=[root/'题库检索.html',root/'使用说明.md',*root.glob('*.bat'),
           *pub.glob('*.html'),*(root/'portal').glob('*.py'),
           *(root/'portal').glob('*.html'),*(root/'portal').glob('*.css'),
           *app.glob('*.py'),*app.glob('*.js'),*product.glob('*.bat'),
    root/'matharchive.json', product/'data_sources.json',
           *rprog.glob('*.py'),
           *(rdir/'论文').glob('*'),
           cat/'目标映射/题目目标映射_zhao.csv',
           cat/'PDF导出/vendor/katex.min.js',
           evd/'收尾15项/候选版本快照_20261214_36690.json']
    return sorted({p.relative_to(root).as_posix() for p in paths if p.is_file()})

def main():
    from app import ROOT
    parser=argparse.ArgumentParser(description='快速版本备份及隔离恢复')
    parser.add_argument('action',choices=['backup','full','restore','list'])
    parser.add_argument('--repo',type=Path,default=Path(os.environ.get('KJ_REPO',str(ROOT.with_name(ROOT.name+'_历史归档')/'版本库'))))
    parser.add_argument('--version');parser.add_argument('--to',type=Path)
    args=parser.parse_args()
    if args.action=='backup':
        print(quick(ROOT,args.repo,installed_files(ROOT),database_keys(ROOT)))
    elif args.action=='full':
        from full_archive import backup_full
        print(backup_full(ROOT,args.repo))
    elif args.action=='list':
        for p in sorted((args.repo/'versions').glob('*.json')):print(p.stem)
    else:
        if not args.version or not args.to:parser.error('恢复需要版本号和新目录')
        print('已恢复',restore(args.repo,args.version,args.to),'个文件')
if __name__=='__main__':main()
