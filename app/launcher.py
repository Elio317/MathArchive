import argparse
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import uuid
import webbrowser
import msvcrt
from app import APP, ROOT, DB, Handler, ThreadingHTTPServer

STATE = APP.parent / "runtime"
STATE.mkdir(exist_ok=True)
INFO = STATE / "service.json"
MYSELF = Path(__file__).resolve()


def _ready(port, identity):
    try:
        base = f"http://127.0.0.1:{int(port)}"
        with urllib.request.urlopen(base + '/ready', timeout=2) as response:
            return response.read().decode() == identity
    except (OSError, ValueError, KeyError):
        return False


def current():
    try:
        state = json.loads(INFO.read_text())
        if _ready(state['port'], state['identity']):
            return f"http://127.0.0.1:{int(state['port'])}"
    except (OSError, ValueError, KeyError):
        pass


def _proc_creation_ft(pid):
    """读取操作系统记录的进程创建时间（FILETIME 合并为 64 位整数），失败返回 None。"""
    try:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return None
        try:
            c = wt.FILETIME(); e = wt.FILETIME(); k = wt.FILETIME(); u = wt.FILETIME()
            if not ctypes.windll.kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
                return None
            return (c.dwHighDateTime << 32) | c.dwLowDateTime
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return None


def _proc_image_ok(pid):
    try:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return False
        try:
            size = wt.DWORD(0)
            ctypes.windll.kernel32.K32GetProcessImageFileNameW.argtypes = [wt.HANDLE, wt.LPWSTR, wt.DWORD]
            buf = ctypes.create_unicode_buffer(4096)
            if not ctypes.windll.kernel32.K32GetProcessImageFileNameW(h, buf, 4096, ctypes.byref(size)):
                return False
            return Path(buf.value).name.lower() in ("python.exe", "pythonw.exe")
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return False


def _proc_cmdline(pid):
    try:
        out = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command',
             f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        return out.stdout.decode('utf-8', 'replace').strip()
    except Exception:
        return None


def _kill_if_mine(state):
    """强制终止前完成四重身份核验：PID 登记一致、进程创建时间一致（排除 PID 复用）、
    进程映像为 Python、命令行与登记入口一致。旧版登记缺少身份信息时拒绝强杀。"""
    pid = state.get('pid')
    creation_time = state.get('creation_time')
    entrypoint = state.get('entrypoint')
    if not pid or not creation_time or not entrypoint:
        return False
    if _proc_creation_ft(pid) != creation_time:
        return False
    if not _proc_image_ok(pid):
        return False
    cmdline = _proc_cmdline(pid)
    if cmdline is None or entrypoint not in cmdline:
        return False
    try:
        os.kill(int(pid), 9)
        return True
    except OSError:
        return False


def _wait_gone(timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not INFO.exists():
            return True
        time.sleep(0.1)
    return not INFO.exists()


def stop_service():
    """停止当前服务：优雅 stop 文件 → 超时后按登记 PID 强杀（仅限本项目进程）。"""
    base = current()
    if not base:
        INFO.unlink(missing_ok=True)
        return True
    try:
        state = json.loads(INFO.read_text())
    except (OSError, ValueError):
        return True
    token = state.get('identity')
    if token:
        (STATE / (token + '.stop')).touch()
    if _wait_gone(8):
        return True
    # 优雅关闭超时：按登记身份强制终止（四重核验通过才执行）
    if _kill_if_mine(state):
        if _wait_gone(6):
            return True
    if not INFO.exists():
        return True
    print('进程身份核验未通过或进程未退出，需人工处理（保留 service.json 现场）')
    return False


def _reclaim_stale():
    """启动前回收残留服务：旧 INFO 身份不再响应时，请求其退出；超时则按 PID 强杀。"""
    if not INFO.exists():
        return
    try:
        state = json.loads(INFO.read_text())
    except (OSError, ValueError):
        INFO.unlink(missing_ok=True)
        return
    if _ready(state.get('port'), state.get('identity')):
        return  # 旧服务健康（正常情况 start 会直接复用，不走这里）
    token = state.get('identity')
    if token:
        (STATE / (token + '.stop')).touch()
    if _wait_gone(8):
        return
    if _kill_if_mine(state):
        _wait_gone(6)
    INFO.unlink(missing_ok=True)


def serve():
    if not DB.is_file():
        raise SystemExit('未找到统一事实库')
    _reclaim_stale()
    from relations import build
    build()
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        server.timeout = .5
        server.identity = uuid.uuid4().hex
        info = {'port': server.server_port, 'identity': server.identity,
                'pid': os.getpid(),
                'creation_time': _proc_creation_ft(os.getpid()),
                'entrypoint': ' '.join([sys.executable, '-B', str(MYSELF), 'serve']),
                'project_root': str(ROOT),
                'started_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'started': time.time()}
        tmp = INFO.with_suffix('.tmp')
        tmp.write_text(json.dumps(info))
        tmp.replace(INFO)
        stop = STATE / (server.identity + '.stop')
        stop.unlink(missing_ok=True)  # 实例身份唯一，清理本身份历史停止文件
        try:
            while not stop.exists():
                server.handle_request()
        finally:
            stop.unlink(missing_ok=True)
            INFO.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'serve'])
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if args.action == 'serve':
        return serve()
    with (STATE / 'launcher.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        if args.action == 'stop':
            if not stop_service():
                raise SystemExit('关闭超时：服务进程未能退出')
            return
        if not current():
            with (STATE / 'startup.log').open('ab') as log:
                proc = subprocess.Popen([sys.executable, '-B', str(MYSELF), 'serve'],
                                        stdout=log, stderr=log,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            for _ in range(600):
                base = current()
                if base:
                    break
                if proc.poll() is not None:
                    break
                time.sleep(.1)
            if not base:
                raise SystemExit('未能启动，请查看 runtime/startup.log')
        else:
            base = current()
        print(base)
        if not args.no_browser:
            webbrowser.open(base)


if __name__ == '__main__':
    main()
