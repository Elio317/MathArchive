"""演示库填充（MA-002A demo_seed）——只写入虚构演示数据。

数据来源：../demo_data/demo_questions.json 与 demo_support_data.json（原创示例题，
非真实题库内容）。本模块不访问、不读取任何真实数据文件。
"""
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import schema

DEMO_DIR = Path(__file__).parent.parent / "demo_data"


def _load(name: str):
    with open(DEMO_DIR / name, encoding="utf-8") as f:
        return json.load(f)


HISTORICAL_VERSIONS = {
    # 依据 MA-003E-IMPLEMENT §5.1：虚构演示历史版本（非真实学校档案，页面标注“虚构演示历史版本”）
    "000001": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知集合 $A=\\{x \\mid x^2-5x+6 \\le 0\\}$，$B=\\{x \\in \\mathbb{R} \\mid 5-2x \\ge 0\\}$，则 $A \\cap B$ 等于（　）\n"
        "\\begin{enumerate}\n\\item $[2,\\frac{5}{2}]$\n\\item $[2,3]$\n\\item $(-\\infty,2]\\cup[\\frac{5}{2},+\\infty)$\n\\item $[\\frac{5}{2},3]$\n\\end{enumerate}\n"
        "历史答案：A（交集 $[2,\\frac{5}{2}]$）。修订说明：现行版将 $B$ 的定义域上界改为 4，答案随之更新。"
    ),
    "000002": (
        "% 虚构演示历史版本（演示勘误案例：早期版本数学计算错误，现行版已修正）\n"
        "已知椭圆 $C:\\dfrac{x^2}{4}+y^2=1$ 的左焦点为 $F$，过点 $P(0,1)$ 的直线 $l$ 与 $C$ 交于 $A,B$ 两点。若 $\\triangle FAB$ 的面积为 $\\dfrac{2\\sqrt{3}}{3}$，求直线 $l$ 的斜率。\n"
        "历史答案：$\\pm\\dfrac{\\sqrt{3}}{3}$\n"
        "历史解答：设 $l:y=kx+1$，联立得 $(1+4k^2)x^2+8kx=0$。点 $F$ 到直线 $l$ 的距离 $d=\\dfrac{|\\sqrt{3}k+1|}{\\sqrt{1+k^2}}$（此处符号错误），"
        "由 $S=\\dfrac12 d|AB|=\\dfrac{2\\sqrt{3}}{3}$ 化简得 $|k|=\\dfrac{\\sqrt{3}}{3}$，即 $k=\\pm\\dfrac{\\sqrt{3}}{3}$。\n"
        "勘误说明：距离公式应为 $d=\\dfrac{|1-\\sqrt{3}k|}{\\sqrt{1+k^2}}$；正确结果为 $k=\\dfrac{\\sqrt{3}\\pm\\sqrt{5}}{2}$。"
    ),
    "000003": (
        "% 虚构演示历史版本（参数调整演示，非真实资料）\n"
        "某市地铁早高峰期间，一节车厢内乘客使用手机阅读数学题的概率为 $p$。现有 $3$ 位互不影响的乘客，设其中使用手机阅读数学题的人数为 $X$。若 $E(X)=1.5$，求 $p$ 及 $X$ 的分布列。\n"
        "历史答案：$p=0.5$；分布列 $P(X=0)=\\frac{1}{8}$，$P(X=1)=\\frac{3}{8}$，$P(X=2)=\\frac{3}{8}$，$P(X=3)=\\frac{1}{8}$。"
    ),
    "000004": (
        "% 虚构演示历史版本（无解判定演示，非真实资料）\n"
        "设不等式组 $\\begin{cases} x>0 \\\\ x\\le 3 \\end{cases}$ 的解集为 $A$，$\\begin{cases} x>3 \\\\ x\\le 5 \\end{cases}$ 的解集为 $B$，则 $A\\cap B$ 等于（　）\n"
        "历史答案：$\\{3\\}$（早期版本将 $A$ 的上界写为 $x<3$，交集仍为空）。修订说明：现行版明确 $A=(0,3]$，故交集为 $\\varnothing$。"
    ),
    "000005": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "函数 $f(x)=\\sin^2 x+\\cos^2 x$ 在 $[\\frac{\\pi}{4},\\frac{\\pi}{2}]$ 上的最大值为（　）\n"
        "历史答案：$\\sqrt{2}$（早期版本题干为恒等式，最值问题退化）。修订说明：现行版改为 $\\sin^2 x+\\sqrt{3}\\sin x\\cos x$，最值为 $\\frac{3}{2}$。"
    ),
    "000006": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知等差数列 $\\{a_n\\}$ 前 $n$ 项和为 $S_n$，且 $a_3=5$，$S_5=42$，则 $a_1=$（　）\n"
        "历史答案：$a_1=7$（早期版本把 $S_6$ 误写为 $S_5$）。修订说明：现行版为 $S_6=42$，答案 $a_1=-3$。"
    ),
    "000007": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知函数 $f(x)=\\ln x-ax^2$，若 $f(x)$ 单调递减，求 $a$ 的范围。\n"
        "历史答案：$a\\ge 0$（早期版本漏了 $(2-a)x$ 项且未限定单调区间）。修订说明：现行版补全线性项并限定区间 $[1,+\\infty)$ 后答案改为 $a\\ge 1$。"
    ),
    "000008": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "正四棱锥底面边长为 2，侧棱长为 $\\sqrt{3}$，求体积。\n"
        "历史答案：$\\frac{4}{3}$（早期版本给侧棱长而非线面角）。修订说明：现行版改为侧棱与底面成 $45^\\circ$。"
    ),
    "000009": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "甲、乙两条生产线产量之比为 $2:3$，次品率分别为 $2\\%$ 与 $4\\%$，任取一件次品来自甲的概率为（　）\n"
        "历史答案：$\\frac{1}{4}$（早期版本把产量比误写为 $2:3$）。修订说明：现行版为 $3:2$，答案 $\\frac{3}{7}$。"
    ),
    "000010": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知 $\\vec a=(1,2)$，$\\vec b=(2,t)$，若 $\\vec a+\\vec b=\\vec 0$，则 $t=$（　）\n"
        "历史答案：无解（早期版本把垂直误写为和为零）。修订说明：现行版为垂直条件，答案 $t=-1$。"
    ),
    "000011": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知 $x>0$，$y>0$，且 $\\frac1x+\\frac4y=2$，则 $x+y$ 的最小值为（　）\n"
        "历史答案：$\\frac{9}{2}$。修订说明：现行版改为 $\\frac1x+\\frac4y=1$，答案 9。"
    ),
    "000012": (
        "% 虚构演示历史版本（演示历史对照用，非真实资料）\n"
        "已知抛物线 $C:y^2=8x$，过焦点斜率为 $k$ 的直线与 $C$ 交于 $A,B$，若 $|AB|=8$，求 $k$。\n"
        "历史答案：$k=\\pm\\sqrt{3}$（早期版本抛物线方程误写为 $y^2=8x$）。修订说明：现行版为 $y^2=4x$，答案 $k=\\pm1$。"
    ),
}

# 依据 MA-003E-IMPLEMENT §三/§四：14 条虚构学习记录（(sid,qid,exam_date,cls,scores)）。
# 双层失分语义：is_loss 用底层口径 any(v<1)；学习档案显示口径为任一小题得分率<0.9995。
LEARNING_RECORDS = [
    # 场景矩阵（3 学生 × 3 题）
    ("DEMO-S001", "000001", "2099-06-10", "01", [1.0, 1.0]),      # 甲(2099) 全对
    ("DEMO-S001", "000002", "2099-06-10", "01", [1.0, 0.5]),      # 甲(2099) 部分失分
    ("DEMO-S001", "000003", "2099-06-10", "01", [0.8, 1.0]),      # 甲(2099) 第一小题失分
    ("DEMO-S002", "000001", "2099-06-10", "01", [0.0, 0.0]),      # 乙(2099) 全错
    ("DEMO-S002", "000002", "2099-06-10", "01", [1.0, 1.0]),      # 乙(2099) 全对
    ("DEMO-S002", "000003", "2099-06-12", "01", [1.0, 0.8]),      # 乙(2099) 第二小题失分
    ("DEMO-S003", "000001", "2100-03-12", "01", [0.9999, 1.0]),   # 甲(2100) 0.9999：底层失分、档案不计
    ("DEMO-S003", "000002", "2100-03-12", "01", [0.0, 0.0]),      # 甲(2100) 全错
    ("DEMO-S003", "000003", "2100-03-12", "01", [1.0, 1.0]),      # 甲(2100) 全对
    # 特殊场景
    ("DEMO-S001", "000001", "2099-06-15", "01", [0.9994, 1.0]),   # 0.9994：档案计失分；同题不同日重复作答
    ("DEMO-S001", "000001", "2100-04-01", "02", [1.0, 1.0]),      # 历史分班后（2100-02 班）的学习记录
    ("DEMO-S001", "000001", "2100-04-01", "03", [1.0, 1.0]),      # 合法多班级镜像记录（同日同题不同班级）
    ("DEMO-S001", "000001", "2099-06-20", "01", [0.9995, 1.0]),   # 0.9995：底层失分、档案不计
    ("DEMO-S002", "000002", "2099-06-12", "02", [0.6, 0.6]),      # 乙 同日补测（班级镜像）失分
    # 扩充题覆盖（新题号沿用相同 scores 契约）
    ("DEMO-S001", "000007", "2099-06-24", "01", [0.5, 1.0]),      # 甲(2099) 导数题部分失分
    ("DEMO-S002", "000009", "2099-06-24", "01", [1.0, 0.0]),      # 乙(2099) 条件概率第二小题失分
    ("DEMO-S003", "000012", "2100-04-15", "01", [1.0, 1.0]),      # 甲(2100) 抛物线全对
]


def _canon(scores_text: str) -> str:
    try:
        return json.dumps(sorted(float(x) for x in json.loads(scores_text)))
    except Exception:
        return (scores_text or "").strip()


def seed(conn: sqlite3.Connection, qids=None) -> int:
    """填充演示数据，返回 question 计数（仅打印与测试断言用，不写死为业务限制）。

    qids: 可选题号集合；给定则只播种这些题目（初始发行构建用三题规格，
    扩展测试实例用全量四题），缺省播种 demo_questions.json 全部。
    """
    questions = _load("demo_questions.json")["questions"]
    if qids is not None:
        qids = set(qids)
        questions = [q for q in questions if q["qid"] in qids]
        missing = qids - {q["qid"] for q in questions}
        if missing:
            raise ValueError(f"seed qids 不在演示题库中: {sorted(missing)}")
    support = _load("demo_support_data.json")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for i, q in enumerate(questions, 1):
        qid = q["qid"]
        conn.execute(
            "INSERT INTO question(qid,source,orig_no,prefix,content,origin_text,raw_row) VALUES(?,?,?,?,?,?,?)",
            (qid, q["source"], None, None, q["stem_tex"], "", i),
        )
        conn.execute(
            "INSERT INTO raw_qbank(qid,source,orig_no,prefix,content,origin_text,row_no,reg_path) VALUES(?,?,?,?,?,?,?,?)",
            (qid, q["source"], None, None, q["stem_tex"], "", i, "demo_questions.json"),
        )
        conn.execute("INSERT INTO text_source(qid,kind,text) VALUES(?,?,?)", (qid, "tex", q["stem_tex"]))
        conn.execute("INSERT INTO text_source(qid,kind,text) VALUES(?,?,?)", (qid, "answer", q["answer"]))
        conn.execute("INSERT INTO text_source(qid,kind,text) VALUES(?,?,?)", (qid, "answer_tex", q["solution_tex"]))
        # 历史版本：每道题一条 old_2022 登记 + old 检索文本（虚构旧稿，页面标注“虚构演示历史版本”）
        old_tex = HISTORICAL_VERSIONS[qid]
        conn.execute("INSERT INTO text_source(qid,kind,text) VALUES(?,?,?)", (qid, "old", old_tex))
        conn.execute(
            "INSERT INTO question_version(qid,version_no,kind,text_digest,note) VALUES(?,?,?,?,?)",
            (qid, 1, "old_2022", hashlib.sha256(old_tex.encode("utf-8")).hexdigest()[:16],
             "虚构演示历史版本（仅演示历史对照与勘误展示，非真实学校档案；kind 沿用内部类型 old_2022）"),
        )
        # 素材索引：题干裁片 / 解答裁片 / 题图 / 历史TeX 原件（文件由 demo_generate.py 生成，两处同源）
        conn.execute(
            "INSERT INTO asset(asset_id,kind,rel_path,qid) VALUES(?,?,?,?)",
            (f"{qid}#0", "pdf_crop", f"原版PDF/{qid}.pdf", qid),
        )
        conn.execute(
            "INSERT INTO asset(asset_id,kind,rel_path,qid) VALUES(?,?,?,?)",
            (f"{qid}ans#0", "pdf_answer_crop", f"原版解答/{qid}ans.pdf", qid),
        )
        conn.execute(
            "INSERT INTO asset(asset_id,kind,rel_path,qid) VALUES(?,?,?,?)",
            (qid, "png", f"assets/question_images/{qid}.png", qid),
        )
        conn.execute(
            "INSERT INTO asset(asset_id,kind,rel_path,qid) VALUES(?,?,?,?)",
            (f"{qid}O#0", "old_tex", f"历史TeX/{qid}.tex", qid),
        )
        # 素材分类（与真实库 material_class 口径一致）
        conn.execute(
            "INSERT INTO material_class(qid,cls,has_tex,has_stem,has_crop,has_ans,has_png,has_old,is_olddiff) VALUES(?,?,1,1,1,1,1,1,0)",
            (qid, "A"),
        )

    units = {}
    for q in questions:
        units[q["unit_code"]] = q["topic"]
    for u, name in units.items():
        conn.execute(
            "INSERT OR REPLACE INTO goal_unit(unit,name,description,source) VALUES(?,?,?,?)",
            (u, name, f"掌握{name}的基本概念与核心方法，能运用 $x$ 的运算规则解决简单问题。", "demo"),
        )
    for q in questions:
        conn.execute(
            "INSERT INTO goal(code,unit,name,description,description_archive,is_current,declared_count,source) VALUES(?,?,?,?,?,?,?,?)",
            (q["goal_code"], q["unit_code"], q["topic"], q["stem_tex"][:60], "", 1, 1, "demo"),
        )
        conn.execute(
            "INSERT INTO question_goal(qid,code,unit,valid,orphan_reason,source,row_no) VALUES(?,?,?,?,?,?,?)",
            (q["qid"], q["goal_code"], q["unit_code"], 1, "", "demo", 0),
        )

    for t in support["tags"]:
        conn.execute("INSERT INTO tag(tag,level,cnt) VALUES(?,?,?)", (t["tag"], "演示", len(t["question_ids"])))
        for qid in t["question_ids"]:
            conn.execute("INSERT INTO question_tag(qid,tag) VALUES(?,?)", (qid, t["tag"]))

    for lec in support["lectures"]:
        conn.execute("INSERT INTO lecture(lecture_id,name) VALUES(?,?)", (lec["lecture_id"], lec["title"]))
        for j, sec in enumerate(lec["sections"]):
            for qid in lec.get("question_ids", []):
                conn.execute(
                    "INSERT INTO lecture_item(lecture_id,qid,category,block,pos,row_no) VALUES(?,?,?,?,?,?)",
                    (lec["lecture_id"], qid, "讲义", sec, str(j), j + 1),
                )
        for code in lec["goal_codes"]:
            conn.execute(
                "INSERT INTO lecture_goal(lecture_id,code,valid,orphan_reason,source) VALUES(?,?,?,?,?)",
                (lec["lecture_id"], code, 1, "", "demo"),
            )

    for s in support["students"]:
        conn.execute(
            "INSERT OR REPLACE INTO student(sid,name,cohort) VALUES(?,?,?)",
            (s["sid"], s["name"], s["cohort"]),
        )
        conn.execute(
            "INSERT INTO student_class(sid,stage,class_no) VALUES(?,?,?)",
            (s["sid"], s["grade"], s["class_no"]),
        )
    # 演示学生甲 01班→04班 历史分班关系（MA-003E-IMPLEMENT §三：保证历史分班不因当前班级变化丢失）
    # 注意：support 已写入 (2099,01)；此处补充 2100 届 02/03/04 班
    conn.execute("INSERT INTO student_class(sid,stage,class_no) VALUES(?,?,?)", ("DEMO-S001", "2100", "02"))
    conn.execute("INSERT INTO student_class(sid,stage,class_no) VALUES(?,?,?)", ("DEMO-S001", "2100", "03"))
    conn.execute("INSERT INTO student_class(sid,stage,class_no) VALUES(?,?,?)", ("DEMO-S001", "2100", "04"))
    conn.execute("INSERT INTO student_class(sid,stage,class_no) VALUES(?,?,?)", ("DEMO-S002", "2099", "02"))
    for u in support["usage_records"]:
        for qid in u["question_ids"]:
            conn.execute(
                "INSERT INTO usage_record(qid,cohort,class_no,reg_path) VALUES(?,?,?,?)",
                (qid, "2099", "01", u["usage_id"]),
            )
    # 14 条虚构学习记录（MA-003E-IMPLEMENT §三/§四）：普通 INSERT 暴露重复主键，不静默覆盖。
    # 缺交记录暂不生成（真实缺交状态数据契约待确定，不以空数组或零分伪造）。
    names = {s["sid"]: s["name"] for s in support["students"]}
    for sid, qid, exam_date, cls, vals in LEARNING_RECORDS:
        scores = json.dumps(vals, ensure_ascii=False)
        conn.execute(
            "INSERT INTO student_record(qid,exam_date,sid,name,scores,scores_norm,cls,is_loss,score_count) VALUES(?,?,?,?,?,?,?,?,?)",
            (qid, exam_date, sid, names[sid], scores, _canon(scores), cls,
             1 if any(v < 1 for v in vals) else 0, len(vals)),
        )

    conn.execute(
        "INSERT INTO raw_source_range(source,cnt,qid_range,segs,note,row_no) VALUES(?,?,?,?,?,?)",
        ("演示来源·单元测验A", 3, "000001-000002;000004", 1, "演示数据", 1),
    )
    conn.execute(
        "INSERT INTO raw_source_range(source,cnt,qid_range,segs,note,row_no) VALUES(?,?,?,?,?,?)",
        ("演示来源·单元测验B", 3, "000003;000005;000008", 1, "演示数据", 2),
    )
    conn.execute(
        "INSERT INTO raw_source_range(source,cnt,qid_range,segs,note,row_no) VALUES(?,?,?,?,?,?)",
        ("演示来源·综合练习A", 4, "000006-000009", 1, "演示数据", 3),
    )
    conn.execute(
        "INSERT INTO raw_source_range(source,cnt,qid_range,segs,note,row_no) VALUES(?,?,?,?,?,?)",
        ("演示来源·综合练习B", 3, "000010-000012", 1, "演示数据", 4),
    )
    # 历史差异登记（虚构演示数据，与 HISTORICAL_VERSIONS 同源）
    for i, q in enumerate(questions, 1):
        qid = q["qid"]
        conn.execute(
            "INSERT INTO raw_olddiff(qid,first_diff,cur_digest,archived,arch_file,row_no) VALUES(?,?,?,?,?,?)",
            (qid, 12 + i, "演示cur_digest", "虚构历史表述差异（演示数据）", f"历史TeX/{qid}.tex", i),
        )
    conn.execute("INSERT INTO meta(key,value) VALUES('built_at',?)", (now,))
    # 演示清单登记（P0-4）：注册随发行版分发的确定性工件，供维护中心健康检查/漂移检测使用
    def _sha(p: Path) -> str:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    kdir = Path(__file__).parent
    items = [
        ("schema.sql", "demo_kernel", kdir / "schema.sql"),
        ("demo_seed.py", "demo_kernel", kdir / "demo_seed.py"),
        ("demo_questions.json", "demo_data", DEMO_DIR / "demo_questions.json"),
        ("demo_support_data.json", "demo_data", DEMO_DIR / "demo_support_data.json"),
    ]
    entries = []
    conn.execute("DELETE FROM version_manifest WHERE kind IN ('demo_kernel','demo_data')")
    for name, kind, p in items:
        if not p.is_file():
            continue
        st = p.stat()
        sha = _sha(p)
        # 漂移校验以 ROOT(=app 目录) 解析 path：发布树/工作区布局均为 app/ 与 kernel/、demo_data/ 同级
        rel = "../" + str(p.relative_to(kdir.parent)).replace("\\", "/")
        conn.execute(
            "INSERT INTO version_manifest(name,kind,path,size,mtime,sha256,built_at) VALUES(?,?,?,?,?,?,?)",
            (name, kind, str(rel), st.st_size, st.st_mtime, sha, now),
        )
        entries.append({"name": name, "kind": kind, "sha256": sha})
    manifest_sha = hashlib.sha256(
        json.dumps(entries, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    conn.execute(
        "INSERT INTO meta(key,value) VALUES('manifest_sha256',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (manifest_sha,))
    goal_parts = []
    for tbl in ("goal_unit", "goal", "question_goal", "lecture_goal"):
        rows = conn.execute(f"SELECT * FROM {tbl} ORDER BY 1").fetchall()
        goal_parts.append(json.dumps(rows, ensure_ascii=False, sort_keys=True))
    goal_sha = hashlib.sha256("\n".join(goal_parts).encode("utf-8")).hexdigest()
    conn.execute(
        "INSERT INTO meta(key,value) VALUES('goal_sha256',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (goal_sha,))
    return conn.execute("SELECT COUNT(*) FROM question").fetchone()[0]


if __name__ == "__main__":
    conn = sqlite3.connect(":memory:")
    schema.create_schema(conn)
    n = seed(conn)
    conn.commit()
    print("demo seed OK, count(question) =", n)
