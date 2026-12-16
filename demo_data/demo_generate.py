# -*- coding: utf-8 -*-
"""演示素材生成器（MA-003E-02：单一事实来源）。

从 demo_questions.json（唯一事实来源）派生全部磁盘素材：
- 数据库/materials/原版PDF/{索引.json, 90000x.pdf}（题干编译版）
- 数据库/materials/原版解答/{索引.json, 90000x.pdf}（答案/解答编译版）
- 数据库/materials/检索文本/{tex,answer,old,answer_tex}.json（四来源）
- 数据库/materials/历史TeX/90000x.tex（历史版本原件，标注演示案例）
- 数据库/讲义原件/G20269901.pdf、G20269902.pdf（讲义原件）
- assets/question_images/90000x.png（当前题图）
- database/usage/使用记录_班级总表.csv
- database/import/question_objectives.csv
- database/import/目标映射/课时目标_zhao.csv
- database/import/标签字典_层级总表.csv
所有内容来自三道原创示例题，不使用任何真实题目素材。
"""
import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    import fitz  # 仅用于本生成器：bbox 计算与 PNG 光栅化（可选开发依赖，见 THIRD_PARTY_LICENSES.md）
except ImportError:
    fitz = None

APP = Path(__file__).resolve().parent.parent / "app"
MAT = APP / "database" / "materials"
ORIG = MAT / "原版PDF"
ANS = MAT / "原版解答"
TEXTS = MAT / "检索文本"
OLD = MAT / "历史TeX"
LEC = APP / "database" / "讲义原件"
IMG = APP / "assets" / "question_images"
USAGE_DIR = APP / "database" / "usage"
IMPORT = APP / "database" / "import"

_FONT_DIR = str((Path(__file__).resolve().parent.parent / "app" / "src" / "vendor" / "fonts").as_posix()) + "/"

HEAD = r"""\documentclass[10pt]{article}
\usepackage[UTF8,fontset=none]{ctex}
\usepackage{amsmath,amssymb}
\setCJKmainfont{NotoSerifCJKsc-Regular.otf}[Path=""" + _FONT_DIR + r"""]
\setCJKsansfont{NotoSansCJKsc-Regular.otf}[Path=""" + _FONT_DIR + r"""]
\pagestyle{empty}
\parindent=0pt
\begin{document}
"""


def _pdflatex(tex: str, tag: str) -> Path:
    out = Path(tag + ".pdf")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "doc.tex").write_text(tex, encoding="utf-8")
        run = subprocess.run(
            ["xelatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "doc.tex"],
            cwd=p, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode:
            raise ValueError(f"xelatex {tag} 失败: {run.stdout.decode(errors='replace')[-2000:]}")
        pdf = p / "doc.pdf"
        data = pdf.read_bytes()
    out.write_bytes(data)
    return out


def _render_page(pdf: Path, page: int, zoom: float = 2.0) -> tuple[float, float, bytes]:
    if fitz is None:
        raise RuntimeError("需要 PyMuPDF（可选开发依赖）进行 PNG 光栅化；请先 pip install PyMuPDF")
    doc = fitz.open(pdf)
    pg = doc[page]
    r = pg.rect
    pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    doc.close()
    return r.width, r.height, pix.tobytes("png")


def main() -> int:
    data = json.loads((Path(__file__).parent / "demo_questions.json").read_text(encoding="utf-8"))
    questions = data["questions"]
    demo_qids = [q["qid"] for q in questions]
    for d in (ORIG, ANS, TEXTS, OLD, LEC, IMG, USAGE_DIR, IMPORT):
        d.mkdir(parents=True, exist_ok=True)
    (IMPORT / "目标映射").mkdir(parents=True, exist_ok=True)

    stems_index, answers_index = {}, {}
    tex_json, answer_json, answer_tex_json, old_json = {}, {}, {}, {}
    old_tex_files = {}

    # 历史版本唯一事实来源：kernel.demo_seed.HISTORICAL_VERSIONS（与数据库写入同源）
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kernel"))
    from demo_seed import HISTORICAL_VERSIONS  # noqa: E402

    for q in questions:
        qid = q["qid"]
        stem = q["stem_tex"]
        solution = q["solution_tex"]
        answer = q["answer"]
        old_tex = HISTORICAL_VERSIONS[qid]

        # 题干编译版（含选项）
        stem_doc = HEAD + "\\textbf{题 " + qid + "　" + q["topic"] + "}\n\n" + stem + "\n"
        if q["options"]:
            stem_doc += "\\begin{enumerate}\n" + "".join(
                "\\item $" + o.strip("$") + "$\n" for o in q["options"]) + "\\end{enumerate}\n"
        stem_doc += "\\end{document}\n"
        stem_pdf = _pdflatex(stem_doc, f"stem_{qid}")
        w, h, png = _render_page(stem_pdf, 0)
        stems_index[qid] = [qid, [[0, int(round(h))]]]
        (IMG / f"{qid}.png").write_bytes(png)

        # 答案/解答编译版
        ans_doc = HEAD + "\\textbf{题 " + qid + "　参考答案与解答}\n\n答案：" + answer + "\n\n" + solution + "\n\\end{document}\n"
        ans_pdf = _pdflatex(ans_doc, f"ans_{qid}")
        w2, h2, _ = _render_page(ans_pdf, 0)
        # 生产格式：原版解答/索引.json = {qid: {字段: [frag, [[pg,h],...]]}}；frag 即解答原件文件名
        answers_index[qid] = {"解答或提示": [f"{qid}ans", [[0, int(round(h2))]]]}

        # 历史版本 TeX 原件（另存检索文本 + 原件文件）
        (OLD / f"{qid}.tex").write_text(old_tex, encoding="utf-8")
        old_tex_files[qid] = old_tex

        for dst in (ORIG / f"{qid}.pdf", ANS / f"{qid}ans.pdf"):
            dst.unlink(missing_ok=True)
        shutil.move(str(stem_pdf), str(ORIG / f"{qid}.pdf"))
        shutil.move(str(ans_pdf), str(ANS / f"{qid}ans.pdf"))
        tex_json[qid] = stem
        answer_json[qid] = answer
        answer_tex_json[qid] = solution
        old_json[qid] = old_tex

    (ORIG / "索引.json").write_text(json.dumps(stems_index, ensure_ascii=False, indent=1), encoding="utf-8")
    (ANS / "索引.json").write_text(json.dumps(answers_index, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, payload in (("tex", tex_json), ("answer", answer_json),
                          ("answer_tex", answer_tex_json), ("old", old_json)):
        (TEXTS / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    # 讲义原件 PDF（四份：集合/函数、椭圆/概率、导数、数列）
    lec_specs = [
        ("G20269901", "演示讲义一　集合与函数定义域（虚构演示内容）",
         ["双基梳理：集合的表示与运算、函数定义域的求法。", "巩固新知：000001、000004。"], [questions[0], questions[3]]),
        ("G20269902", "演示讲义二　椭圆基础与概率初步（虚构演示内容）",
         ["双基梳理：椭圆的标准方程与焦点；二项分布与数学期望。", "巩固新知：000002、000003。"], [questions[1], questions[2]]),
        ("G20269903", "演示讲义三　导数及其应用（虚构演示内容）",
         ["双基梳理：导数的几何意义、含参单调性讨论。", "巩固新知：000007。"], [questions[6]]),
        ("G20269904", "演示讲义四　数列基础（虚构演示内容）",
         ["双基梳理：等差数列通项与前 n 项和。", "巩固新知：000006。"], [questions[5]]),
    ]
    for lid, title, sections, qs in lec_specs:
        doc = HEAD + "\\textbf{" + title + "}\n\n"
        for s in sections:
            doc += "\\textbf{" + s + "}\n\n"
        for q in qs:
            doc += q["stem_tex"] + "\n\n"
        doc += "\\end{document}\n"
        p = _pdflatex(doc, lid)
        dst = LEC / f"{lid}.pdf"
        dst.unlink(missing_ok=True)
        shutil.move(str(p), str(dst))

    # 使用记录班级总表（生产格式：班名,题号,日期）
    usage_rows = ["班名,题号,日期"]
    usage_rows.append("演示班2099,000001,2099-06-10")
    usage_rows.append("演示班2099,000002,2099-06-10")
    usage_rows.append("演示班2099,000003,2099-06-17")
    usage_rows.append("演示班2099,000007,2099-06-24")
    usage_rows.append("演示班2100,000001,2100-03-12")
    usage_rows.append("演示班2100,000012,2100-04-15")
    (USAGE_DIR / "使用记录_班级总表.csv").write_text("\n".join(usage_rows) + "\n", encoding="utf-8-sig")

    # 教学目标 CSV（与 demo_seed 写入 goal 表同源）
    obj_rows = ["课时目标编码,单元目标编码,所属单元,目标内容,题目数,题号"]
    for q in questions:
        obj_rows.append(f"{q['goal_code']},{q['unit_code']},{q['topic']},{q['stem_tex'][:40]}…,1,{q['qid']}")
    (IMPORT / "目标映射" / "课时目标_zhao.csv").write_text("\n".join(obj_rows) + "\n", encoding="utf-8-sig")

    # 标签字典层级总表（生产格式：层级,标签,题数,题号范围）
    tag_rows = ["层级,标签,题数,题号范围"]
    seen_tags = []
    for q in questions:
        for t in q["tags"]:
            seen_tags.append((t, q["qid"]))
    from collections import OrderedDict
    by_tag = OrderedDict()
    for t, qid in seen_tags:
        by_tag.setdefault(t, []).append(qid)
    for t, qids in by_tag.items():
        tag_rows.append(f"演示,{t},{len(qids)},{','.join(qids)}")
    (IMPORT / "标签字典_层级总表.csv").write_text("\n".join(tag_rows) + "\n", encoding="utf-8-sig")

    # question_objectives.csv（四映射文件之一的口径占位：题号,来源,课时目标编码,单元目标编码,所属单元,标签,目标内容）
    map_rows = ["题号,来源,课时目标编码,单元目标编码,所属单元,标签,目标内容"]
    for q in questions:
        map_rows.append(f"{q['qid']},{q['source']},{q['goal_code']},{q['unit_code']},{q['topic']},{'、'.join(q['tags'])},{q['stem_tex'][:30]}…")
    (IMPORT / "question_objectives.csv").write_text("\n".join(map_rows) + "\n", encoding="utf-8-sig")

    print(f"演示素材生成完成：题目 {len(questions)} 道，讲义 {len(lec_specs)} 份，索引/检索文本/CSV 已写入")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
