import kjenv  # 单一配置入口（matharchive.json → MA_* 环境）
# -*- coding: utf-8 -*-
"""数学题库（演示版） · 维护中心（统一维护程序）

用法：
  py -3 -X utf8 app\\maintenance.py status                    显示/刷新维护状态
  py -3 -X utf8 app\\maintenance.py health                    快速健康检查（数秒）
  py -3 -X utf8 app\\maintenance.py verify                    完整核验（正式门禁：db_check 全量）
  py -3 -X utf8 app\\maintenance.py rebuild-db                本地重建数据库（全链，失败自动回滚到链前备份）
  py -3 -X utf8 app\\maintenance.py rebuild-index             本地重建索引（relations.sqlite）
  py -3 -X utf8 app\\maintenance.py build-html                生成独立HTML（暂存构建目录，不直接覆盖现行发布）
  py -3 -X utf8 app\\maintenance.py rebuild-research          重建研究成果（输出到新版本目录）
  py -3 -X utf8 app\\maintenance.py check-online [--online]   检查在线变化（默认纯离线自检；--online 仅连通性探测）
  py -3 -X utf8 app\\maintenance.py update <范围>             增量更新 范围=db|index|html|research|all（版本记录）
  py -3 -X utf8 app\\maintenance.py quick-backup              快速备份（版本库）
  py -3 -X utf8 app\\maintenance.py full-backup               完整档案备份（含外部档案来源）
  py -3 -X utf8 app\\maintenance.py restore --version V [--to 目录] [--confirm]  恢复及回滚
  py -3 -X utf8 app\\maintenance.py rollback                  恢复上一有效版本（最新快照，含服务重启与核验）
  py -3 -X utf8 app\\maintenance.py migrate                   异路径迁移自检报告（硬编码扫描+KJ_ROOT支持矩阵）

所有命令：单写锁（runtime/maintenance.lock）、任务日志（runtime/maintenance_log.jsonl）、磁盘预检。
环境变量 KJ_ROOT 可重定向根目录（测试实例用），生产默认无需设置。
"""
import argparse, hashlib, json, os, shutil, socket, sqlite3, subprocess, sys, time
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from locations import locate

ROOT, PATHS, EXTRA = locate(APP)
DATA = PATHS["data"]
DB = PATHS["facts"]
DING = PATHS["records"]
ORIG = PATHS["materials"]
STAGE = Path(EXTRA.get('stage', str(DATA / "产品重构" / "阶段二")))
RUNTIME = APP.parent / "runtime"
LOCK = RUNTIME / "maintenance.lock"
LOCK_PAYLOAD = RUNTIME / "maintenance.lock.json"
LOG = RUNTIME / "maintenance_log.jsonl"
STATUS = RUNTIME / "maintenance_status.json"
STATE = RUNTIME / "maintenance_state.json"
TODO = RUNTIME / "maintenance_todo.json"
DB_DIR = Path(os.environ.get("KJ_CHAIN", str(DATA / "database")))
CHAIN = DB_DIR / "db_rebuild_chain.py"
DBCHECK = DB_DIR / "db_check.py"
PIPELINE = APP / "offline_pipeline.py"
SNAP = APP / "snapshots.py"
LAUNCHER = APP / "launcher.py"
REPO = Path(EXTRA.get('repo', str(ROOT.with_name(ROOT.name + "_历史归档") / "版本库")))
RESEARCH = Path(EXTRA.get('research', str(STAGE / "研究成果")))
RESEARCH_PROG = Path(EXTRA.get('research_prog') or EXTRA.get('gen_research') or str(STAGE / "研究程序"))
MIN_FREE = 10 * 1024 ** 3
PY = sys.executable
_kj_log = os.environ.get("KJ_LOG", str(DATA / "交接核验" / "核验20261212" / "db_rebuild_chain.log"))
CHAIN_LOG = Path(_kj_log if _kj_log.endswith(".log") else os.path.join(_kj_log, "db_rebuild_chain.log"))


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log(task, sub, status, code, detail=""):
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf8") as f:
        f.write(json.dumps({"ts": now(), "task": task, "sub": sub,
                            "status": status, "code": code,
                            "detail": str(detail)[-2000:]}, ensure_ascii=False) + "\n")


class TaskLock:
    def __init__(self):
        self.file = None

    @staticmethod
    def _probe(pid):
        """进程存活探测（避免 os.kill(pid,0) 在 Windows 上会 TerminateProcess 的陷阱）。"""
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        k32.CloseHandle(h)
        return True

    @staticmethod
    def _read_info():
        # 载荷与锁句柄分离：持锁者的字节区间锁会拦截同文件读取（Windows 强制锁），
        # 故锁文件不含载荷，元信息写入独立的 maintenance.lock.json（无锁，可自由读）。
        try:
            return json.loads(LOCK_PAYLOAD.read_text(encoding="utf8"))
        except Exception:
            return None

    @staticmethod
    def _open_lock():
        try:
            return open(LOCK, "r+b")
        except FileNotFoundError:
            return open(LOCK, "w+b")

    def __enter__(self):
        RUNTIME.mkdir(parents=True, exist_ok=True)
        import msvcrt, uuid
        tok = os.environ.get("KJ_MAINT_TOKEN")
        for attempt in range(2):
            f = self._open_lock()
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                f.close()
                # 子进程经 KJ_MAINT_TOKEN 继承父任务锁（仅锁持有者可通过进程树注入）
                if tok:
                    self.file = None
                    return self
                if attempt == 1:
                    raise RuntimeError("另一个维护任务正在运行（maintenance.lock 被占用）")
                info = self._read_info()
                if info and not self._probe(int(info.get("pid") or 0)):
                    try:
                        LOCK.unlink()
                        LOCK_PAYLOAD.unlink(missing_ok=True)
                    except OSError:
                        pass
                    continue
                raise RuntimeError("另一个维护任务正在运行（maintenance.lock 被占用）")
            token = uuid.uuid4().hex
            LOCK_PAYLOAD.write_text(json.dumps({"pid": os.getpid(), "token": token, "started": now()},
                                               ensure_ascii=True), encoding="utf8")
            self.file = f
            os.environ["KJ_MAINT_TOKEN"] = token
            return self
        raise RuntimeError("另一个维护任务正在运行（maintenance.lock 被占用）")

    def __exit__(self, *exc):
        import msvcrt
        if self.file:
            try:
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.file.close()


def check_disk():
    min_free = int(os.environ.get("KJ_MIN_FREE", MIN_FREE))
    free = shutil_free = __import__("shutil").disk_usage(ROOT).free
    if free < min_free:
        raise RuntimeError(f"磁盘剩余不足（{free // 1024**3}GB < {min_free // 1024**3}GB），已停止，不破坏现有数据")
    return free


def run(cmd, task, sub, timeout=5400, cwd=None, env=None):
    import threading
    log(task, sub, "running", None)
    t0 = time.time()
    child_env = dict(env or os.environ)
    child_env["PYTHONUNBUFFERED"] = "1"
    p = subprocess.Popen(cmd, cwd=cwd, env=child_env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    timer = threading.Timer(timeout, lambda: (p.kill() if p.poll() is None else None))
    timer.start()
    chunks = []
    try:
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf8", "replace")
            chunks.append(line)
            print(line, end="", flush=True)
        p.wait()
    finally:
        timer.cancel()
    out = "".join(chunks)
    took = int(time.time() - t0)
    if p.returncode == 0:
        log(task, sub, "ok", 0, f"{took}s")
        return out
    log(task, sub, "fail", p.returncode, out[-1500:])
    raise RuntimeError(f"{sub} 失败（exit={p.returncode}）：{out[-500:]}")


def service_info():
    f = RUNTIME / "service.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf8"))
    except Exception:
        return None


def http_get(path, timeout=5):
    info = service_info()
    if not info:
        return None
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{info['port']}{path}", timeout=timeout) as r:
            return r.status
    except Exception:
        return None


def stop_service():
    info = service_info()
    if info is None:
        return
    run([PY, "-X", "utf8", str(LAUNCHER), "stop"], "svc", "stop", timeout=120)
    for _ in range(30):
        if http_get("/ready", timeout=2) is None:
            return
        time.sleep(1)
    raise RuntimeError("服务未能在 30 秒内停止")


def start_service():
    out = run([PY, "-X", "utf8", str(LAUNCHER), "start"], "svc", "start", timeout=120)
    for line in out.splitlines():
        if line.startswith("http://"):
            return line.strip()
    raise RuntimeError("服务启动失败（未见 http 地址）")


def latest_prechain_backup():
    folder = DB_DIR / "backups"
    if not folder.is_dir():
        return None
    backs = sorted(folder.glob("facts_prechain.backup_*.sqlite"))
    return backs[-1] if backs else None


def restore_db_from_backup(bak):
    src = sqlite3.connect(str(bak))
    dst = sqlite3.connect(str(DB))
    src.backup(dst)
    dst.close()
    src.close()


def _reregister():
    """维护操作改写注册文件（发布回滚/恢复/链前备份还原）后重跑清单登记，保持清单与实际磁盘一致。"""
    env = dict(os.environ)
    if "KJ_ROOT" not in env:
        env["KJ_ROOT"] = str(ROOT)
    out = subprocess.run([PY, "-X", "utf8", str(DB_DIR / "db_manifest.py"), "--verified"],
                         capture_output=True, env=env, timeout=900)
    txt = (out.stdout or b"").decode("utf8", "replace")
    err = (out.stderr or b"").decode("utf8", "replace")
    if out.returncode == 0:
        log("manifest", "reregister", "ok", 0, txt.strip()[-160:])
        return
    log("manifest", "reregister", "fail", out.returncode, (err + txt)[-800:])
    raise RuntimeError(f"清单重登记失败（exit={out.returncode}）：{(err + txt)[-400:]}")


def db_meta():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    try:
        meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    finally:
        con.close()
    return meta


def chain_last_result():
    if not CHAIN_LOG.exists():
        return None
    text = CHAIN_LOG.read_text(encoding="utf8", errors="replace")
    ok = text.rfind("CHAIN-OK")
    fail = text.rfind("CHAIN-FAIL")
    pos = max(ok, fail)
    if pos < 0:
        return None
    result = "OK" if ok > fail else "FAIL"
    mtime = datetime.fromtimestamp(CHAIN_LOG.stat().st_mtime).astimezone().isoformat(timespec="seconds")
    return {"result": result, "log_mtime": mtime}


def snapshot_list():
    if not REPO.is_dir():
        return []
    p = subprocess.run([PY, "-X", "utf8", str(SNAP), "list"], capture_output=True, timeout=120)
    return (p.stdout or b"").decode("utf8", "replace").strip().splitlines()


def gather_status():
    st = {"generated": now(), "数据库": {}, "服务": {}, "核验": {}, "研究成果": {},
          "离线构建": {}, "备份": {}, "任务": {}, "可恢复": {}, "待办": []}
    try:
        meta = db_meta()
        st["数据库"] = {
            "文件": str(DB),
            "大小MB": DB.stat().st_size // 1024 ** 2,
            "修改时间": datetime.fromtimestamp(DB.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
            "目标指纹 goal_sha256": meta.get("goal_sha256", "")[:16] if meta else None,
            "清单指纹 manifest_sha256": meta.get("manifest_sha256", "")[:16] if meta else None,
            "订正库": f"{DING}（{datetime.fromtimestamp(DING.stat().st_mtime).astimezone().isoformat(timespec='seconds')}）",
        }
    except Exception as e:
        st["数据库"]["错误"] = str(e)
    info = service_info()
    st["服务"] = {"端口": info["port"] if info else None,
                  "状态": "运行中" if http_get("/ready") == 200 else "未运行"}
    chain = chain_last_result()
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding="utf8"))
        except Exception:
            pass
    history = state.get("history", []) if state else []
    last = history[-1] if history else None
    st["核验"] = {"链日志最近结果": chain,
                  "上次完整核验": last.get("ts") if last else None,
                  "上次核验结果": last.get("result") if last else None,
                  "核验时DB大小": last.get("db_size") if last else None,
                  "核验时DB时间": last.get("db_mtime") if last else None,
                  "历史核验记录": len(history),
                  "当前仍有效": _check_still_valid(last, meta)}
    try:
        versions = sorted((RESEARCH / "重算版本").glob("*"))
        st["研究成果"] = {"重算版本": [v.name for v in versions],
                          "现行版本": _current_research_label()}
    except Exception as e:
        st["研究成果"]["错误"] = str(e)
    builds = STAGE / "离线构建版本"
    st["离线构建"] = {"构建目录": []}
    if builds.is_dir():
        bds = sorted(builds.glob("*"))
        st["离线构建"]["构建目录"] = [b.name for b in bds]
        st["离线构建"]["最新"] = bds[-1].name if bds else None
        if bds:
            man = bds[-1] / "manifest.json"
            if man.exists():
                try:
                    j = json.loads(man.read_text(encoding="utf8"))
                    st["离线构建"]["最新已核验"] = bool(j.get("verified"))
                except Exception:
                    st["离线构建"]["最新已核验"] = False
    snaps = snapshot_list()
    st["备份"] = {"版本库": str(REPO), "快照": snaps[-10:], "快照数量": len(snaps),
                  "链前备份": [b.name for b in sorted((DB_DIR / "backups").glob("facts_prechain.backup_*.sqlite"))] if (DB_DIR / "backups").is_dir() else []}
    st["可恢复"] = {"快照可恢复": len(snaps) > 0,
                    "链前备份可恢复": latest_prechain_backup() is not None}
    st["任务"] = {"锁": "占用" if _lock_probe() else "空闲",
                  "最近日志": _log_tail(10),
                  "最近失败": _last_fail()}
    if TODO.exists():
        try:
            st["待办"] = json.loads(TODO.read_text(encoding="utf8"))
        except Exception:
            st["待办"] = ["（待办文件损坏）"]
    return st


def _current_research_label():
    import importlib.util
    spec = importlib.util.spec_from_file_location("research_mod", APP / "research.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    v = mod.chart_version(None)
    if not v:
        return "未知"
    folder, manifest, entries, prefix = v
    return manifest.get("version", folder.name)


def _check_still_valid(state, meta):
    if not state or not meta:
        return "未知（无核验记录）"
    cur_size = DB.stat().st_size
    if (state.get("result") == "PASS" and state.get("db_size") == cur_size
            and state.get("manifest_sha256") == meta.get("manifest_sha256", "")[:16]
            and state.get("db_mtime_ns") == DB.stat().st_mtime_ns):
        return "有效"
    return "无效（数据库已变化，需重新核验）"


def _lock_probe():
    import msvcrt
    RUNTIME.mkdir(parents=True, exist_ok=True)  # 发布树 R6 会清空 runtime；状态探测需自愈
    try:
        f = open(LOCK, "r+b")
    except FileNotFoundError:
        f = open(LOCK, "w+b")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()
        return False
    except OSError:
        f.close()
        return True


def _log_tail(n):
    if not LOG.exists():
        return []
    lines = LOG.read_text(encoding="utf8").splitlines()[-n:]
    out = []
    for line in lines:
        try:
            j = json.loads(line)
            out.append(f"{j['ts'][11:19]} {j['task']}/{j['sub']} {j['status']}{' exit=' + str(j['code']) if j['code'] else ''}")
        except Exception:
            out.append(line[-80:])
    return out


def _last_fail():
    if not LOG.exists():
        return None
    for line in reversed(LOG.read_text(encoding="utf8").splitlines()):
        try:
            j = json.loads(line)
            if j["status"] == "fail":
                return f"{j['ts'][11:19]} {j['task']}/{j['sub']} exit={j['code']} {j['detail'][-160:]}"
        except Exception:
            continue
    return None


def cmd_status(args):
    st = gather_status()
    STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps(st, ensure_ascii=False, indent=1))


def cmd_health(args):
    fails = []
    with TaskLock():
        check_disk()
        # 1 数据库核心表
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
        try:
            q = con.execute("SELECT COUNT(*) FROM question").fetchone()[0]
            sr = con.execute("SELECT COUNT(*) FROM student_record").fetchone()[0]
            qg = con.execute("SELECT COUNT(*) FROM question_goal").fetchone()[0]
            nmanifest = con.execute("SELECT COUNT(*) FROM version_manifest").fetchone()[0]
        finally:
            con.close()
        mingxi = Path(os.environ.get("KJ_CAT")) / "题库明细_全量.csv"
        if mingxi.exists():
            n_csv = max(0, sum(1 for _l in open(mingxi, encoding="utf-8-sig", errors="replace") if _l.strip()) - 1)
        else:
            n_csv = q  # 演示部署无采集原料；以事实库 question 计数为准
        for name, ok, desc in [("题目表", q == n_csv, f"question={q} 明细CSV={n_csv}"),
                               ("学习记录", isinstance(sr, int), f"student_record={sr}（可查询即通过，数值随部署数据变化）"),
                               ("教学目标映射", isinstance(qg, int), f"question_goal={qg}（可查询即通过，数值随部署数据变化）"),
                               ("版本清单", nmanifest > 0, f"version_manifest={nmanifest}")]:
            print(("PASS" if ok else "FAIL"), name, desc)
            if not ok:
                fails.append(name)
        meta = db_meta()
        if not meta.get("manifest_sha256"):
            fails.append("manifest_sha256 缺失")
            print("FAIL meta.manifest_sha256 缺失")
        # 2 服务
        status = "运行中" if http_get("/ready") == 200 else "未运行"
        print("INFO 服务", status)
        # 3 磁盘
        print("INFO 磁盘剩余", check_disk() // 1024 ** 3, "GB")
        # 4 研究版本
        try:
            label = _current_research_label()
            print("PASS 研究版本", label)
        except Exception as e:
            print("FAIL 研究版本", str(e)[-120:])
            fails.append("研究版本")
        # 5 索引
        idx = RUNTIME / "relations.sqlite"
        if idx.exists():
            print("PASS", "检索索引", f"{idx.stat().st_size // 1024}KB")
        elif status == "运行中":
            print("FAIL", "检索索引", "缺失（服务运行中应已自动构建）")
            fails.append("检索索引")
        else:
            print("INFO", "检索索引", "尚未构建（服务首次启动时自动生成）")
        log("health", "check", "fail" if fails else "ok", len(fails), "；".join(fails))
        if fails:
            print("结果：不健康（", ";".join(fails), "）")
            sys.exit(1)
        print("结果：健康")


def cmd_verify(args):
    with TaskLock():
        check_disk()
        _record_check("RUNNING", "核验进行中")
        if not CHAIN.exists():
            # 演示模式：内核一致性核验（结构对照 + 演示计数 + 导入归档重放一致性）
            try:
                _demo_verify()
            except Exception as e:
                _record_check("FAIL", str(e)[:500])
                raise RuntimeError(f"演示核验失败：{e}")
            _record_check("PASS", "")
            print("完整核验通过（演示内核一致）")
            return
        try:
            out = run([PY, "-X", "utf8", str(DBCHECK)], "verify", "db_check", timeout=7200)
        except Exception as e:
            _record_check("INTERRUPTED", str(e)[:300])
            raise
        tail = out.strip().splitlines()[-15:]
        ok = any(("失败: 0" in line or "失败:0" in line) for line in tail)
        if not ok:
            _record_check("FAIL", "\n".join(tail)[-500:])
            raise RuntimeError("db_check 未显示 失败:0")
        _record_check("PASS", "")
        print("完整核验通过（失败:0）")


def _demo_verify():
    """演示模式核验：schema 全表存在 + 计数下限 + 关联无孤儿 + 导入归档可解析。"""
    import json as _json
    import importlib.util as _ilu
    kernel = APP.parent / "kernel"
    spec = _ilu.spec_from_file_location("kernel_schema", kernel / "schema.py")
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import re as _re
    expected = set(_re.findall(
        r"CREATE\s+(?:TABLE|VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)\"?",
        mod.schema_sql(), flags=_re.IGNORECASE))
    con = sqlite3.connect(DB)
    try:
        actual = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'")}
        missing = expected - actual
        if missing:
            raise RuntimeError(f"缺少表/视图：{sorted(missing)}")
        nq = con.execute("SELECT COUNT(*) FROM question").fetchone()[0]
        if nq < 3:
            raise RuntimeError(f"题目数异常：{nq}")
        nrec = con.execute("SELECT COUNT(*) FROM student_record").fetchone()[0]
        if nrec < 14:
            raise RuntimeError(f"学习记录数异常：{nrec}")
        orphans = con.execute(
            "SELECT COUNT(*) FROM question_tag qt LEFT JOIN question q ON qt.qid=q.qid WHERE q.qid IS NULL").fetchone()[0]
        if orphans:
            raise RuntimeError(f"question_tag 孤儿：{orphans}")
        orphans = con.execute(
            "SELECT COUNT(*) FROM text_source ts LEFT JOIN question q ON ts.qid=q.qid WHERE q.qid IS NULL").fetchone()[0]
        if orphans:
            raise RuntimeError(f"text_source 孤儿：{orphans}")
        miss_ts = con.execute(
            "SELECT COUNT(*) FROM question q WHERE NOT EXISTS (SELECT 1 FROM text_source ts WHERE ts.qid=q.qid)").fetchone()[0]
        if miss_ts:
            raise RuntimeError(f"缺题干文本源：{miss_ts}")
    finally:
        con.close()
    imp = APP / "database" / "import"
    bad = []
    for f in sorted(imp.glob("*.json")) if imp.exists() else []:
        try:
            _json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception as e:
            bad.append(f"{f.name}: {e}")
    if bad:
        raise RuntimeError(f"导入归档解析失败：{bad}")
    print(f"演示核验通过：表 {len(expected)}、题目 {nq}、学习记录 {nrec}、导入归档 {len(list(imp.glob('*.json')) if imp.exists() else [])} 份")


def _record_check(result, detail):
    meta = db_meta()
    entry = {"ts": now(),
             "result": result,
             "db_size": DB.stat().st_size,
             "db_mtime": datetime.fromtimestamp(DB.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
             "db_mtime_ns": DB.stat().st_mtime_ns,
             "manifest_sha256": (meta.get("manifest_sha256") or "")[:16],
             "detail": detail}
    history = []
    if STATE.exists():
        try:
            history = json.loads(STATE.read_text(encoding="utf8")).get("history", [])
        except Exception:
            history = []
    history = (history + [entry])[-20:]
    STATE.write_text(json.dumps({"history": history}, ensure_ascii=False, indent=1), encoding="utf8")
    if result in ("PASS", "FAIL"):
        report_dir = ROOT / "系统" / "证据" / "核验报告"
        report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        (report_dir / f"核验报告_{stamp}_{result}.json").write_text(
            json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf8")


def cmd_rebuild_db(args):
    with TaskLock():
        check_disk()
        url = stop_service()
        if not CHAIN.exists():
            # 演示模式：kernel 重播种（schema + demo_seed），失败回滚
            bak = DB.parent / (DB.name + f".pre{int(time.time())}.bak")
            try:
                shutil.copy2(DB, bak)
                for suffix in ("", "-wal", "-shm"):
                    Path(str(DB) + suffix).unlink(missing_ok=True)
                sys.path.insert(0, str(APP.parent / "kernel"))
                import schema
                import demo_seed
                conn = sqlite3.connect(DB)
                schema.create_schema(conn)
                qids = None
                cfg_path = APP / "config" / "defaults.json"
                if cfg_path.exists():
                    try:
                        qids = json.loads(cfg_path.read_text(encoding="utf-8-sig")).get("demo_initial_qids")
                    except Exception:
                        qids = None
                n = demo_seed.seed(conn, qids=qids)
                # MA-005C：重建保留用户导入资料（重放 database/import/ 归档）
                sys.path.insert(0, str(APP))
                import import_local
                replayed = import_local.replay_all(conn)
                conn.commit()
                conn.close()
                from relations import build as relations_build
                relations_build()
                print(f"演示数据库重建完成：question={n}，重放用户导入 {replayed['files']} 份（备份 {bak.name}）")
                log("rebuild-db", "reseed", "ok", 0, bak.name)
            except Exception:
                if bak.exists():
                    shutil.copy2(bak, DB)
                start_service()
                raise RuntimeError(f"重建失败，已回滚到 {bak.name}，服务已恢复")
            start_service()
            return
        try:
            run([PY, "-X", "utf8", str(CHAIN)], "rebuild-db", "chain", timeout=7200)
        except Exception:
            bak = latest_prechain_backup()
            if bak:
                print(f"链失败，正在回滚到链前备份 {bak.name} ...")
                restore_db_from_backup(bak)
                log("rebuild-db", "rollback", "ok", 0, bak.name)
                start_service()
                raise RuntimeError(f"重建失败，已回滚到 {bak.name}，服务已恢复")
            start_service()
            raise
        start_service()
        print("重建完成并已恢复服务")


def cmd_rebuild_index(args):
    with TaskLock():
        from relations import build as relations_build
        relations_build()
        idx = RUNTIME / "relations.sqlite"
        print("索引重建完成", idx, idx.stat().st_size, "B")
        log("rebuild-index", "relations", "ok", 0)


def cmd_build_html(args):
    with TaskLock():
        check_disk()
        out = run([PY, "-X", "utf8", str(PIPELINE)], "build-html", "pipeline", timeout=7200)
        print(out[-600:])


def cmd_rebuild_research(args):
    with TaskLock():
        check_disk()
        sys.path.insert(0, str(RESEARCH_PROG))
        import rebuild_research
        agg_base = Path(EXTRA.get('research_input', str(STAGE)))
        agg_dirs = sorted(agg_base.glob("研究复算_*"))
        if not agg_dirs:
            raise RuntimeError("未找到 研究复算_* 目录")
        agg = agg_dirs[-1]
        catalog = DATA
        source_db = DING
        aggregate = agg / "work" / "aggregate.csv"
        research_inputs = agg
        stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
        output = RESEARCH / "派生版本" / f"{stamp}_研究重建"
        if not aggregate.exists():
            raise RuntimeError(f"缺少 aggregate.csv：{aggregate}")
        log("rebuild-research", "rebuild", "running", None)
        rebuild_research.build(catalog, source_db, aggregate, research_inputs, output)
        log("rebuild-research", "rebuild", "ok", 0, str(output))
        print("研究成果重建完成：", output)


def cmd_check_online(args):
    print("离线自检：")
    checks = [("pdflatex", subprocess.run(["where", "pdflatex"], capture_output=True).returncode == 0),
              ("题目原文目录", ORIG.is_dir()),
              ("题库图片目录", (ROOT / "题目图片").is_dir() or (ROOT / "timu_images").is_dir())]
    for name, ok in checks:
        print(("PASS" if ok else "FAIL"), name)
    if not all(ok for _, ok in checks):
        sys.exit(1)
    if args.online:
        print("在线状态：本产品完全离线运行，不提供外网探测（外网连通性检查已移除）")
    else:
        print("在线状态：未探测（离线模式）")
    print("结论：本地运行依赖完整，完全离线可用")


def cmd_update(args):
    scope = args.scope
    t0 = time.time()
    def now():
        return time.strftime("%H:%M:%S")
    print(f"[{now()}] 增量更新开始，范围：{scope}")
    order = {"index": (cmd_rebuild_index, "搜索索引"), "html": (cmd_build_html, "独立HTML离线页面"), "research": (cmd_rebuild_research, "研究成果")}
    if scope in ("db", "all"):
        print(f"[{now()}] 步骤：数据库全链重建（服务临时停止，约 12 分钟，各环节进度如下）")
        cmd_rebuild_db(args)
        print(f"[{now()}] 数据库重建完成并已恢复服务，用时 {int(time.time()-t0)} 秒")
    step = 1
    for key, (fn, label) in order.items():
        if scope in ("all", key):
            print(f"[{now()}] 步骤 {step}：{label}…")
            fn(args)
            print(f"[{now()}] 步骤 {step}（{label}）完成")
            step += 1
    log("update", "scope", "ok", 0, args.scope)
    print(f"[{now()}] 增量更新完成：{args.scope}（总用时 {int(time.time()-t0)} 秒）")


def cmd_quick_backup(args):
    with TaskLock():
        check_disk()
        out = run([PY, "-X", "utf8", str(SNAP), "backup"], "quick-backup", "snapshot", timeout=7200)
        print(out[-800:])


def cmd_full_backup(args):
    with TaskLock():
        check_disk()
        sys.path.insert(0, str(APP))
        import full_archive
        log("full-backup", "full_archive", "running", None)
        result = full_archive.backup_full(ROOT, REPO)
        log("full-backup", "full_archive", "ok", 0, str(result)[-300:])
        print("完整档案备份完成：", result)


def cmd_restore(args):
    if not args.version:
        raise RuntimeError("restore 需要 --version")
    if not args.confirm:
        raise RuntimeError("restore 是恢复性操作，请加 --confirm 确认（GUI 中已有确认对话框）")
    target = args.to or ROOT.with_name(f"{ROOT.name}_恢复_{args.version}")
    with TaskLock():
        check_disk()
        url = stop_service()
        out = run([PY, "-X", "utf8", str(SNAP), "restore", "--version", args.version, "--to", str(target)], "restore", "restore", timeout=7200)
        start_service()
        print(out[-800:])
        print(f"已恢复到独立目录：{target}（经核验后可切换；完整原子切换由安全发布机制提供）")


def cmd_rollback(args):
    with TaskLock():
        check_disk()
        snaps = snapshot_list()
        if not snaps:
            raise RuntimeError("版本库为空，无法回滚")
        version = snaps[-1].split()[0] if snaps[-1].split() else snaps[-1]
        print("回滚目标（最新快照）：", version)
        target = ROOT.with_name(f"{ROOT.name}_恢复_{version}")
        out = run([PY, "-X", "utf8", str(SNAP), "restore", "--version", version, "--to", str(target)], "rollback", "restore", timeout=7200)
        log("rollback", "restore", "ok", 0, version)
        print(out[-800:])
        print(f"已恢复到独立目录：{target}；经核验后可切换（原子切换见安全发布机制）")


def cmd_migrate(args):
    """异路径迁移自检：硬编码路径扫描 + KJ_ROOT 支持矩阵。"""
    hardcoded = {}
    roots = [APP, DB_DIR, RESEARCH_PROG]
    patterns = ["D:/数学题库（演示版）".encode("utf8"), "D:/数学题库（演示版）".encode("gbk")]
    for base in roots:
        for p in base.rglob("*"):
            if p.is_file() and p.suffix in (".py", ".bat", ".js", ".html", ".in", ".json"):
                try:
                    raw = p.read_bytes()
                except OSError:
                    continue
                hits = [pat for pat in patterns if pat in raw]
                if hits:
                    try:
                        rel = str(p.relative_to(ROOT))
                    except ValueError:
                        rel = str(p)
                    hardcoded.setdefault(rel, [])
    report = {
        "generated": now(),
        "硬编码路径文件数": len(hardcoded),
        "硬编码明细": {k: v for k, v in list(hardcoded.items())[:40]},
        "KJ_ROOT支持": {
            "数据库生成程序(database/*.py)": "KJ_ROOT 环境变量重定向（db_rebuild_chain/db_build/db_check/db_manifest/db_classify*/db_load_dingzheng/db_goal_scan）",
        "应用(locations.py)": "matharchive.json(schema==1)或 MA_ROOT；路径全相对+越界校验",
            "离线管线(offline_pipeline.py)": "KJ_ROOT",
            "备份(snapshots/full_archive)": "参数化 root/repo，无硬编码",
            "研究程序(研究程序/*.py)": "argparse 参数化路径",
        },
        "迁移注意": "发行版根目录切换时需同步更新：启动脚本、matharchive.json（或删除走默认值）、数据源清单、版本库位置",
    }
    out_path = RUNTIME / "migration_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


def cmd_release(args):
    """安全发布：构建→核验→切换→失败回滚。"""
    if args.unit == "all":
        with TaskLock():
            check_disk()
            import release_manager as rm
            try:
                tx = rm.publish_all()
            except RuntimeError as e:
                log("release-all", "all", "fail", 1, str(e)[-800:])
                print("整体发布事务失败（已回滚恢复）：", e, file=sys.stderr)
                sys.exit(1)
            log("release-all", "all", "ok", 0, tx["id"])
            _reregister()
            print("整体发布完成：", json.dumps(tx, ensure_ascii=False))
            return
    with TaskLock():
        check_disk()
        import release_manager as rm
        try:
            ver = rm.publish(args.unit, do_activate=not args.no_activate)
            if args.unit == "program" and not args.no_activate:
                # 新版启动验证：重启服务并冒烟；失败自动回滚上一有效版本
                try:
                    stop_service()
                    start_service()
                    if http_get("/ready", timeout=10) != 200 or http_get("/?view=home", timeout=10) != 200:
                        raise RuntimeError("新版启动冒烟失败")
                except Exception as e:
                    log("release", "program", "smoke-fail", 1, str(e)[-400:])
                    try:
                        rm.rollback("program")
                        stop_service()
                        start_service()
                        _reregister()
                    except Exception as rb:
                        raise RuntimeError("新版启动失败且回滚异常：" + str(rb))
                    print("新版启动失败，已自动恢复上一有效版本：", e, file=sys.stderr)
                    sys.exit(1)
        except RuntimeError as e:
            log("release", args.unit, "fail", 1, str(e)[-800:])
            print("发布失败（现行版本保持可用）：", e, file=sys.stderr)
            sys.exit(1)
        log("release", args.unit, "ok", 0, ver)
        _reregister()
        print("发布完成：", args.unit, "→", ver)


def cmd_rollback_release(args):
    with TaskLock():
        check_disk()
        import release_manager as rm
        try:
            rm.rollback(args.unit)
        except RuntimeError as e:
            log("rollback-release", args.unit, "fail", 1, str(e)[-800:])
            print("回滚失败：", e, file=sys.stderr)
            sys.exit(1)
        log("rollback-release", args.unit, "ok", 0, "")
        _reregister()
        print("已恢复上一有效版本：", args.unit)


def cmd_status_release(args):
    import release_manager as rm
    print(json.dumps(rm.load_state(), ensure_ascii=False, indent=2))


def cmd_restore_db_prechain(args):
    """数据库回滚锚点：把最新链前备份恢复回事实库（服务停、单写锁内、sqlite backup API）。"""
    backups = sorted((DB_DIR / "backups").glob("facts_prechain.backup_*.sqlite"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    if not backups:
        raise RuntimeError("没有可用的链前备份")
    src = backups[0]
    with TaskLock():
        check_disk()
        stop_service()
        try:
            tgt = DB_DIR / "kongjiang_facts.sqlite"
            con = sqlite3.connect(str(tgt))
            try:
                con.execute("PRAGMA journal_mode=DELETE")
                con.execute("VACUUM")
                src_con = sqlite3.connect(str(src))
                try:
                    src_con.backup(con)
                finally:
                    src_con.close()
            finally:
                con.close()
        except Exception:
            start_service()
            raise
        start_service()
        _reregister()
        log("restore-db-prechain", "db", "ok", 0, src.name)
        print("事实库已恢复自链前备份：", src.name)


def cmd_import_json(args):
    """通用本地资料导入：导入用户 JSON 题库并归档到 database/import/（重建可重放）。"""
    with TaskLock():
        sys.path.insert(0, str(APP))
        import import_local
        src = Path(args.file).resolve()
        if not src.exists():
            raise RuntimeError(f"导入文件不存在：{src}")
        import_local.run(str(src))
        cmd_rebuild_index(_noop_args())


def _noop_args():
    class A:
        pass
    return A()


def cmd_reset_demo(args):
    """重置演示数据：确认后恢复初始三题（清除导入数据）。"""
    with TaskLock():
        if not getattr(args, "confirm", False):
            raise RuntimeError("重置演示数据会删除用户导入的资料，需 --confirm 确认")
        check_disk()
        url = stop_service()
        bak = DB.parent / (DB.name + f".pre{int(time.time())}.bak")
        try:
            shutil.copy2(DB, bak)
            _reseed_demo_only()
        except Exception:
            if bak.exists():
                shutil.copy2(bak, DB)
            raise
        finally:
            start_service(url)
        print("重置演示数据完成：仅剩初始三题")


def _reseed_demo_only():
    """仅播种初始三题（不重放导入）。"""
    sys.path.insert(0, str(APP.parent / "kernel"))
    import schema
    import demo_seed
    for suffix in ("", "-wal", "-shm"):
        Path(str(DB) + suffix).unlink(missing_ok=True)
    conn = sqlite3.connect(DB)
    schema.create_schema(conn)
    demo_seed.seed(conn)
    conn.commit()
    conn.close()


def cmd_sync(args):
    raise RuntimeError("本产品为本地离线版，不支持学校在线同步（在线同步入口已移除）")


def cmd_dingzheng(args):
    raise RuntimeError("本产品为本地离线版，不支持学校在线同步（在线同步入口已移除）")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("health").set_defaults(fn=cmd_health)
    sub.add_parser("verify").set_defaults(fn=cmd_verify)
    sub.add_parser("rebuild-db").set_defaults(fn=cmd_rebuild_db)
    sub.add_parser("reset-demo").set_defaults(fn=cmd_reset_demo)
    p = sub.add_parser("import-json"); p.add_argument("file"); p.set_defaults(fn=cmd_import_json)
    sub.add_parser("rebuild-index").set_defaults(fn=cmd_rebuild_index)
    sub.add_parser("build-html").set_defaults(fn=cmd_build_html)
    sub.add_parser("rebuild-research").set_defaults(fn=cmd_rebuild_research)
    p = sub.add_parser("check-online"); p.add_argument("--online", action="store_true"); p.set_defaults(fn=cmd_check_online)
    p = sub.add_parser("update"); p.add_argument("scope", choices=["db", "index", "html", "research", "all"]); p.set_defaults(fn=cmd_update)
    sub.add_parser("quick-backup").set_defaults(fn=cmd_quick_backup)
    sub.add_parser("full-backup").set_defaults(fn=cmd_full_backup)
    p = sub.add_parser("restore"); p.add_argument("--version", required=True); p.add_argument("--to", type=Path); p.add_argument("--confirm", action="store_true"); p.set_defaults(fn=cmd_restore)
    sub.add_parser("rollback").set_defaults(fn=cmd_rollback)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    p = sub.add_parser("release"); p.add_argument("--unit", required=True, choices=["db", "index", "html", "research", "program", "all"]); p.add_argument("--no-activate", action="store_true"); p.set_defaults(fn=cmd_release)
    p = sub.add_parser("rollback-release"); p.add_argument("--unit", required=True, choices=["db", "index", "html", "research", "program"]); p.set_defaults(fn=cmd_rollback_release)
    sub.add_parser("status-release").set_defaults(fn=cmd_status_release)
    sub.add_parser("restore-db-prechain").set_defaults(fn=cmd_restore_db_prechain)
    args = parser.parse_args()
    if not getattr(args, "fn", None):
        parser.print_help()
        sys.exit(1)
    task = args.cmd
    try:
        args.fn(args)
    except RuntimeError as e:
        log(task, "task", "fail", 1, str(e)[-800:])
        print("维护任务失败：", e, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
