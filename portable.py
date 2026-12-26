"""Bootstrap the Windows x64 release. No network installation."""
from pathlib import Path
import os,subprocess,sys,shutil,hashlib
ROOT=Path(__file__).resolve().parent
ENV=ROOT/'runtime'
TEX=ENV/'TeX'
BIN=TEX/'miktex/bin/x64'
def prepare():
    os.chdir(ROOT)
    os.environ['PATH']=os.pathsep.join(map(str,[BIN,ENV/'Python',Path(os.environ['SystemRoot'])/'System32',os.environ['SystemRoot']]))
    for k in tuple(os.environ):
        if k.upper().startswith(('PYTHON','MIKTEX','TEXMF','FONTCONFIG')):os.environ.pop(k,None)
    os.environ['KJ_FALLBACK']='1'
    os.environ['PYTHONNOUSERSITE']='1'
    if Path(sys.executable).resolve()!=(ENV/'Python/python.exe').resolve() or Path(shutil.which('xelatex') or '').resolve()!=(BIN/'xelatex.exe').resolve():
        raise RuntimeError('便携环境不完整，请重新解压完整 ZIP。')
    marker=ENV/'ready.txt'
    key=hashlib.sha256((str(ROOT)+str(Path.home())).encode()).hexdigest()
    if marker.exists() and marker.read_text('ascii')==key and (TEX/'fontconfig/config/fonts.conf').is_file() and (TEX/'miktex/data/le/xetex/xelatex.fmt').is_file():return
    print('正在初始化便携排版环境，请稍候…',flush=True)
    for opt in ['--update-fndb','--mkmaps','--dump=xelatex']:
        subprocess.run([str(BIN/'initexmf.exe'),'--disable-installer',opt],check=True,cwd=TEX,timeout=300)
    marker.write_text(key,'ascii')
if __name__=='__main__':
    prepare()
    if sys.argv[1]=='check':
        import runpy
        sys.argv=[str(ROOT/'healthcheck.py'),*sys.argv[2:]]
        runpy.run_path(sys.argv[0],run_name='__main__')
    else:
        import runpy
        sys.argv=[str(ROOT/'应用层/server.py'),*sys.argv[2:]]
        runpy.run_path(sys.argv[0],run_name='__main__')
