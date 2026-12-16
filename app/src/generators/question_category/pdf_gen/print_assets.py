"""构建参考学案使用的字体子集和 10 TeX pt 行内公式。"""
import base64
import io
import json
import re
import subprocess
import tempfile
from pathlib import Path
import fitz
from fontTools import subset
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

BP = 72 / 72.27


def font_bytes(path, chars):
    font = TTFont(path)
    sub = subset.Subsetter()
    sub.populate(text="".join(chars))
    sub.subset(font)
    if "CFF " in font:
        source = font.getGlyphSet()
        glyphs = {}
        for name in font.getGlyphOrder():
            pen = TTGlyphPen(None)
            source[name].draw(Cu2QuPen(pen, 0.5, reverse_direction=True))
            glyphs[name] = pen.glyph()
        del font["CFF "]
        build = FontBuilder(font=font)
        build.isTTF = True
        font.sfntVersion = "\x00\x01\x00\x00"
        for old in ("maxp","VORG"):
            if old in font: del font[old]
        build.setupGlyf(glyphs)
        build.setupMaxp()
        font["post"].formatType = 3.0
    output = io.BytesIO()
    font.save(output)
    return base64.b64encode(output.getvalue()).decode()


def fonts(chars):
    def lm(name):
        return subprocess.check_output(["kpsewhich", name+".otf"],text=True).strip()
    # 公开版字体（OFL/Apache）：随仓库分发的 Droid Sans Fallback（TrueType glyf 轮廓，
    # 引擎内部 jsPDF 仅支持 TrueType；Noto CJK 为 CFF 轮廓仅用于 xelatex 原件排版）。
    here = Path(__file__).resolve().parents[3] / "vendor" / "fonts"
    droid = str(here/"DroidSansFallbackFull.ttf")
    return {name:font_bytes(path, chars) for name,path in {
        "NotoSerifCJKsc":droid,
        "NotoSansCJKsc":droid,
        "LMRoman10-Regular":lm("lmroman10-regular"), "LMRoman12-Bold":lm("lmroman12-bold")}.items()}


def formula_art(texts):
    expressions = sorted({t for s in texts.values() for t in re.findall(r"\$([^$]+)\$",s)})
    if not expressions:
        # 空公式集：无任何 $..$ 表达式时直接返回空素材，不触发 pdflatex。
        # （判断对象是提取后的 expressions，而不是 texts：texts 非空但无公式同样回退。）
        return {}
    head = r"""\documentclass[10pt]{article}
\usepackage{amsmath,amssymb}
\begin{document}\pagestyle{empty}
\pdfhorigin=0pt\pdfvorigin=0pt
\newwrite\metrics\immediate\openout\metrics=metrics.txt
\def\formula#1{\setbox0=\hbox{$#1$}
\pdfpagewidth=\dimexpr\wd0+2pt\relax
\pdfpageheight=\dimexpr\ht0+\dp0+2pt\relax
\immediate\write\metrics{\number\ht0}
\shipout\vbox{\offinterlineskip\kern1pt\hbox{\kern1pt\box0}\kern1pt}}
"""
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)
        (path/"formulas.tex").write_text(head+"\n".join(r"\formula{"+e+"}" for e in expressions)+r"\end{document}","utf8")
        run = subprocess.run(["pdflatex","-no-shell-escape","-halt-on-error","-interaction=nonstopmode","formulas.tex"],cwd=path,stdout=subprocess.PIPE,timeout=60)
        if run.returncode: raise ValueError(run.stdout.decode(errors="replace")[-2000:])
        heights=(path/"metrics.txt").read_text().splitlines()
        with fitz.open(path/"formulas.pdf") as doc:
            if len(doc)!=len(expressions) or len(heights)!=len(doc): raise ValueError("公式页计数不符")
            return {tex:[page.rect.width,page.rect.height,(int(ht)/65536+1)*BP,
                         base64.b64encode(page.get_pixmap(matrix=fitz.Matrix(6,6),alpha=True).tobytes("png")).decode()]
                    for tex,page,ht in zip(expressions,doc,heights)}
