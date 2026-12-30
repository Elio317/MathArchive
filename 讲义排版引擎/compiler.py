"""One idle XeLaTeX preamble per local service. Each process serves exactly one job."""
import atexit
from contextlib import contextmanager
from pathlib import Path
import shutil, subprocess, tempfile, threading, os, queue

_lock=threading.Lock()
_home=None
_spare=None

def _prepare(root, template):
    temp=tempfile.TemporaryDirectory(prefix='preload-',dir=root)
    bundle=Path(temp.name)/'bundle'
    bundle.mkdir()
    (bundle/'assets').mkdir()
    try:
        template(bundle)
        # The only line sent to stdin is a fixed input command, never end-user text.
        proc=subprocess.Popen([shutil.which('xelatex'),'--disable-installer','--disable-write18',
                '-halt-on-error','-file-line-error','-jobname=main','-no-pdf',
                r'\def\KJdirect{1}\input{handout.tex}\message{KJREADY}'],cwd=bundle,stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,bufsize=65536,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        # MiKTeX logs exceed the Windows pipe buffer before reaching the input prompt.
        proc.log_queue=queue.SimpleQueue()
        def pump():
            try:
                for line in proc.stdout:proc.log_queue.put(line)
            finally:proc.log_queue.put(None)
        proc.log_reader=threading.Thread(target=pump,daemon=True)
        proc.log_reader.start()
        return temp,bundle,proc,template_bytes()
    except Exception:
        temp.cleanup()
        raise

def _dispose(entry):
    temp,_,proc,_=entry
    if proc:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.log_reader.join()
        proc.stdin.close()
        proc.stdout.close()
    temp.cleanup()

def start(root,template):
    global _home,_spare
    if os.name!='nt' or 'miktex' not in (shutil.which('xelatex') or '').lower():return
    with _lock:
        _home=Path(root)
        if not _spare:
            try:_spare=_prepare(_home,template)
            except OSError:pass

def stop():
    global _home,_spare
    with _lock:
        entry,_spare,_home=_spare,None,None
    if entry:_dispose(entry)

atexit.register(stop)

@contextmanager
def workspace(root,template):
    global _spare
    entry=None
    with _lock:
        if _spare and (root is None or Path(root)==_home):
            entry,_spare=_spare,None
            if not (_home/'closing').exists():
                try:_spare=_prepare(_home,template)
                except OSError:pass
        parent=root or _home
    if entry:
        temp,bundle,proc,original=entry
        if proc.poll() is not None or original!=template_bytes():
            _dispose(entry)
            entry=None
    if not entry:
        temp=tempfile.TemporaryDirectory(prefix='typeset-',dir=parent)
        bundle=Path(temp.name)/'bundle'
        bundle.mkdir()
        (bundle/'assets').mkdir()
        template(bundle)
        entry=(temp,bundle,None,None)
    try:
        yield Path(entry[0].name),entry[1],entry[2]
    finally:
        _dispose(entry)
        with _lock:
            if _home and not _spare and not (_home/'closing').exists():
                try:_spare=_prepare(_home,template)
                except OSError:pass


def template_bytes():
    return (Path(__file__).with_name('handout.tex')).read_bytes()
