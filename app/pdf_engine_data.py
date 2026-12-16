"""TASK-001B：PDF 引擎实时数据层。

- 题号/来源/原卷题号/标签/讲义条目/使用次数/正确率 -> 统一事实库 kongjiang_facts.sqlite
- 课时目标/讲义目标/双基梳理/客观目标文本 -> 映射文件（题库题目分类）
- 题干/答案/解答的矢量原件索引与 PDF -> 题目原文（排版 / 原版PDF / 原版解答 / 学案双基）
所有文件路径由 locations.ROOT / ORIG / PATHS 派生，可被 matharchive.json 重定向。
"""
import csv
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

try:
    import fitz
except ImportError:
    fitz = None

from lectures import ordered
from locations import APP, DATA, EXTRA, ORIG, PATHS, ROOT

ENGINE = Path(PATHS['math_script']).parent.parent   # 题库题目分类/PDF导出（配置驱动）
REPRO = ENGINE.parent / "复现说明"                  # 题库题目分类/复现说明
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(REPRO))

from print_assets import fonts, formula_art        # noqa: E402
from tree_common import parse_range                # noqa: E402

SOURCES = Path(EXTRA.get('sources', str(ROOT / '题目')))
SCAN_JSON = ENGINE.parent / "目标映射" / "讲义目标扫描.json"
USAGE_CSV = ENGINE.parent / "使用记录" / "使用记录_班级总表.csv"
PAIBAN = ORIG / "排版" / "索引.json"
PAIBAN_FIELDS = ORIG / "排版" / "字段索引.json"
PDF_IDX = ORIG / "原版PDF" / "索引.json"
ANSWER_IDX = ORIG / "原版解答" / "索引.json"
OLD_TEX = ORIG / "疑似旧版（2022归档）" / "TeX"    # 历史版本TeX（仅历史研究导出）
OLD_CACHE = APP.parent / "runtime" / "oldtex"      # 历史TeX按需排版缓存（派生、可重建）
_QV = None                                        # question_version 摘要缓存（old_2022）
WATERMARK = "数学题库演示组 版权所有"

_RANGE = re.compile(r"(\d{1,6})(?:\s*[:：~～–-]\s*(\d{1,6}))?")
_CLS = re.compile(r"\d{4}届(高[一二三]).*")
_AI = re.compile(r"generated\s*by|AI\s*(?:生成|解答)", re.I)


class ManifestDriftError(RuntimeError):
    """版本清单与磁盘现状漂移（数据被外部改动但未重建库）。"""


class ExportConflictError(RuntimeError):
    """单次导出期间事实库被并发改动，导出中止（应重试）。"""


_MANIFEST_CACHE = {"sha": None, "checked": 0.0}
_MANIFEST_TTL = 60.0


def _manifest_rows(connection):
    return [{"name": r[0], "kind": r[1], "path": r[2], "size": r[3], "mtime": r[4], "sha256": r[5], "built_at": r[6]}
            for r in connection.execute(
                "select name,kind,path,size,mtime,sha256,built_at from version_manifest")]


def _manifest_canonical(rows):
    # 与 db_manifest.py/db_check.py 统一：facts_db 行 size 置 None（排除自指量）
    base = sorted([[r["name"], r["kind"], r["path"],
                    (None if r["name"] == "facts_db" else r["size"]),
                    r["mtime"], r["sha256"], r["built_at"]] for r in rows],
                  key=lambda v: v[0])
    return hashlib.sha256(json.dumps(base, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _validate_manifest(rows):
    """校验 8 类版本清单与磁盘现状（60s 缓存）。漂移 → ManifestDriftError。"""
    global _MANIFEST_CACHE
    msha = _manifest_canonical(rows)
    if _MANIFEST_CACHE["sha"] == msha and time.time() - _MANIFEST_CACHE["checked"] < _MANIFEST_TTL:
        return
    drift = []
    for r in rows:
        p = os.path.normpath(os.path.join(ROOT, r["path"]))
        if not os.path.exists(p):
            drift.append((r["name"], "missing"))
            continue
        st = os.stat(p)
        if r["kind"] == "事实库":
            if r["size"] != st.st_size:
                drift.append((r["name"], "size", r["size"], st.st_size))
            continue
        if r["kind"] == "链输入" and str(r["sha256"] or "").startswith("agg:"):
            ext = ".txt" if str(r["name"]).endswith("usage_txt") else (
                ".xlsx" if str(r["name"]).endswith("box_students") else ".tex")
            n = total = 0
            for dp, _dn, fns in os.walk(p):
                for fn in fns:
                    if fn.lower().endswith(ext):
                        total += os.path.getsize(os.path.join(dp, fn))
                        n += 1
            if r["size"] != total or f"agg:{n}:" not in (r["sha256"] or ""):
                drift.append((r["name"], "agg", r["size"], total, r["sha256"], n))
            continue
        if r["kind"] == "资产索引":
            n = total = 0
            for dp, _dn, fns in os.walk(p):
                for fn in fns:
                    if fn.lower().endswith(".png"):
                        total += os.path.getsize(os.path.join(dp, fn))
                        n += 1
            if r["size"] != total or r["sha256"] != f"count={n}":
                drift.append((r["name"], "images", r["size"], total, r["sha256"], n))
            continue
        # mtime 不参与漂移判定：恢复/回滚重写内容相同的文件会合法改变 mtime。
        if r["size"] != st.st_size:
            drift.append((r["name"], "stat", r["size"], st.st_size))
            continue
        if r["kind"] in ("学习记录", "发布件"):
            continue  # 大文件 stat 级；内容由 db_check 深验
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        if h != r["sha256"]:
            drift.append((r["name"], "sha", (r["sha256"] or "")[:12], h[:12]))
    if drift:
        raise ManifestDriftError("版本清单漂移: " + repr(drift[:5]))
    _MANIFEST_CACHE.update(sha=msha, checked=time.time())


def parse_expression(connection, value):
    """按离线引擎语义解析题号/题号区间/讲义号，返回 (qids, lids)。"""
    connection.row_factory = sqlite3.Row
    tokens = [t.strip() for t in re.split(r"[,，;；\n]+", (value or "").strip()) if t.strip()]
    if not tokens:
        raise ValueError("请输入题号、题号区间或讲义号")
    lecs = {r[0]: r[1] for r in connection.execute("select lecture_id,name from lecture")}
    lids = {t for t in tokens if t in lecs}
    qid_tokens = {t for t in tokens if t not in lecs and not _RANGE.fullmatch(t)
                  and connection.execute("select 1 from question where qid=?", (t,)).fetchone()}
    unknown = [t for t in tokens if t not in lecs and t not in qid_tokens and not _RANGE.fullmatch(t)]
    if unknown:
        raise ValueError("无法识别题号或讲义号：" + "、".join(unknown))
    qids = set(qid_tokens)
    for token in tokens:
        m = _RANGE.fullmatch(token)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a > b:
            raise ValueError(f"题号区间起点大于终点：{token}")
        found = {r[0] for r in connection.execute(
            "select qid from question where qid between ? and ?", (f"{a:06d}", f"{b:06d}"))}
        if not found:
            raise ValueError(f"题库中没有 {token}")
        qids.update(found)
    for lid in lids:
        qids.update(row["qid"] for row in ordered(connection, lid))
    return qids, lids


@lru_cache(maxsize=1)
def _usage():
    out = defaultdict(list)
    try:
        f = USAGE_CSV.open(encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return {}
    with f:
        for row in csv.DictReader(f):
            label = (row.get("班级标签") or "").strip()
            if not label:
                continue
            for qid in parse_range(row.get("题号范围") or ""):
                out[f"{qid:06d}"].append(label)
    return dict(out)


def _objective_text(connection):
    """目标正文：goal.description_archive（2022 档案正文，空串=历史缺失时回退现行）+ goal_unit.description。
    与冻结构建 objective_sources() 的 951 码口径一致（899 课时目标 + 52 单元目标）。
    回退使用 case when description_archive != ''（显式区分 NULL 与空串；空串回退现行正文，
    但 goal.description_archive 原始字段不变，历史档案展示仍读原字段，不以现行冒充历史）。"""
    out = {r[0]: r[1] for r in connection.execute(
        "select code, case when description_archive != '' then description_archive else description end "
        "from goal where is_current=1")}
    out.update({r[0]: r[1] for r in connection.execute(
        "select unit, description from goal_unit")})
    return out


def _question_goals(connection):
    rank = _kcsv_rank()
    out = defaultdict(list)
    for code, qid in connection.execute(
            "select code, qid from question_goal where valid=1 and code in (select code from goal where is_current=1)"):
        out[qid].append((rank.get(code, 1 << 30), code))
    for qid in out:
        out[qid] = [c for _, c in sorted(out[qid])]
    return dict(out)


@lru_cache(maxsize=1)
def _kcsv_rank():
    """课时目标_zhao.csv 行序（冻结引擎目标展示顺序）。"""
    rank = {}
    try:
        f = (ENGINE.parent / "目标映射" / "课时目标_zhao.csv").open(encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return {}
    with f:
        for i, row in enumerate(csv.DictReader(f)):
            rank.setdefault(row["课时目标编码"].strip(), i)
    return rank


@lru_cache(maxsize=1)
def _tag_rank():
    """标签字典_层级总表.csv 行序（冻结引擎标签展示顺序）。"""
    rank = {}
    try:
        f = (ENGINE.parent / "标签字典_层级总表.csv").open(encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return {}
    with f:
        for i, row in enumerate(csv.DictReader(f)):
            rank.setdefault(row["标签"].strip(), i)
    return rank


_lock = threading.Lock()


@lru_cache(maxsize=1)
def _scan_json():
    try:
        return json.loads(SCAN_JSON.read_text("utf-8"))
    except FileNotFoundError:
        return {"lectures": {}}


def _goals_reviews(connection):
    """(goals, summaries)：讲义目标=库内 lecture_goal；双基梳理=讲义目标扫描.json 产物。"""
    goals = defaultdict(list)
    for code, lid in connection.execute(
            "select code, lecture_id from lecture_goal where valid=1 and code in (select code from goal where is_current=1) order by lecture_id, code"):
        goals[lid].append(code)
    summaries = {}
    scan = _scan_json()
    for lid, info in scan.get("lectures", {}).items():
        if info.get("review"):
            summaries[lid] = ["handout-review", info["review"]]
    return dict(goals), summaries


@lru_cache(maxsize=8)
def _math_cached(payload):
    return formula_art(json.loads(payload))


def _math(payload):
    with _lock:
        return _math_cached(payload)


@lru_cache(maxsize=8)
def _fonts(charset):
    return fonts(charset)


@lru_cache(maxsize=1)
def _fixed_chars():
    chars = set(WATERMARK)
    for path in sorted(Path(__file__).resolve().parent.glob("pdf_engine/*.js")) + \
            sorted(Path(__file__).resolve().parent.glob("pdf_engine/*.html.in")):
        chars.update(path.read_text("utf-8"))
    return "".join(sorted(chars))


@lru_cache(maxsize=1)
def _stems_index():
    out = {}
    try:
        out = json.loads(PDF_IDX.read_text("utf-8"))
    except FileNotFoundError:
        pass
    try:
        out.update(json.loads(PAIBAN.read_text("utf-8")))
    except FileNotFoundError:
        pass
    return out


@lru_cache(maxsize=1)
def _answers_index():
    out = {}
    try:
        out = json.loads(ANSWER_IDX.read_text("utf-8"))
    except FileNotFoundError:
        pass
    try:
        for qid, fields in json.loads(PAIBAN_FIELDS.read_text("utf-8")).items():
            out.setdefault(qid, {}).update(fields)
    except FileNotFoundError:
        pass
    return out


@lru_cache(maxsize=None)
def resolve_book(book):
    """把引擎中的 book 名解析为题目原文下的 PDF 文件（包含路径约束）。"""
    if book.startswith("oldtex-"):
        path = OLD_CACHE / f"{book[7:]}.pdf"
        if path.is_file():
            return path
        raise FileNotFoundError(f"历史版本原件不存在：{book}")
    if book == "handout-review":
        path = ORIG / "学案双基" / "handout-review.pdf"
    else:
        for sub in ("排版", "原版PDF", "原版解答"):
            path = ORIG / sub / f"{book}.pdf"
            if path.is_file():
                return path
        raise FileNotFoundError(f"原件不存在：{book}")
    if not path.is_file():
        raise FileNotFoundError(f"原件不存在：{book}")
    return path


def _is_ai(qid, answers):
    entry = answers.get(qid) or {}
    sol = entry.get("解答或提示")
    if not sol or not sol[1]:
        return False
    if fitz is None:
        raise RuntimeError("需要 PyMuPDF（可选开发依赖）生成解答裁片；已发布产物不依赖它")
    doc = fitz.open(resolve_book(sol[0]))
    try:
        text = doc[sol[1][0][0]].get_text()[:200]
    except Exception:
        return False
    finally:
        doc.close()
    return bool(_AI.search(text))


def _chunks(seq, n=500):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _rates(connection, qids):
    byq = defaultdict(lambda: defaultdict(set))
    for chunk in _chunks(qids):
        marks = ",".join("?" * len(chunk))
        rows = connection.execute(
            f"select qid,exam_date,sid,cls,scores from student_record where qid in ({marks})", chunk)
        for qid, exam_date, sid, cls, scores in rows:
            m = _CLS.fullmatch(cls or "")
            if not m:
                continue
            try:
                values = [float(v) for v in json.loads(scores)]
            except (ValueError, TypeError):
                continue
            if not values or not all(0 <= v <= 1 for v in values):
                continue
            byq[qid][(exam_date, sid)].add((m.group(1), all(v == 1 for v in values)))
    out = {}
    for qid, attempts in byq.items():
        entry = defaultdict(lambda: [0, 0])
        for group in attempts.values():
            if len(group) == 1:
                grade, correct = next(iter(group))
                entry[grade][0] += 1 if correct else 0
                entry[grade][1] += 1
        if entry:
            out[qid] = {g: [c, t] for g, (c, t) in entry.items()}
    return out


def build_bank(connection, qids):
    qids = sorted(qids)
    tag_rank = _tag_rank()
    tags = defaultdict(list)
    for chunk in _chunks(qids):
        marks = ",".join("?" * len(chunk))
        for qid, tag in connection.execute(
                f"select qt.qid,t.tag from question_tag qt join tag t on t.tag=qt.tag "
                f"where qt.qid in ({marks}) and t.level not like '噪声/%'", chunk):
            tags[qid].append(tag)
    for qid in tags:
        tags[qid].sort(key=lambda t: (tag_rank.get(t, 1 << 30), t))
    refs = defaultdict(list)
    for chunk in _chunks(qids):
        marks = ",".join("?" * len(chunk))
        for qid, lid, block, pos, name in connection.execute(
                f"select li.qid,li.lecture_id,li.block,li.pos,l.name from lecture_item li "
                f"join lecture l on l.lecture_id=li.lecture_id where li.qid in ({marks})", chunk):
            refs[qid].append(f"{lid} {name}, {block}, {pos}")
    usage = _usage()
    goals, summaries = _goals_reviews(connection)
    objective = _objective_text(connection)
    math = _math(json.dumps(objective, ensure_ascii=False, sort_keys=True))
    rates = _rates(connection, qids)
    q = {}
    for chunk in _chunks(qids):
        marks = ",".join("?" * len(chunk))
        for qid, source, orig in connection.execute(
                f"select qid,source,orig_no from question where qid in ({marks})", chunk):
            label = (f"{source} {orig}".rstrip() if orig else (source or ""))
            q[qid] = [label, tags.get(qid, []), refs.get(qid, []), rates.get(qid, {})]
    lec = {}
    for chunk in _chunks(qids):
        marks = ",".join("?" * len(chunk))
        for lid, name in connection.execute(
                "select l.lecture_id,l.name from lecture l where l.lecture_id in "
                "(select distinct lecture_id from lecture_item where qid in (%s))" % marks, chunk):
            lec[lid] = [name, [[row["qid"], row["block"]] for row in ordered(connection, lid)]]
    bank = {
        "usage": usage, "reviews": summaries, "q": q, "lec": lec,
        "goals": goals, "objectiveText": objective,
        "questionGoals": _question_goals(connection), "math": math,
    }
    return bank


def build_originals(qids):
    stems = _stems_index()
    answers = _answers_index()
    selected = set(qids)
    ai = {}
    for qid in sorted(selected):
        if _is_ai(qid, answers):
            ai[qid] = 1
    return {
        "stems": {q: stems[q] for q in selected if q in stems},
        "answers": {q: answers[q] for q in selected if q in answers},
        "aiSolutions": ai,
    }


# ---------- TASK-004A-2.4 历史版本（2022归档）导出支持 ----------
# 语义：question_version(kind='old_2022') 登记的历史 TeX 仅用于显式选择的历史研究导出；
# 题干按历史 TeX 现场排版（build_originals 同款管线），答案/解答不得用现行版填补。

def _old_versions(connection):
    rows = connection.execute(
        "select v.qid, v.text_digest, coalesce(t.text, '') from question_version v "
        "left join text_source t on t.qid = v.qid and t.kind = 'old' "
        "where v.kind = 'old_2022'").fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def _build_oldtex(qids):
    """按需排版历史 TeX。返回 (stems, errors)；
    stems: {qid: [book, parts]}；errors: {qid: 原因}。
    book 名带 oldtex- 前缀，由 resolve_book 解析到 OLD_CACHE。"""
    import build_originals
    qids = sorted(qids)
    stems, errors = {}, {}
    # 逐题校验：版本身份以 text_digest（登记摘要）绑定。
    # 历史 TeX 语料存在格式化变体（与登记文本仅空白差异），先做精确摘要比对，
    # 不等时再做去空白比对（内容级一致视为同版）。
    def ws(s):
        return re.sub(r"\s+", "", s)

    valid = []
    for qid in qids:
        row = _QV.get(qid)
        tex = OLD_TEX / qid[:3] / f"{qid}.tex"
        if not row:
            errors[qid] = "无历史版本登记"
            continue
        if not tex.is_file():
            errors[qid] = "历史TeX文件缺失"
            continue
        raw = tex.read_text("utf-8-sig", errors="replace").replace("\r", "")
        digest = hashlib.sha256(
            raw.replace("\n", " ").strip().encode("utf-8")).hexdigest()[:16]
        reg_digest, old_text = row
        if digest == reg_digest:
            valid.append(qid)
            continue
        if old_text and hashlib.sha256(ws(raw).encode("utf-8")).hexdigest()[:16] \
                == hashlib.sha256(ws(old_text).encode("utf-8")).hexdigest()[:16]:
            valid.append(qid)  # 格式化变体：内容一致
            continue
        errors[qid] = "历史TeX与登记摘要不符"
    if not valid:
        return stems, errors
    OLD_CACHE.mkdir(parents=True, exist_ok=True)
    try:
        saved = (build_originals.TEX, build_originals.PACK, build_originals.LIB)
        build_originals.TEX = OLD_TEX
        build_originals.PACK = OLD_CACHE
        head = build_originals.preamble()
        out, errs = build_originals.compile_pages(valid, head)
    finally:
        build_originals.TEX, build_originals.PACK, build_originals.LIB = saved
    for name, items, _fields in out:
        for qid, boxes in items.items():
            stems[qid] = [f"oldtex-{name}", boxes]
    for qid, msg in errs:
        errors[qid] = f"历史TeX排版失败：{msg}"
    return stems, errors


# ---------- TASK-004A-2.1 按需数据加载：全局缓存 + 按表达式裁剪 ----------

_global_lock = threading.Lock()
_global = None  # {"sha":..., "usage":..., "objectiveText":..., "math":..., ...}


def _build_global(connection, sha):
    """进程级全局缓存：与表达式无关的公共资源，以数据版本(manifest sha)为键。
    不含 q/tags/refs/rates（按请求裁剪查询，避免全库扫描 16.9M 行）。"""
    return {
        "sha": sha,
        "usage": _usage(),
        "goals": dict(_goals_reviews(connection)[0]),
        "summaries": _goals_reviews(connection)[1],
        "objectiveText": _objective_text(connection),
        "math": _math(json.dumps(_objective_text(connection),
                                 ensure_ascii=False, sort_keys=True)),
        "questionGoals": _question_goals(connection),
    }


def _scope_bank(connection, g, qids, lids):
    """按表达式裁剪 bank：q/lec/usage/reviews/goals/objectiveText/questionGoals/math。"""
    qids = sorted(set(qids))
    lids = sorted(set(lids))
    lec = {}
    qids_all = set(qids)
    for lid in lids:
        items = [[row["qid"], row["block"]] for row in ordered(connection, lid)]
        name = None
        for row in connection.execute(
                "select name from lecture where lecture_id=?", (lid,)):
            name = row[0]
            break
        if name is not None and items:
            lec[lid] = [name, items]
            qids_all.update(q for q, _ in items)
    qids_all = sorted(qids_all)
    tag_rank = _tag_rank()
    tags = defaultdict(list)
    for chunk in _chunks(qids_all):
        marks = ",".join("?" * len(chunk))
        for qid, tag in connection.execute(
                f"select qt.qid,t.tag from question_tag qt join tag t on t.tag=qt.tag "
                f"where qt.qid in ({marks}) and t.level not like '噪声/%'", chunk):
            tags[qid].append(tag)
    for qid in tags:
        tags[qid].sort(key=lambda t: (tag_rank.get(t, 1 << 30), t))
    refs = defaultdict(list)
    for chunk in _chunks(qids_all):
        marks = ",".join("?" * len(chunk))
        for qid, lid, block, pos, name in connection.execute(
                f"select li.qid,li.lecture_id,li.block,li.pos,l.name from lecture_item li "
                f"join lecture l on l.lecture_id=li.lecture_id where li.qid in ({marks})", chunk):
            refs[qid].append(f"{lid} {name}, {block}, {pos}")
    rates = _rates(connection, qids_all)
    q = {}
    for chunk in _chunks(qids_all):
        marks = ",".join("?" * len(chunk))
        for qid, source, orig in connection.execute(
                f"select qid,source,orig_no from question where qid in ({marks})", chunk):
            label = (f"{source} {orig}".rstrip() if orig else (source or ""))
            q[qid] = [label, tags.get(qid, []), refs.get(qid, []), rates.get(qid, {})]
    usage = {qid: g["usage"][qid] for qid in qids_all if qid in g["usage"]}
    reviews = {lid: g["summaries"][lid] for lid in lids if lid in g["summaries"]}
    goals = {lid: g["goals"][lid] for lid in lids if lid in g["goals"]}
    question_goals = {qid: g["questionGoals"][qid] for qid in qids_all if qid in g["questionGoals"]}
    codes = set()
    for v in question_goals.values():
        codes.update(v)
    for v in goals.values():
        codes.update(v)
    objective = {c: g["objectiveText"][c] for c in codes if c in g["objectiveText"]}
    # math：仅保留渲染文本中实际出现的公式（与 pdf.js 查找语义一致）
    texts = []
    for entry in q.values():
        texts.append(entry[0])
        texts.extend(entry[1])
        texts.extend(entry[2])
    for name, items in lec.values():
        texts.append(name)
        texts.extend(block for _, block in items)
    for labels in usage.values():
        texts.extend(labels)
    texts.extend(objective.values())
    for codes_ in question_goals.values():
        texts.extend(codes_)
    for codes_ in goals.values():
        texts.extend(codes_)
    formulas = set()
    for text in texts:
        formulas.update(re.findall(r"\$([^$]+)\$", text))
    math = {f: g["math"][f] for f in formulas if f in g["math"]}
    return {
        "usage": usage, "reviews": reviews, "q": q, "lec": lec,
        "goals": goals, "objectiveText": objective,
        "questionGoals": question_goals, "math": math,
    }


def build_payload(connection, expression, version="current"):
    """/pdf-bank 响应：bank + 字体 + 原件索引（TASK-004A-2.1 按需裁剪）。"""
    connection.row_factory = sqlite3.Row
    before = os.stat(PATHS["facts"])
    manifest = _manifest_rows(connection)
    _validate_manifest(manifest)
    sha = _manifest_canonical(manifest)
    global _global
    with _global_lock:
        if _global is None or _global["sha"] != sha:
            _global = _build_global(connection, sha)
        g = _global
    qids, lids = parse_expression(connection, expression)
    bank = _scope_bank(connection, g, qids, lids)
    qids_all = sorted(set(qids) | {q for items in bank["lec"].values() for q, _ in items[1]})
    vector = EXTRA.get('vector_originals', fitz is not None)
    originals = build_originals(qids_all) if vector else {"stems": {}, "answers": {}, "aiSolutions": {}}
    versions, oldtex_errors = {}, {}
    if version == "old_2022":
        global _QV
        with _global_lock:
            if _QV is None:
                _QV = _old_versions(connection)
        candidates = [q for q in qids_all if q in _QV]
        if candidates:
            stems_new, errs = _build_oldtex(candidates)
            for qid, stem in stems_new.items():
                originals["stems"][qid] = stem
                originals["answers"].pop(qid, None)
                originals["aiSolutions"].pop(qid, None)
                versions[qid] = "old_2022"
            for qid, msg in errs.items():
                originals["stems"].pop(qid, None)
                originals["answers"].pop(qid, None)
                originals["aiSolutions"].pop(qid, None)
                versions[qid] = "old_2022"
                oldtex_errors[qid] = msg
    charset = "".join(set(json.dumps(bank, ensure_ascii=False)) | set(_fixed_chars()))
    after = os.stat(PATHS["facts"])
    if (before.st_size, before.st_mtime) != (after.st_size, after.st_mtime):
        raise ExportConflictError("导出期间事实库发生变化，请重试")
    return {
        "bank": bank,
        "fonts": _fonts(charset),
        "originals": originals,
        "versions": versions,
        "oldtexErrors": oldtex_errors,
        "meta": {
            "expression": expression,
            "db_mtime": after.st_mtime,
            "db_size": after.st_size,
            "manifest": manifest,
            "manifest_sha256": sha,
        },
    }
