# -*- coding: utf-8 -*-
"""离线独立 HTML 六个页面的 DATA 数据对象：实时数据库重建。

从事实数据库 kongjiang_facts.sqlite（只读）重建六个页面的内嵌 DATA，
形状（字段名 / 层级 / 顺序）与 MathArchive 独立HTML 各页一致，实时数据来自只读事实库。
`var DATA = {...}`（题库检索页为 `const D = {...}`；学生错题页为
`const RAW = JSON.parse(unpack(...))` 的解包结果）完全一致。

接口：
    build_tags(db=None)      -> 标签字典.html 的 DATA（含 colonize）
    build_source(db=None)    -> 来源索引.html 的 DATA（含 colonize）
    build_lectures(db=None)  -> 讲义索引.html 的 DATA
    build_goal(db=None)      -> 教学目标.html 的 DATA
    build_search(db=None)    -> 题库检索.html 的 D
    build_wrong(db=None, expand=True) -> 学生错题.html 的 RAW（{students,data,analysis,meta}）

缓存：函数级 dict 缓存（maxsize=1），TTL 由调用方控制（invalidate_cache() 失效）。

静态补充输入（数据库构建时未入库、无法从 DB 推导的数据）：
  * 人工分类/矩阵及行列式_题号列表.txt —— 人工策划的旧课程内容清单；
  * 暂无标签_题号列表.txt —— "暂无" 占位标签清单（该占位标签在入库清洗时被剥离，
    数据库无法与普通无标签题目区分）。
两者缺失时对应 special 条目降级为空列表，不影响其余数据。

已知与离线构建（2026-12-15）的个位数级差异（verify_live_data.py 会复核）：
  1. build_goal 的 D 目标顺序：离线按 单元目标_zhao.csv 手工顺序（D01003B/D01004B
     互换），实时版按 DB 内 goal_unit.unit 升序（即该互换被纠正）；
  2. build_wrong 的 classes[sid]（班级归因）：离线名单的 19 个 (学号,班级) 组合
     无法从 DB 完全复原（名单构建器口径未入库），实时版多 19 个 pair，
     meta.profiles = 4538（离线 4519）；
  3. build_wrong 的 data[sid] 行内顺序按 (qid, 考试日期, 小题号)，离线 CSV 按
     届/班级分组，内容一致、顺序不同；
  4. build_wrong 的 analysis（掺水率/应交题数/提交稳定度）为按原构建器算法从
     DB 重算，与离线 CSV 在镜像行取值、浮点尾差上可能有个位数差异。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter, OrderedDict, defaultdict
from functools import lru_cache

from pylatexenc.latex2text import LatexNodes2Text

def _default_facts_db():
    """MathArchive：事实库路径来自 locations 内核（KJ_FACTS_DB 优先，其次 MA_FACTS_DB，最后 locations.DB）。"""
    for _k in ("KJ_FACTS_DB", "MA_FACTS_DB"):
        if os.environ.get(_k):
            return os.environ[_k]
    try:
        from locations import DB
        return str(DB)
    except Exception:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "database", "facts.sqlite")

def _default_question_dir():
    for _k in ("KJ_QUESTION_DIR", "MA_QUESTION_DIR"):
        if os.environ.get(_k):
            return os.environ[_k]
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "database")

DB_PATH = _default_facts_db()
QUESTION_DIR = _default_question_dir()
MATRIX_FILE = os.path.join(QUESTION_DIR, "人工分类", "矩阵及行列式_题号列表.txt")
ZANWU_FILE = os.path.join(QUESTION_DIR, "暂无标签_题号列表.txt")

_SYMBOL = LatexNodes2Text()

# ---------------------------------------------------------------------------
# 通用工具（与 tree_common.py / objective_text.py / 各构建器逐字等价）
# ---------------------------------------------------------------------------

def _connect():
    conn = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def parse_range(s):
    out = set()
    for part in (s or "").split(";"):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return out


def colon(s):
    return re.sub(r"(\d{6})-(\d{6})", r"\1:\2", s)


def colonize(obj):
    if isinstance(obj, dict):
        return {k: (colon(v) if k in ("range", "exclusive") and isinstance(v, str) else colonize(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [colonize(x) for x in obj]
    return obj


def fmt_range(ids):
    """000001-000733; 000990（"; " 连接，区间用短横线）—— 与 rng_str_of 同格式。"""
    nums = sorted(int(x) for x in ids)
    if not nums:
        return ""
    out, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            out.append(f"{start:06d}-{prev:06d}" if prev > start else f"{start:06d}")
            start = prev = n
    out.append(f"{start:06d}-{prev:06d}" if prev > start else f"{start:06d}")
    return "; ".join(out)


def fmt_ranges(qids):
    """000001:000003,000005（冒号区间、逗号连接）—— 讲义页专用。"""
    nums = sorted({int(q) for q in qids})
    if not nums:
        return ""
    out, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(f"{start:06d}:{prev:06d}" if prev > start else f"{start:06d}")
        start = prev = n
    out.append(f"{start:06d}:{prev:06d}" if prev > start else f"{start:06d}")
    return ",".join(out)


def fix_tex_quotes(s):
    parts = s.split("$")
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace(chr(96) * 2, "\u201c").replace(chr(39) * 2, "\u201d")
    return "$".join(parts)


def linear_math(tex):
    # 与 objective_text.linear_math 逐字一致
    tokens = iter(re.findall(r"\\[A-Za-z]+|\\.|.", tex))

    def argument():
        token = next(tokens, "")
        while token.isspace():
            token = next(tokens, "")
        return group() if token == "{" else render(token)

    def wrap(value):
        return value if len(value) == 1 or value.isalnum() else "(" + value + ")"

    def render(token):
        if token in (r"\dfrac", r"\frac"):
            numerator, denominator = argument(), argument()
            return "(" + wrap(numerator) + "/" + wrap(denominator) + ")"
        if token in (r"\mathrm", r"\mathbf"):
            return argument()
        if token == r"\sqrt":
            return "√(" + argument() + ")"
        if token == r"\overline":
            return "补集(" + argument() + ")"
        if token in ("^", "_"):
            value = argument()
            return token + wrap(value)
        if token in (r"\limits", r"\displaystyle"):
            return ""
        if token == r"\sim":
            return "～"
        if token.startswith("\\"):
            return _SYMBOL.latex_to_text(token) or token
        return token

    def group():
        result = []
        for token in tokens:
            if token == "}":
                break
            result.append("(" + group() + ")" if token == "{" else render(token))
        return "".join(result)

    return group()


@lru_cache(maxsize=1)
def _objective_sources():
    """{K/D 码: 目标原文} —— DB 侧等价于 objective_text.objective_sources()：
    goal.description_archive（K 码，已验证与归档原文 899/899 一致）、
    goal_unit.description（D 码，与归档 52/52 一致）。"""
    conn = _connect()
    try:
        result = {}
        for code, text in conn.execute("SELECT code, description_archive FROM goal"):
            result[code] = (text or "").strip()
        for unit, text in conn.execute("SELECT unit, description FROM goal_unit"):
            result[unit] = (text or "").strip()
        return result
    finally:
        conn.close()


@lru_cache(maxsize=1)
def _objective_texts():
    return {code: re.sub(r"\$([^$]*)\$", lambda m: linear_math(m.group(1)), text)
            for code, text in _objective_sources().items()}


def semantic_parent(name, names):
    for L in range(len(name) - 1, 0, -1):
        if name[-L:] in names and name[-L:].endswith(("函数", "数列")):
            return name[-L:]
    for L in range(len(name) - 1, 0, -1):
        if name[:L] in names:
            return name[:L]
    return None


def natural_key(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def _static_ids(path):
    if not os.path.exists(path):
        return []
    return [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip()]


# ---------------------------------------------------------------------------
# 缓存（TTL 由调用方控制）
# ---------------------------------------------------------------------------

_CACHE = {}

def _cached(key, builder, use_cache):
    if use_cache and key in _CACHE:
        return _CACHE[key]
    value = builder()
    if use_cache:
        _CACHE[key] = value
    return value


def invalidate_cache():
    _CACHE.clear()


# ---------------------------------------------------------------------------
# 1. 标签字典页（build_html.py 的 tree）
# ---------------------------------------------------------------------------

def build_tags(db=None, use_cache=True):
    if use_cache and "tags" in _CACHE:
        return _CACHE["tags"]

    conn = db or _connect()
    try:
        rows = [tuple(r) for r in conn.execute(
            "SELECT level, tag, cnt, qid_range FROM raw_tag_level ORDER BY row_no")]
        tags = [{"path": r[0], "name": r[1], "count": int(r[2]), "range": r[3]} for r in rows]

        units, cross, noise = [], {}, {}
        for i, t in enumerate(tags):
            p = t["path"]
            if p.startswith("横切/"):
                cross.setdefault(p[3:], []).append(i)
            elif p.startswith("噪声/"):
                noise.setdefault(p[3:], []).append(i)
            else:
                if "/" in p:
                    left, block = p.split("/", 1)
                else:
                    left, block = p, ""  # 单元标签本身
                unit, _, topic = left.partition("·")
                u = next((x for x in units if x["unit"] == unit), None)
                if u is None:
                    u = {"unit": unit, "topic": topic, "count": 0, "range": "", "blocks": []}
                    units.append(u)
                u["count"] = t["count"] if t["name"] == unit else u["count"]
                if t["name"] == unit:
                    u["range"] = t["range"]
                    u["idx"] = i
                if block == "":
                    continue
                b = next((x for x in u["blocks"] if x["block"] == block), None)
                if b is None:
                    b = {"block": block, "idx": []}
                    u["blocks"].append(b)
                b["idx"].append(i)

        def build_roots(idxs):
            names = {tags[i]["name"] for i in idxs}

            def parent_of(name):
                return semantic_parent(name, names)

            children = {}
            for i in idxs:
                children.setdefault(parent_of(tags[i]["name"]), []).append(i)

            def mk(i):
                kids = children.get(tags[i]["name"], [])  # 保持层级总表的逻辑顺序
                if not kids:
                    return {"i": i, "children": [], "exclusive": tags[i]["range"],
                            "excl_count": int(tags[i]["count"])}
                union = set()
                for j in kids:
                    union |= parse_range(tags[j]["range"])
                excl = parse_range(tags[i]["range"]) - union
                return {"i": i, "children": [mk(j) for j in kids],
                        "exclusive": fmt_range(excl), "excl_count": len(excl)}

            roots = [i for i in idxs if parent_of(tags[i]["name"]) is None]
            return [mk(i) for i in roots]

        for u in units:
            for b in u["blocks"]:
                b["roots"] = build_roots(b["idx"])
        cross = {k: build_roots(v) for k, v in cross.items()}

        matrix_ids = _static_ids(MATRIX_FILE)
        zanwu_ids = _static_ids(ZANWU_FILE)
        wubiao_ids = {r[0] for r in conn.execute(
            "SELECT qid FROM question q "
            "WHERE NOT EXISTS (SELECT 1 FROM question_tag t WHERE t.qid = q.qid)")}
        # 暂无占位清单（204）⊆ 无标签集合（258）：无标签组应为两者差集（54），
        # 否则同一批题在两个 special 组中重复出现。
        wubiao_ids -= set(zanwu_ids)
        special = []
        if matrix_ids:
            special.append({"name": "矩阵及行列式", "count": len(matrix_ids),
                            "range": fmt_range(matrix_ids),
                            "note": "旧课程内容（矩阵、行列式、增广矩阵、线性方程组），未编入九个单元"})
        if zanwu_ids:
            special.append({"name": "暂无占位标签", "count": len(zanwu_ids),
                            "range": fmt_range(zanwu_ids),
                            "note": "标签值为“暂无”占位符的题目"})
        if wubiao_ids:
            special.append({"name": "暂无标签（无标签）", "count": len(wubiao_ids),
                            "range": fmt_range(wubiao_ids),
                            "note": "标签字段为空（NULL）的题目"})

        tree = {"tags": tags, "units": units,
                "cross": [{"cat": k, "roots": v} for k, v in cross.items()],
                "noise": [{"cat": k, "idx": v} for k, v in noise.items()],
                "special": special}
        result = colonize(tree)
        if use_cache:
            _CACHE["tags"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------
# 2. 来源索引页（build_source_html.py 的 data）
# ---------------------------------------------------------------------------

CAT_ORDER = ["高考真题", "模拟卷", "测验·月考·周末卷", "教材与练习册", "校本与讲义", "自拟与改编", "其它"]
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
          "十一": 11, "十二": 12, "十三": 13, "十四": 14, "十五": 15, "十六": 16, "十七": 17,
          "十八": 18, "十九": 19, "二十": 20}
DISTRICT_ORDER = ["杨浦", "虹口", "黄浦", "静安", "徐汇", "长宁", "普陀", "宝山", "闵行", "浦东",
                  "嘉定", "松江", "金山", "青浦", "奉贤", "崇明"]
PARENT_RULES = [
    ("高中数学质量测试综合测试", lambda n: n.startswith("高中数学质量测试综合测试")),
    ("高中数学质量测试与监控单元知识测试", lambda n: n.startswith("高中数学质量测试与监控单元知识测试")),
    ("2025届高一校本作业", lambda n: n.startswith("2025届高一校本作业")),
    ("2024届高二校本作业", lambda n: n.startswith("2024届高二校本作业")),
    ("2025届高一下校本作业", lambda n: n.startswith("2025届高一下") and "校本作业" in n),
    ("2025届高二校本作业", lambda n: n.startswith("2025届高二") and "校本作业" in n),
    ("2022届高三复习讲义", lambda n: n.startswith("2022届高三") and "复习讲义" in n),
]


def year_of(name):
    m = re.search(r"(\d{4})", name)
    if m:
        return m.group(1)
    m = re.search(r"(\d{2})届", name)
    if m:
        return "20" + m.group(1)
    return ""


def tongkao_year(name):
    m = re.search(r"(\d{4})届", name)
    if not m:
        return year_of(name)
    x = int(m.group(1))
    down = ("下" in name)
    if "高一" in name:
        return str(x - 2 if down else x - 3)
    if "高二" in name:
        return str(x - 1 if down else x - 2)
    if "高三" in name:
        return str(x if down else x - 1)
    return str(x)


def cn_int(s):
    s = s.strip()
    if s in CN_NUM:
        return CN_NUM[s]
    if s.startswith("十"):
        return 10 + CN_NUM.get(s[1:], 0)
    if "十" in s:
        a, b = s.split("十", 1)
        return CN_NUM.get(a, 0) * 10 + CN_NUM.get(b, 0)
    return 99


def key_of(name):
    k = []
    y = year_of(name)
    k.append(-int(y) if y else 0)
    m = re.search(r"(高一|高二|高三)", name)
    if m:
        k.append({"高一": 1, "高二": 2, "高三": 3}[m.group(1)])
        m2 = re.search(r"第([一二三四五六七八九十]+)学期", name)
        k.append(cn_int(m2.group(1)) if m2 else 0)
    m = re.search(r"第([一二三四五六七八九十]+)章", name)
    if m:
        k.append(cn_int(m.group(1)))
    m = re.search(r"必修第([一二三四五六七八九十]+)册", name)
    if m:
        k.append(cn_int(m.group(1)))
    m = re.search(r"选择性必修第([一二三四五六七八九十]+)册", name)
    if m:
        k.append(3 + cn_int(m.group(1)))
    m = re.search(r"第([一二三四五六七八九十]+)册", name)
    if m:
        k.append(cn_int(m.group(1)))
    m = re.search(r"第([一二三四五六七八九十]+)轮", name)
    if m:
        k.append(cn_int(m.group(1)))
    for mm in re.findall(r"(\d+)", name):
        k.append(int(mm))
    return k


def district_idx(name):
    for i, d in enumerate(DISTRICT_ORDER):
        if d in name:
            return i
    return 99


def sort_items(group, items):
    if group in ("一模", "二模", "三模"):
        return sorted(items, key=lambda x: (district_idx(x["name"]), x["name"]))
    return sorted(items, key=lambda x: (key_of(x["name"]), -x["count"], x["name"]))


def classify(name):
    if "春季高考" in name:
        y = re.search(r"(\d{4})年春季高考|(\d{4})届春季高考", name)
        return ("高考真题", "春季高考", (y.group(1) or y.group(2)) if y else "")
    if "秋季高考" in name:
        y = re.search(r"(\d{4})年秋季高考", name)
        return ("高考真题", "秋季高考", y.group(1) if y else "")
    if re.search(r"全国高考|新高考|北京高考|天津卷|浙江卷", name):
        return ("高考真题", "全国卷及各省卷", year_of(name))
    if "三模" in name:
        return ("模拟卷", "三模", year_of(name))
    if "一模" in name:
        return ("模拟卷", "一模", year_of(name))
    if "二模" in name:
        return ("模拟卷", "二模", year_of(name))
    if "统考" in name or "统一考试" in name:
        return ("模拟卷", "区统考", tongkao_year(name))
    if "新教材" in name:
        return ("教材与练习册", "新教材", "")
    if "空中课堂" in name:
        return ("教材与练习册", "空中课堂", "")
    if "二期课改" in name:
        return ("教材与练习册", "二期课改练习册", "")
    if "代数精编" in name:
        return ("教材与练习册", "代数精编", "")
    if "双基百分百" in name:
        return ("教材与练习册", "双基百分百", "")
    if "导学先锋" in name:
        return ("教材与练习册", "导学先锋", "")
    if re.search(r"教材|人教版|苏教|练习册", name):
        return ("教材与练习册", "其它教材与练习册", "")
    if "校本" in name:
        return ("校本与讲义", "校本作业", "")
    if "讲义" in name:
        return ("校本与讲义", "复习讲义", "")
    if "自拟题目" in name:
        return ("自拟与改编", "自拟题目", "")
    if "改编题目" in name:
        return ("自拟与改编", "改编题目", "")
    if "补充" in name:
        return ("其它", "补充题目", "")
    if "测验" in name or "月考" in name or "周末卷" in name or "期中" in name or "期末" in name:
        return ("测验·月考·周末卷", "测验/月考/周末卷", "")
    if "创新班" in name:
        return ("其它", "创新班作业", "")
    if "赋能" in name:
        return ("其它", "赋能练习", "")
    if re.search(r"复习课|知识点再现|小题训练|冲刺|学科精要|名师点拨", name):
        return ("其它", "复习与训练", "")
    return ("其它", "其它", "")


def source_parent(name):
    for p, pred in PARENT_RULES:
        if pred(name) and name != p:
            return p
    m = re.match(r"^(.*周末卷)\d+(与\d+)?小测$", name)
    if m:
        return m.group(1) + "小测"
    m = re.match(r"^(.*\D)(\d{1,3})$", name)
    if m and m.group(1).strip():
        return m.group(1).rstrip()
    return None


def is_gaokao(name):
    return ("春季高考" in name) or ("秋季高考" in name)


def group_sources(items, papers=None):
    papers = papers or {}
    norm = []
    for it in items:
        if isinstance(it, dict):
            norm.append((it["name"], it["count"], it["range"], it.get("label", "")))
        else:
            t = tuple(it)
            norm.append(t if len(t) == 4 else (t[0], t[1], t[2], ""))

    special, others = [], []
    for n, c, r, label in norm:
        if n in papers and is_gaokao(n):
            for q, qid in papers[n]:
                special.append({"name": f"{n}·第{q}题", "count": 1, "range": qid, "children": []})
        else:
            others.append((n, c, r, label))

    children, leaves = {}, []
    for n, c, r, label in others:
        p = source_parent(n)
        if p:
            children.setdefault(p, []).append((n, c, r, label))
        else:
            leaves.append((n, c, r, label))

    nodes = [{"name": n, "count": c, "range": r, "label": label, "children": []}
             for n, c, r, label in leaves]
    for p, kids in sorted(children.items(), key=lambda x: natural_key(x[0])):
        if len(kids) < 2:
            nodes.extend({"name": n, "count": c, "range": r, "label": label, "children": []}
                         for n, c, r, label in kids)
            continue
        tot = sum(k[1] for k in kids)
        nodes.append({
            "name": p, "count": tot, "range": "",
            "children": [{"name": n, "count": c, "range": r, "label": label, "children": []}
                         for n, c, r, label in sorted(kids, key=lambda x: natural_key(x[0]))],
        })
    nodes.extend(special)
    nodes.sort(key=lambda x: (not x.get("children"), natural_key(x["name"])))
    return nodes


def _paper_questions(conn):
    by = defaultdict(list)
    for qid, src, qnum in conn.execute("SELECT qid, source, orig_no FROM raw_qbank"):
        qnum = (qnum or "").strip()
        if qnum.isdigit():
            by[src].append((int(qnum), qid))
    papers = {}
    for src, items in by.items():
        if len(items) < 2:
            continue
        qnums = sorted(q for q, _ in items)
        if qnums != list(range(1, len(qnums) + 1)):
            continue
        items.sort()
        ids = [int(qid) for _, qid in items]
        if not all(ids[i] == ids[0] + i for i in range(len(ids))):
            continue
        papers[src] = items
    return papers


def build_source(db=None, use_cache=True):
    if use_cache and "source" in _CACHE:
        return _CACHE["source"]

    conn = db or _connect()
    try:
        rows = [tuple(r) for r in conn.execute(
            "SELECT source, cnt, qid_range, note FROM raw_source_range ORDER BY row_no")]
        rows = [(r[0], int(r[1]), r[2], (r[3] if r[3] is not None else "")) for r in rows]

        tree = OrderedDict((cat, OrderedDict()) for cat in CAT_ORDER)
        for name, cnt, rng, label in rows:
            cat, group, year = classify(name)
            g = tree[cat].setdefault(group, OrderedDict())
            y = g.setdefault(year, [])
            y.append({"name": name, "count": cnt, "range": rng, "label": label})

        for cat, order in {"高考真题": ["春季高考", "秋季高考", "全国卷及各省卷"],
                           "模拟卷": ["一模", "二模", "三模", "区统考"]}.items():
            if cat in tree:
                groups = sorted(tree[cat].keys(), key=lambda g: order.index(g) if g in order else 99)
                tree[cat] = OrderedDict((g, tree[cat][g]) for g in groups)

        papers = _paper_questions(conn)
        cats = []
        for cat in CAT_ORDER:
            groups = []
            for group, years in tree[cat].items():
                ylist = []
                for year in sorted(years.keys(), reverse=True):
                    items = sort_items(group, years[year])
                    ylist.append({"year": year, "items": group_sources(items, papers)})
                groups.append({"name": group, "years": ylist})
            cats.append({"name": cat, "groups": groups})

        result = colonize({"cats": cats})
        if use_cache:
            _CACHE["source"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------
# 3. 讲义索引页（build_lecture_html.py 的 build_data）
# ---------------------------------------------------------------------------

LETTER_ORDER = [
    ("G", "学案 / 讲义"), ("J", "复习讲义"), ("K", "课堂练习"), ("I", "随堂练习"),
    ("H", "校本作业"), ("B", "补充与冲刺"), ("U", "假期作业"), ("V", "寒假作业"),
    ("Y", "高三寒假"), ("X", "高三周末 / 寒假"), ("W", "周末卷"), ("Z", "高三周末"),
    ("E", "测验卷"), ("L", "模拟卷"), ("T", "统考复习"), ("A", "冲刺 / 守护卷"),
    ("C", "小测 / 冲刺C"), ("D", "冲刺D"), ("S", "三轮复习"), ("P", "培优"),
    ("M", "中等题"), ("F", "赋能 / 复习卷"), ("N", "赋能 / 模拟"), ("O", "其他"),
]
LETTER_LABEL = dict(LETTER_ORDER)
LETTER_ORDER_IDX = {k: i for i, (k, _v) in enumerate(LETTER_ORDER)}

BLOCK_ORDER = [
    "课时目标", "双基梳理",
    "课前回顾", "知识体验", "课前练习", "课堂例题", "课堂练习题目", "巩固新知",
    "随堂练习卷试题", "课后作业", "课后练习", "课后巩固", "习题", "练习题",
    "A组", "B组", "基础题", "中等题", "解答题", "题目", "填空题", "选择题",
    "暑假作业题目", "寒假作业", "寒假作业题目", "周末卷试题", "周末卷题目",
    "赋能练习题", "基础小练习题目", "补充作业题", "统考复习题",
    "统考复习卷题目", "复习卷题目", "校本作业", "备选题目",
]
BLOCK_IDX = {b: i for i, b in enumerate(BLOCK_ORDER)}


def pos_num(pos):
    m = re.search(r"(\d+)", pos or "")
    return int(m.group(1)) if m else 10 ** 9


def block_key(block):
    return BLOCK_IDX.get(block, len(BLOCK_ORDER))


def sort_lecture_rows(rows):
    first = {}
    for block, pos, _qid in rows:
        p = pos_num(pos)
        if block not in first or p < first[block]:
            first[block] = p
    return sorted(rows, key=lambda r: (first.get(r[0], 10 ** 9), block_key(r[0]), r[0],
                                       pos_num(r[1]), r[2]))


def type_label(cat):
    s = re.sub(r"^\d{4}届", "", cat or "").strip()
    return s or "未分类"


def _lecture_data(rows):
    lecs = OrderedDict()
    for qid, lec, cat, name, block, pos in rows:
        m = re.match(r"([A-Z])(\d{4})", lec)
        if not m:
            continue
        letter, year = m.group(1), m.group(2)
        key = (letter, year, lec)
        if key not in lecs:
            lecs[key] = {"letter": letter, "year": year, "id": lec, "name": name,
                         "cats": Counter(), "rows": []}
        lecs[key]["cats"][cat] += 1
        lecs[key]["rows"].append((block, pos, qid))

    by_letter = OrderedDict()
    total_rows = 0
    total_q = set()
    for (_letter, _year, lec), it in lecs.items():
        rs = sort_lecture_rows(it["rows"])
        qids = []
        seen = set()
        for _b, _p, q in rs:
            if q not in seen:
                seen.add(q)
                qids.append(q)
        total_q |= seen
        total_rows += len(rs)
        type_name = type_label(it["cats"].most_common(1)[0][0])
        item = {"name": it["name"], "id": lec, "type": type_name, "nq": len(qids),
                "range": fmt_ranges(qids), "rows": [[b, p, q] for b, p, q in rs]}
        by_letter.setdefault(_letter, OrderedDict()).setdefault(_year, []).append(item)

    letters = []
    for letter in sorted(by_letter, key=lambda x: (LETTER_ORDER_IDX.get(x, 999), x)):
        years = sorted(by_letter[letter])
        groups = []
        types = []
        for year in years:
            items = sorted(by_letter[letter][year], key=lambda x: int(re.sub(r"\D", "", x["id"])))
            t = items[0]["type"]
            if t not in types:
                types.append(t)
            groups.append({"year": year, "type": t,
                           "rows": sum(len(x["rows"]) for x in items), "lecs": items})
        letters.append({"key": letter, "label": LETTER_LABEL.get(letter, "其他"),
                        "title": " / ".join(types), "types": types,
                        "rows": sum(g["rows"] for g in groups),
                        "lecs": sum(len(g["lecs"]) for g in groups), "groups": groups})

    return {"letters": letters,
            "total_lec": sum(L["lecs"] for L in letters),
            "total_rows": total_rows,
            "total_q": len(total_q),
            "total_letters": len(letters),
            "total_yeargroups": sum(len(L["groups"]) for L in letters)}


def build_lectures(db=None, use_cache=True):
    if use_cache and "lectures" in _CACHE:
        return _CACHE["lectures"]

    conn = db or _connect()
    try:
        rows = []
        for qid, lec, cat, name, block, pos in conn.execute(
                "SELECT qid, lecture_id, category, name, block, pos FROM raw_lecture ORDER BY row_no"):
            qid = (qid or "").strip()
            lec = (lec or "").strip()
            cat = (cat or "").strip()
            name = (name or "").strip()
            block = (block or "").strip()
            pos = (pos or "").strip()
            if not qid or not lec:
                continue
            cat = cat or "未分类"
            rows.append((qid, lec, cat, name or lec, block, pos))
        result = _lecture_data(rows)
        if use_cache:
            _CACHE["lectures"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------
# 4. 教学目标页（build_objective_html.py 的 payload）
# ---------------------------------------------------------------------------

def build_goal(db=None, use_cache=True):
    if use_cache and "goal" in _CACHE:
        return _CACHE["goal"]

    conn = db or _connect()
    try:
        tags = defaultdict(list)
        for tag_name, qid in conn.execute(
                "SELECT rtl.tag, qt.qid FROM question_tag qt "
                "JOIN raw_tag_level rtl ON rtl.tag = qt.tag "
                "ORDER BY qt.qid, rtl.row_no"):
            tags[qid].append(tag_name)

        Q = {}
        for qid, src, content in conn.execute("SELECT qid, source, content FROM raw_qbank"):
            Q[qid] = [src, "、".join(tags.get(qid, [])), fix_tex_quotes(content or "")]

        texts = _objective_texts()
        sources = _objective_sources()

        def goal_qids(code):
            # D 码为单元目标编码，存于 unit 列；K 码存于 code 列
            col = "unit" if code.startswith("D") else "code"
            return [r[0] for r in conn.execute(
                "SELECT qid FROM question_goal WHERE %s=? AND valid=1 ORDER BY row_no" % col, (code,))]

        units, ds, used = {}, {}, set()
        for code, uname in conn.execute("SELECT unit, name FROM goal_unit ORDER BY unit"):
            ids = goal_qids(code)
            d = {"code": code, "title": code + " " + texts[code], "text": sources[code],
                 "count": len(ids), "qids": ids, "ks": []}
            ds[code] = d
            units.setdefault(code[1:3], {"code": code[1:3], "name": uname, "ds": []})["ds"].append(d)
            used.update(ids)
        n_k = with_questions = 0
        for code, unit in conn.execute("SELECT code, unit FROM goal ORDER BY rowid"):
            ids = goal_qids(code)
            ds[unit]["ks"].append({
                "code": code, "title": code + " " + texts[code], "text": sources[code],
                "count": len(ids), "qids": ids,
                "tags": sorted({t for q in ids for t in tags.get(q, [])})})
            used.update(ids)
            n_k += 1
            with_questions += bool(ids)

        result = {"units": list(units.values()),
                  "q": {q: Q[q] for q in sorted(used) if q in Q},
                  "nD": len(ds), "nK": n_k, "nKQ": with_questions, "nQ": len(used)}
        if use_cache:
            _CACHE["goal"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------
# 5. 题库检索页（build_search_html.py 的 build_data）
# ---------------------------------------------------------------------------

_GRADE_ORDER = {"高一": 0, "高二": 1, "高三": 2}
_SEARCH_BLOCKS = ["课前回顾", "知识体验", "课前练习", "概念形成", "例题解析", "课堂练习", "课堂小结",
                  "课后作业", "课后练习", "课后拓展", "基础练习", "提高练习", "拓展练习", "题目"]


def _usage_key(label):
    m = re.match(r"(\d{4})届(高一|高二|高三)(\d{1,2})班", label)
    if not m:
        return (9999, 9, 99, label)
    return (-int(m.group(1)), _GRADE_ORDER.get(m.group(2), 9), int(m.group(3)), label)


def _src_rank(cats):
    rank = {}
    for ci, cat in enumerate(cats):
        for gi, grp in enumerate(cat.get("groups", [])):
            for year in grp.get("years", []):
                try:
                    y = -int(year.get("year", 0))
                except (TypeError, ValueError):
                    y = 0
                for it in year.get("items", []):
                    name = re.sub(r"·第\d+题$", "", it.get("name", ""))
                    rank.setdefault(name, (ci, y, gi, len(rank)))
    return rank


def _lec_rank(letters):
    rank = {}
    for letter in letters:
        for grp in letter.get("groups", []):
            for lec in grp.get("lecs", []):
                rank.setdefault(lec.get("id", ""), len(rank))
    return rank


def build_search(db=None, use_cache=True):
    if use_cache and "search" in _CACHE:
        return _CACHE["search"]

    conn = db or _connect()
    try:
        # 来源
        sources, src_index = [], {}
        for name, rng in conn.execute("SELECT source, qid_range FROM raw_source_range ORDER BY row_no"):
            name = (name or "").strip()
            if not name:
                continue
            ids = sorted(parse_range(rng))
            src_index[name] = len(sources)
            sources.append(name)

        # 明细
        q = {}
        for qid, src, orig, content in conn.execute(
                "SELECT qid, source, orig_no, content FROM raw_qbank"):
            qid = (qid or "").strip()
            if not qid:
                continue
            src = (src or "").strip()
            if src not in src_index:
                src_index[src] = len(sources)
                sources.append(src)
            q[qid] = [src_index[src], (orig or "").strip(), fix_tex_quotes((content or "").strip())]

        # 检索扩展文本源
        tex_src, stem_src, old_src, old_diff = {}, {}, {}, set()
        for qid, kind, text in conn.execute(
                "SELECT qid, kind, text FROM text_source WHERE kind IN ('tex','stem_pdf','old')"):
            if kind == "tex":
                tex_src[qid] = text
            elif kind == "stem_pdf":
                stem_src[qid] = {"pdf": text}
            else:
                old_src[qid] = text
        for qid, in conn.execute("SELECT qid FROM raw_olddiff"):
            old_diff.add(qid)
        for qid, row in q.items():
            row.extend([
                fix_tex_quotes(tex_src.get(qid, "")),
                fix_tex_quotes((stem_src.get(qid) or {}).get("pdf", "")),
                fix_tex_quotes(old_src.get(qid, "")),
                1 if qid in old_diff else 0,
            ])

        # 讲义
        lec_index, lectures, rows = {}, [], []
        for qid, lid, name, cat, block, pos in conn.execute(
                "SELECT qid, lecture_id, name, category, block, pos FROM raw_lecture ORDER BY row_no"):
            lid = (lid or "").strip()
            if not lid:
                continue
            if lid not in lec_index:
                lec_index[lid] = len(lectures)
                lectures.append([lid, (name or "").strip(), (cat or "").strip()])
            rows.append([int(qid), lec_index[lid], (block or "").strip(), (pos or "").strip()])

        # 标签
        tags = []
        for name, rng in conn.execute("SELECT tag, qid_range FROM raw_tag_level ORDER BY row_no"):
            name = (name or "").strip()
            if not name:
                continue
            tags.append([name, sorted(parse_range(rng))])

        # 使用记录（班级总表 = 全网格，含 0 使用班级）
        usage_q = defaultdict(set)
        for reg, qid in conn.execute("SELECT reg_path, qid FROM raw_usage ORDER BY rowid"):
            usage_q[os.path.splitext(os.path.basename(reg))[0]].add(qid)
        cohorts = sorted({r[0] for r in conn.execute("SELECT DISTINCT cohort FROM raw_usage")})
        classes = sorted({r[0] for r in conn.execute("SELECT DISTINCT class_no FROM raw_usage")})
        usage = []
        for y in cohorts:
            for g in ("高一", "高二", "高三"):
                for c in classes:
                    label = f"{y}届{g}{c}班"
                    usage.append([label, sorted(usage_q.get(label, ()))])

        src_rank = _src_rank(build_source(conn, use_cache=False)["cats"])
        lec_rank = _lec_rank(build_lectures(conn, use_cache=False)["letters"])
        cat_count = Counter(lectures[r[1]][2] for r in rows if lectures[r[1]][2])
        block_count = Counter(r[2] for r in rows if r[2])
        known_blocks = [b for b in _SEARCH_BLOCKS if b in block_count]
        extra_blocks = sorted((b for b in block_count if b not in _SEARCH_BLOCKS),
                              key=lambda b: (-block_count[b], b))

        objectives = []
        texts = _objective_texts()
        for code, in conn.execute("SELECT code FROM goal ORDER BY rowid"):
            ids = [r[0] for r in conn.execute(
                "SELECT qid FROM question_goal WHERE code=? AND valid=1 ORDER BY row_no", (code,))]
            objectives.append([code + " " + texts[code], [int(x) for x in ids]])
        for unit, in conn.execute("SELECT unit FROM goal_unit ORDER BY unit"):
            ids = [r[0] for r in conn.execute(
                "SELECT qid FROM question_goal WHERE code=? AND valid=1 ORDER BY row_no", (unit,))]
            objectives.append([unit + " " + texts[unit], [int(x) for x in ids]])

        result = {
            "objectives": objectives,
            "sources": sources,
            "lectures": lectures,
            "rows": rows,
            "tags": tags,
            "usage": usage,
            "q": q,
            "sug": {
                "source": sorted(sources, key=lambda x: src_rank.get(x, (99, 0, 99, 0))),
                "lecture": [f"{lid} {name}" for lid, name, _ in
                            sorted(lectures, key=lambda x: (lec_rank.get(x[0], 10 ** 9), x[0]))],
                "category": [k for k, _ in sorted(cat_count.items(), key=lambda kv: (-kv[1], kv[0]))],
                "block": known_blocks + extra_blocks,
                "tag": [t[0] for t in tags],
                "usage": sorted((u[0] for u in usage), key=_usage_key),
            },
        }
        if use_cache:
            _CACHE["search"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------
# 6. 学生错题页（build_wrong_html.py 的 payload；页面 RAW = 本返回值）
# ---------------------------------------------------------------------------

CUTOFF = {"2023491": "20260422", "2023183": "20260105", "2023213": "20260105",
          "2023248": "20260105", "2023044": "20260105"}
SECURE_RE = re.compile(r"区统考|区统一考试|统考|一模|二模|三模|模考|基础考|期中|期末|月考|测验")
EXCLUDE_RE = re.compile(r"导学先锋|质量测试与监控|单元测试|单元知识测试|同步练习|课后练习")
TYPE_WEIGHT = {"区统考": 1.2, "模考": 1.0, "期中": 1.0, "期末": 1.0,
               "月考": 0.6, "测验": 0.3, "基础考": 0.8, "其他": 0.4}
MIN_EXAM, MIN_EXAM_EFF, MIN_NORMAL = 60, 30, 200
_GNUM = {"高一": 1, "高二": 2, "高三": 3}
_GRADE_NAMES = {1: "高一", 2: "高二", 3: "高三"}
_DEFAULT_THREE = [0, 0, 0, 0.0, "", 0, 0, 0, 0, "", ""]


def _grade_of(cls):
    m = re.search(r"(高一|高二|高三)", cls or "")
    return m.group(1) if m else None


def _exam_type_dilution(src):
    s = src or ""
    if "期中" in s:
        return "期中"
    if "期末" in s:
        return "期末"
    if "区统考" in s or "区统一考试" in s or "统考" in s:
        return "区统考"
    if "一模" in s or "二模" in s or "三模" in s or "模考" in s:
        return "模考"
    if "月考" in s:
        return "月考"
    if "测验" in s:
        return "测验"
    if "基础考" in s:
        return "基础考"
    return "其他"


def _exam_type_matrix(src):
    s = src or ""
    if "区统考" in s or "区统一考试" in s or "统考" in s:
        return "区统考"
    if "一模" in s or "二模" in s or "三模" in s or "模考" in s:
        return "模考"
    if "期中" in s:
        return "期中"
    if "期末" in s:
        return "期末"
    if "月考" in s:
        return "月考"
    if "测验" in s:
        return "测验"
    if "基础考" in s:
        return "基础考"
    return "其他"


def _metric(dates):
    es = ew = en = ns = nn = 0.0
    for d in dates:
        for _t, (s, n) in d["safe"].items():
            w = TYPE_WEIGHT.get(_t, 0.4)
            es += s * w
            ew += n * w
            en += n
        s, n = d["normal"]
        ns += s
        nn += n
    if ew <= 0 or nn <= 0:
        return None
    return {"E": es / ew, "N": ns / nn, "exam_n": int(en), "exam_eff": ew, "normal_n": int(nn)}


def build_wrong(db=None, use_cache=True, expand=True):
    if use_cache and "wrong" in _CACHE:
        return _CACHE["wrong"]

    conn = db or _connect()
    try:
        # 花名册（学籍）
        names, cohorts, raw_c1 = {}, {}, {}
        for sid, name, co, x1 in conn.execute("SELECT sid, name, cohort, c1 FROM raw_student ORDER BY sid"):
            names[sid] = (name or "").strip()
            cohorts[sid] = (co or "").strip()
            raw_c1[sid] = x1

        # 使用记录标签（按 raw_usage 行序）
        usage_labels, usage_q = [], {}
        for reg, qid in conn.execute("SELECT reg_path, qid FROM raw_usage ORDER BY rowid"):
            label = os.path.splitext(os.path.basename(reg))[0]
            if label not in usage_q:
                usage_q[label] = set()
                usage_labels.append(label)
            usage_q[label].add(qid)

        # 班级归因（名单口径：使用记录标签 ∩ 记录班级，按使用记录行序取首个交集；
        # 无交集时取该生最早一条记录的班级）
        rec_cls, rec_qids, first_cls = defaultdict(set), defaultdict(set), {}
        for sid, qid, cls in conn.execute("SELECT sid, qid, cls FROM student_record ORDER BY rowid"):
            rec_cls[sid].add(cls)
            rec_qids[sid].add(qid)
            first_cls.setdefault(sid, cls)
        classes = {}
        for sid, qs in rec_qids.items():
            picked = [L for L in usage_labels if L in rec_cls[sid] and usage_q[L] & qs]
            classes[sid] = set(picked) if picked else ({first_cls[sid]} if sid in first_cls else set())

        # 考试题（安全题）
        exam_q, qtype_d, qtype_m = set(), {}, {}
        for qid, src in conn.execute("SELECT qid, source FROM raw_qbank"):
            s = src or ""
            if SECURE_RE.search(s) and not EXCLUDE_RE.search(s):
                exam_q.add(qid)
                qtype_d[qid] = _exam_type_dilution(s)
                qtype_m[qid] = _exam_type_matrix(s)

        target = {sid for sid, co in cohorts.items() if co == "2026"}
        gmap = {}
        for sid in target:
            m = {}
            for cls in classes.get(sid, ()):
                g = _grade_of(cls)
                if g:
                    m.setdefault(_GNUM[g], set()).add(cls)
            if cohorts.get(sid) == "2026" and 1 not in m and raw_c1.get(sid):
                m.setdefault(1, set()).add(raw_c1[sid])
            gmap[sid] = m

        def classes_of(sid, date8):
            co = cohorts.get(sid)
            if not co or len(date8) != 8 or not date8.isdigit():
                return ()
            try:
                jie = int(co)
            except ValueError:
                return ()
            y, m = int(date8[:4]), int(date8[4:6])
            sy = y if m >= 9 else y - 1
            grade = sy - (jie - 3) + 1
            if grade not in (1, 2, 3):
                return ()
            return tuple(sorted(gmap.get(sid, {}).get(grade) or ()))

        # 单遍流式聚合：ORDER BY (sid, qid, exam_date, rowid)，镜像行取 rowid 最小
        data = {}
        stu_counts = {}
        meta_rows, last_date_int = 0, 0
        meta_qids, meta_dates = set(), set()
        per = {}
        class_q = defaultdict(lambda: defaultdict(int))
        class_students = defaultdict(set)
        stu_q = defaultdict(set)
        three = {}
        loss_sids = set()

        state = None
        cur_sid = None

        def new_state():
            return {"mine": set(), "q_full": {}, "events": 0, "full": 0,
                    "loss_g": set(), "loss_q": set(), "loss_rows": 0}

        def finalize(sid, st):
            known = {}
            for cls in classes.get(sid, ()):
                g = _grade_of(cls)
                if g:
                    known.setdefault(g, set()).add(cls)
            if cohorts.get(sid) == "2026" and "高一" not in known and raw_c1.get(sid):
                known.setdefault("高一", set()).add(raw_c1[sid])
            cov_grades = ("高二", "高三") if cohorts.get(sid) == "2026" else ("高一", "高二", "高三")
            union = set()
            for g in cov_grades:
                for cls in known.get(g, ()):
                    union |= usage_q.get(cls, set())
            inter = len(st["mine"] & union)
            cov = (inter / len(union) * 100) if union else 0
            nf = sum(st["q_full"].values())
            af = len(st["q_full"]) - nf
            missing = ",".join(g for g in ("高一", "高二", "高三") if g not in known)

            def _col(g):
                return " / ".join(sorted(known.get(g, ())))

            classes3 = " / ".join(x for x in (_col("高一"), _col("高二"), _col("高三")) if x)
            note = "2026届不计高一（高一无错题记录）" if cohorts.get(sid) == "2026" else ""
            three[sid] = [len(union), len(st["mine"]), inter, round(cov, 1), missing,
                          nf, af, st["full"], st["events"] - st["full"], classes3, note]
            stu_counts[sid] = [len(st["loss_g"]), len(st["loss_q"]), st["loss_rows"]]

        prev_key = None
        for sid, qid, date, sc, cls in conn.execute(
                "SELECT sid, qid, exam_date, scores_norm, cls "
                "FROM student_record ORDER BY sid, qid, exam_date, rowid"):
            key = (sid, qid, date)
            if key == prev_key:
                continue  # 镜像/重复事件取首行
            prev_key = key
            if sid != cur_sid:
                if state is not None:
                    finalize(cur_sid, state)
                state = new_state()
                cur_sid = sid
            try:
                vals = json.loads(sc)
                vals = [float(x) for x in vals]
            except (TypeError, ValueError):
                continue
            if not vals:
                continue
            total = sum(vals)
            event_full = all(x >= 0.9995 for x in vals)
            state["mine"].add(qid)
            state["events"] += 1
            if event_full:
                state["full"] += 1
            state["q_full"][qid] = state["q_full"].get(qid, True) and event_full

            d8 = (date or "").replace("-", "")
            loss_subs = [(i + 1, v) for i, v in enumerate(vals) if v < 1]
            if loss_subs:
                loss_sids.add(sid)
                state["loss_g"].add((qid, d8))
                state["loss_q"].add(qid)
                state["loss_rows"] += len(loss_subs)
                meta_rows += len(loss_subs)
                meta_qids.add(qid)
                meta_dates.add(d8)
                if d8.isdigit():
                    last_date_int = max(last_date_int, int(d8))
                if expand:
                    data.setdefault(sid, []).extend(
                        [int(qid), int(d8), sub, rate, _GNUM.get(_grade_of(cls), 0)]
                        for sub, rate in loss_subs)

            if sid in target:
                if CUTOFF.get(sid) and d8 and d8 > CUTOFF[sid]:
                    continue
                d = per.setdefault(sid, {}).setdefault(d8, {"safe": {}, "normal": [0.0, 0]})
                if qid in exam_q:
                    t = qtype_d.get(qid, "其他")
                    cell = d["safe"].setdefault(t, [0.0, 0])
                    cell[0] += total
                    cell[1] += len(vals)
                else:
                    d["normal"][0] += total
                    d["normal"][1] += len(vals)
                    for c in classes_of(sid, d8):
                        class_q[(c, d8)][qid] += 1
                        class_students[(c, d8)].add(sid)
                        stu_q[(sid, c, d8)].add(qid)
        if state is not None:
            finalize(cur_sid, state)

        # students（花名册顺序）
        students = []
        for sid in sorted(names):
            g, qn, rs = stu_counts.get(sid, [0, 0, 0])
            students.append([sid, names[sid], " / ".join(sorted(classes.get(sid, ()))),
                             g, qn, rs, *three.get(sid, list(_DEFAULT_THREE))])

        # meta
        dup_names = sum(1 for c in Counter(names.values()).values() if c > 1)
        meta = {"students": len(students),
                "profiles": sum(len(classes.get(sid, ())) for sid in names),
                "dupNames": dup_names,
                "rows": meta_rows,
                "qids": len(meta_qids),
                "dates": len(meta_dates),
                "lastDate": str(last_date_int) if last_date_int else ""}

        # analysis：掺水率（build_dilution_analysis 算法）+ 应交题数/提交稳定度（build_matrix_plot 算法）
        metrics = {}
        for sid, dates in per.items():
            m = _metric(dates.values())
            if m and m["exam_n"] >= MIN_EXAM and m["exam_eff"] >= MIN_EXAM_EFF and m["normal_n"] >= MIN_NORMAL:
                metrics[sid] = m
        valid = list(metrics)
        if len(valid) > 1:
            mx = sum(metrics[s]["N"] for s in valid) / len(valid)
            my = sum(metrics[s]["E"] for s in valid) / len(valid)
            covv = sum((metrics[s]["N"] - mx) * (metrics[s]["E"] - my) for s in valid)
            var = sum((metrics[s]["N"] - mx) ** 2 for s in valid)
            b = covv / var if var else 0.0
            a = my - b * mx
        else:
            a = b = 0.0
        for sid in valid:
            metrics[sid]["pred"] = a + b * metrics[sid]["N"]
            metrics[sid]["resid"] = metrics[sid]["pred"] - metrics[sid]["E"]
        ordered = sorted(valid, key=lambda s: metrics[s]["resid"])
        dilution = {}
        for i, sid in enumerate(ordered):
            dilution[sid] = round(i / (len(ordered) - 1) * 100, 1) if len(ordered) > 1 else 50.0

        expected = {}
        for key, qs in class_q.items():
            ns = len(class_students[key])
            need = max(2, int(0.2 * ns + 0.5))
            exp = {q for q, cnt in qs.items() if cnt >= need}
            if exp:
                expected[key] = exp
        submission = {}
        for sid in valid:
            cutoff = CUTOFF.get(sid, "")
            exp_n = miss_n = 0
            for (c, date), exp in expected.items():
                if c not in classes_of(sid, date):
                    continue
                if cutoff and date > cutoff:
                    continue
                sub = stu_q.get((sid, c, date), set())
                exp_n += len(exp)
                miss_n += len(exp - sub)
            miss_rate = 100.0 * miss_n / exp_n if exp_n >= 20 else None
            submission[sid] = (exp_n, round(100.0 - miss_rate, 2) if miss_rate is not None else None)

        analysis = {}
        for sid in valid:
            entry = {"掺水率": str(dilution.get(sid, "")), "应交题数": str(submission[sid][0])}
            if submission[sid][1] is not None:
                entry["提交稳定度"] = str(submission[sid][1])
            analysis[sid] = entry

        if not expand:
            data = {sid: [] for sid in loss_sids}

        result = {"students": students, "data": data, "analysis": analysis, "meta": meta}
        if use_cache:
            _CACHE["wrong"] = result
        return result
    finally:
        if db is None:
            conn.close()


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for name, fn in [("tags", build_tags), ("source", build_source), ("lectures", build_lectures),
                     ("goal", build_goal), ("search", build_search), ("wrong", build_wrong)]:
        obj = fn()
        if isinstance(obj, dict):
            keys = ", ".join(str(k) for k in obj.keys())
            lens = ", ".join("%s=%d" % (k, len(v)) for k, v in obj.items()
                             if isinstance(v, (list, dict)))
            print("%-9s keys: %s | %s" % (name, keys, lens))
        else:
            print("%-9s -> %s" % (name, type(obj).__name__))
