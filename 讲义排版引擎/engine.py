"""Build local, reproducible TeX packages and PDF handouts from the published API."""
from contextlib import closing
from dataclasses import dataclass, field
import json
import hashlib
import os
from collections import defaultdict
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import zipfile

import fitz
from . import compiler
from .edgecheck import check_edges
from PIL import Image
from 统一数据访问层.bank import source_display
from 统一数据访问层 import KINDS, session

from . import reference as ref, stems

HERE = Path(__file__).resolve().parent
COLUMNS = dict(zip(("remark", "answer", "solution", "hint"), KINDS, strict=True))
COLORS = dict(zip(KINDS, ("KJremark", "KJanswer", "KJsolution", "KJsolution"), strict=True))
MISSING_TEXT = {"备注": "暂无备注", "答案": "暂无答案"}
EDITIONS = {
    "teacher": set(COLUMNS) | {"source", "tags", "goals", "usage", "rate"},
    "teacher_simple": set(COLUMNS) | {"source", "tags", "goals", "usage", "rate"},
    "teacher_sols": {"answer", "solution", "hint"},
    "withanswer": {"answer"},
    "student": set(),
}
COMMON = {"qid", "sections", "lesson_goals", "basics"}
OPTIONS = set().union(COMMON, *EDITIONS.values(), {"class_rates","unit_goals", "rate", "lecture_links"})
NUMERALS = "一二三四五六七八九十"


def formal_tag(tag):
    """仅身份为正式标签（level_path 不以“噪声”开头）时返回 True，排除占位/残片。"""
    return not (tag.get("level_path") or "").startswith("噪声")


ALLOWED = set("""
    begin end par quad qquad hfill text textrm textbf textit textnormal textcircled
    mathrm mathit mathbf mathbb mathcal mathscr boldsymbol operatorname dfrac tfrac frac
    sqrt left right middle big Big bigg Bigg bigl bigr Bigl Bigr overline underline overbrace
    underbrace vec overrightarrow overleftrightarrow hat widehat bar dot ddot
    alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda
    mu nu xi pi varpi rho varrho sigma tau upsilon phi varphi chi psi omega
    Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega
    times cdot div pm mp le ge leq geq ne neq approx sim simeq equiv congruence cong
    in notin subset subseteq supset supseteq cap cup bigcup bigcap emptyset varnothing
    infinity infty to mapsto Rightarrow Leftrightarrow longrightarrow Longrightarrow
    therefore because implies iff perp parallel angle triangle circ star ast mid lvert rvert
    vert lVert rVert Vert langle rangle lceil rceil lfloor rfloor
    sum prod int iint oint lim limsup liminf max min sup inf sin cos tan cot sec csc arcsin arccos
    arctan ln log exp det Pr gcd ker binom dbinom tbinom choose mod pmod bmod
    ldots cdots vdots ddots dots dotsc dotsb limits nolimits partial nabla forall exists
    cases substack overset underset stackrel noalign hline cline multicolumn arraystretch
    draw fill filldraw path node coordinate foreach clip color textcolor
    x y z t i j k n label phantom hphantom vphantom strut
    blank bracket beizhu linewidth textwidth hbox colorbox parbox
""".split())
ENV = {
    "math", "displaymath", "equation", "equation*", "align", "align*", "aligned", "alignedat",
    "gather", "gather*", "gathered", "split", "multline", "multline*", "cases",
    "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix", "array",
    "center", "flushleft", "enumerate", "itemize", "tabular", "tikzpicture", "scope",
}
ALLOWED.update(("item", "nonumber", "notag", "shortstack", "colon", "not", "fbox", "boxed", "displaystyle",
                "scriptstyle", "scriptscriptstyle", "footnotesize", "small", "setminus"))
ENV.add("eqnarray*")
ALLOWED.update("ell cosh sinh lg checkmark prime land lor neg subsetneq nRightarrow subsetneqq frown".split())
# Only project TeX from the published library reaches this parser. Request fields are escaped text.
TOKEN = re.compile(r"\\([A-Za-z]+|[^\n])")
MACRO = re.compile(r"\s*\\newcommand\s*\{\s*\\([A-Za-z]+)\s*\}\s*(\[[1-9]\])?\s*(\{.*\})\s*", re.S)
PLAIN = str.maketrans({"\\":r"\textbackslash{}", "{":r"\{", "}":r"\}", "%":r"\%", "$":r"\$",
                       "#":r"\#", "&":r"\&", "_":r"\_", "^":r"\textasciicircum{}",
                       "~":r"\textasciitilde{}"})


class ExportError(RuntimeError):
    pass


def esc(value):
    return " ".join(str(value or "").split()).translate(PLAIN)


def clean_tex(value):
    pattern = re.compile(r"(\\.)|%[^\r\n]*(?:\r?\n|$)")
    if "^^" in value or "\x00" in value or "\x1a" in value:
        raise ValueError("含 TeX 字符重编码或控制字符")
    return pattern.sub(lambda m: m[1] or "", value)


def checked_tex(value, deps=()):
    body = clean_tex(value)
    # 033474: keep the path delimiter, remove only the extra foreach terminator.
    loop=r"\foreach \i in {O,O_1}"+"\n"+r"{\filldraw (\i) circle (0.03);}"
    body=re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}",
                lambda m:m[0].replace(loop+";",loop).replace(loop.replace("O,O_1","M,N")+";",loop.replace("O,O_1","M,N")),body,flags=re.S)
    definitions = {}
    for candidate in deps:
        definition = MACRO.fullmatch(clean_tex(candidate))
        if definition:
            name, arity, contents = definition.groups()
            definitions[name] = (arity or "", contents)
    used = set()

    def validate(fragment, macro=False):
        # TikZ reads files with plot syntax even when shell escape is disabled.
        if re.search(r"\b(?:file|function|gnuplot|external|execute\s+at|table)\b", fragment, re.I) \
                and re.search(r"\\(?:draw|path|fill|node|coordinate|clip|begin\s*\{tikzpicture\})",fragment):
            raise ValueError("图形命令含文件读取、外部程序或执行选项")
        environments = list(re.finditer(r"\\(?:begin|end)\b", fragment))
        for start in environments:
            bound = re.match(r"\s*\{([A-Za-z*]+)\}", fragment[start.end():])
            if not bound or bound[1] not in ENV:
                raise ValueError("缺少受支持的排版环境")
        for m in TOKEN.finditer(fragment):
            cmd = m[1]
            if cmd in ALLOWED or cmd in "\\,;! {}_&%#$:^~|()[].-=":
                continue
            if cmd not in definitions or macro:
                raise ValueError(f"缺少安全的宏定义 \\{cmd}")
            used.add(cmd)

    # Validate only the local integer declarations and loop variable in these TikZ figures.
    def validate_picture(match):
        code=match[0]
        for var in ("l","m","n"):
            decl=r"\\def\s*\\"+var+r"\s*\{[0-9]{1,3}\}"
            if re.search(decl,code):
                code=re.sub(decl,"",code)
                code=re.sub(r"\\"+var+r"\b","1",code)
        if re.search(r"\\foreach\s*\\x/\\lab\s+in\s*\{",code):
            code=re.sub(r"\\lab\b","1",code)
        if re.search(r"\\foreach\s*\\p/\\pos/\\lab\s+in\s*\{",code):
            code=re.sub(r"\\(?:p|pos|lab)\b","1",code)
        return code
    validate(re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}",validate_picture,body,flags=re.S))
    result = []
    for name in sorted(used):
        arity, contents = definitions[name]
        validate(contents, macro=True)
        # Reject unmatched grouping before assembling a local macro definition.
        depth = 0
        for ch in re.sub(r"\\[{}]", "", contents):
            depth += int(ch == "{") - int(ch == "}")
            if depth < 0:
                raise ValueError("宏分组异常")
        if depth:
            raise ValueError("宏分组异常")
        result.append(r"\newcommand{\%s}%s%s" % (name, arity, contents))
    # Keep a complete aligned block together, allowing breaks on either side.
    # Only split plain two-column continuations at top-level operators.
    def responsive(m):
        formula=m[0]
        if r"\begin{aligned}" in formula:
            rows=formula.splitlines(keepends=True)
            for j,line in enumerate(rows):
                if j and line.startswith(("=", "+")) and len(rows[j-1])>=80 and "&=" in rows[j-1]:
                    prev=rows[j-1]
                    if (prev.count("{")==prev.count("}") and prev.count(r"\left")==prev.count(r"\right")
                            and prev.count("&")==1 and not prev.strip().endswith("\\\\")):
                        rows[j]="\\\\\n&"+line
            formula="".join(rows)
            if formula.startswith("$\n") and formula.endswith("\n$"):
                return r"\par\noindent\KJinline{"+formula+r"}\par\noindent "
        return r"\KJinline{"+formula+"}"
    body=re.sub(r"(?<![\\$])\$\s*\\begin\{(aligned|pmatrix|cases)\}[^$]*?\\end\{\1\}\s*\$(?!\$)",responsive,body)
    body=re.sub(r"(?<=\)),\\;(?=[A-Z])",lambda m:m[0]+r"\allowbreak ",body)
    return "\n".join(result), body


def boolean(value, name):
    if type(value) is not bool:
        raise ValueError(f"{name} 必须是布尔值")
    return value


def number(value, minimum, maximum, name):
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError(f"{name} 超出范围")
    return value


def string(value, cap, name):
    if not isinstance(value, str) or len(value) > cap or any(ord(c) < 32 for c in value):
        raise ValueError(f"{name} 必须是长度合适的单行文本")
    return value


def qid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError("题号应为保留前导零的六位数字字符串")
    return value


def list_of_strings(values, name):
    if not isinstance(values, (tuple, list)) or len(values) > 50:
        raise ValueError(f"{name} 必须是短文本列表")
    return [string(x, 80, name) for x in values]


def watermark(mark):
    if not isinstance(mark, dict):
        raise ValueError("watermark 必须是对象")
    defaults = dict(enabled=False, text="烤鸡市mj中学", size=16,
                    color="#000000", opacity=.08, angle=30, position="center", repeat=True)
    if mark.keys() - defaults.keys() - {"columns"}:
        raise ValueError("未知水印选项")
    data = defaults | mark
    boolean(data["enabled"], "enabled")
    boolean(data["repeat"], "repeat")
    string(data["text"], 60, "水印文字")
    data.pop("columns",None)  # Tolerate older saved settings; layout is automatic.
    number(data["size"], 6, 100, "水印字号")
    number(data["opacity"], 0, 1, "水印透明度")
    number(data["angle"], -180, 180, "水印角度")
    if data["position"] not in ("top", "center", "bottom") or not isinstance(data["color"], str) \
            or not re.fullmatch(r"#[0-9a-fA-F]{6}", data["color"]):
        raise ValueError("水印位置或颜色无效")
    return data


@dataclass
class Request:
    choice: dict
    edition: str
    fields: set
    font: float
    space: float
    separate: bool
    png: bool
    dpi: int
    mark: dict
    grades: list
    usages: list
    title: str

    @classmethod
    def parse(cls, data):
        keys = {"qid", "qids", "lecture", "lecture_name", "lecture_category", "sections", "edition", "fields",
                "font_size", "question_space_cm", "page_per_question", "png", "dpi", "watermark", "pixel_only",
                "grades", "usage_filter", "title", "mistake_dates", "infer_grade"}
        if not isinstance(data, dict) or data.keys() - keys:
            raise ValueError("请求有未知字段")
        boolean(data.get("pixel_only",False),"像素级写死")
        boolean(data.get("infer_grade",False),"推定年级")
        dates=data.get("mistake_dates",{})
        if not isinstance(dates,dict) or any(not re.fullmatch(r"\d{6}",q) or not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v) for q,v in dates.items()):
            raise ValueError("错题日期应为 YYYY-MM-DD")
        if "qids" in data:
            if data.keys() & {"qid", "lecture", "sections"}:
                raise ValueError("qids 不与其他选题方式混用")
            data = {k:v for k,v in data.items() if k!="qids"} | {"sections":[{"title":"","qids":data["qids"]}]}
        choice = data.keys() & {"qid", "lecture", "sections"}
        if not choice or "qid" in choice and len(choice) != 1:
            raise ValueError("请选择单题、讲义或自定义题单")
        if "qid" in choice:
            qid(data["qid"])
        if "lecture" in choice and not re.fullmatch(r"[A-Z][0-9]{8}", string(data["lecture"], 9, "讲义编号")):
            raise ValueError("讲义编号不合法")
        if "sections" in choice:
            sections = data["sections"]
            if not isinstance(sections, list) or not sections or len(sections) > 2000:
                raise ValueError("需提供含有题目的板块列表")
            count = 0
            for part in sections:
                if not isinstance(part, dict) or part.keys() != {"title", "qids"}:
                    raise ValueError("板块需提供 title 和 qids")
                string(part["title"], 80, "板块标题")
                if not isinstance(part["qids"], list) or not part["qids"]:
                    raise ValueError("板块不能为空")
                for q in part["qids"]:
                    qid(q)
                count += len(part["qids"])
            if count > 5000:
                raise ValueError("单次最多 5000 题次")
        edition = data.get("edition", "teacher")
        if not isinstance(edition, str) or edition not in EDITIONS:
            raise ValueError("未知版式版本")
        fields = data.get("fields", {})
        if not isinstance(fields, dict) or fields.keys() - OPTIONS:
            raise ValueError("未知栏目")
        active = COMMON | EDITIONS[edition]
        for name, enabled in fields.items():
            (active.add if boolean(enabled, name) else active.discard)(name)
        if edition == "student":
            active -= set(COLUMNS) | {"usage", "rate","class_rates"}
        for name in ("lecture_name", "lecture_category"):
            if name in data:
                string(data[name], 120, name)
        grades = list_of_strings(data.get("grades", ["高三"]), "grades")
        if set(grades) - {"高一", "高二", "高三"}:
            raise ValueError("年级应为高一、高二或高三")
        return cls(dict(data), edition, active, number(data.get("font_size", 10), 8, 16, "字号"),
                   number(data.get("question_space_cm", 0), 0, 20, "题后留白"),
                   boolean(data.get("page_per_question", False), "每题一页"),
                   boolean(data.get("png", True), "PNG"),
                   int(number(data.get("dpi", 180), 96, 360, "预览 DPI")),
                   watermark(data.get("watermark", {})), grades,
                   list_of_strings(data.get("usage_filter", []), "usage_filter"),
                   string(data.get("title", ""), 120, "标题"))


def wm_tex(mark):
    from .watermarks import render
    return render(mark,esc)


def include(name, opts):
    return r"\includegraphics[" + opts + "]{" + name + "}"


def graphic(name, opts):
    return r"\par\noindent " + include(name, opts) + r"\par"


@dataclass
class Job:
    req: Request
    root: Path
    issues: list = field(default_factory=list)
    materials: list = field(default_factory=list)

    def issue(self, code, message, q=None, kind=None):
        item = dict(code=code, message=message)
        if q:
            item.update(qid=q, field=kind)
        if item not in self.issues:
            self.issues.append(item)

    def pages(self, fn, *args, **kwargs):
        cursor = 0
        while True:
            page = fn(*args, **kwargs, limit=100, offset=cursor)
            yield from page["items"]
            cursor = page["next"]
            if cursor is None:
                break

    def sections(self, db):
        data = self.req.choice
        no = data.get("lecture")
        if "qid" in data:
            return None, self.req.title or "烤鸡市mj中学 题目 "+data["qid"], [("", [data["qid"]])]
        default_title = "烤鸡市mj中学"
        if no:
            filters = {"lecture": no}
            if data.get("lecture_category"):
                filters["category"] = data["lecture_category"]
            matches = [x for x in self.pages(db.catalog, "lectures", **filters)
                       if not data.get("lecture_name") or x["lecture_name"]==data["lecture_name"]]
            if len(matches) != 1:
                raise ValueError("讲义不存在或需指定讲义名称和类别")
            match = matches[0]
            default_title = "烤鸡市mj中学 "+no+" "+match["lecture_name"]
        if "sections" in data:
            return no, self.req.title or default_title, [(s["title"], s["qids"]) for s in data["sections"]]
        sections = {}
        for r in self.pages(db.lecture,no,category=match["lecture_cat"],name=match["lecture_name"]):
            sections.setdefault(r["block"], []).append(r["base_qid"])
        if not sections:
            raise ValueError("讲义没有可排版的直接题目")
        order = [x for x in ref.ORDER if no.startswith("G") and x in sections]
        extra = sections.keys()-set(order)
        order += sorted(extra)
        if extra and len(sections)>1:
            self.issue("BLOCK_ORDER", "接口未提供原板块总序，未登记板块以名称排序，可传 sections 覆盖")
        return no, self.req.title or default_title, [(k, sections[k]) for k in order]

    def preface(self, db, no):
        fields = self.req.fields
        if not no:
            return [], 0
        out = []
        index = 0
        for option, label in (("lesson_goals","课时目标"),("basics","双基梳理"),("unit_goals","单元目标")):
            if option in fields:
                self.issue("LECTURE_INTRO", f"正式接口未提供讲义级{label}，需要已确认的原件范围")
        return out,index

    def field(self, label, text, color="black"):
        return r"\KJfield{%s}{%s}{%s}" % (esc(label), color, esc(text))

    def stem(self, db, q, n, image):
        label = "(" + q + ")" if "qid" in self.req.fields else ""
        date=self.req.choice.get("mistake_dates",{}).get(q)
        if label and date:
            label+=" 最近失分 "+date
        lead = r"\KJnumber{%d}{%s}" % (n,esc(label))
        if self.req.edition=="teacher_sols":
            return r"\noindent " + lead + r"\strut\par"
        if image["status"]!="ok":
            self.issue("IMAGE_"+image["status"].upper(), "正式题图不可用",q,"题干")
            return r"\noindent " + lead + r" \textit{暂无正式题图}\par"
        data=stems.choose(q,image["data"],self.req.edition in ("student","withanswer"),self.versions)
        w,h,dpi=ref.stem(data)
        name="assets/q"+q+".png"
        target=self.root/name
        if not target.exists():
            target.write_bytes(data)
        col=ref.BODY-ref.INDENT
        scale=min(70/dpi*self.req.font/10,col/w,617/h)
        leading=self.req.font*1.65
        offset=(16*self.req.font if date else 4.5*self.req.font) if label else 0
        inline=min(scale,(col-offset)/w)
        if h*scale <= leading*3.2 and inline >= .75*scale:
            return (r"\noindent " +
                    r"\makebox[%gbp][l]{%s}" % (offset,lead) +
                    r"\raisebox{%gbp}{%s}\par" % (min(0,self.req.font*.9-h*inline),include(name,f"width={w*inline:.3f}bp")))
        return (r"\noindent " + lead + r"\strut\par\nobreak"+
                graphic(name,f"width={w*scale:.3f}bp"))

    def pdf(self,q,k,item):
        data=item["data"]
        name=f"assets/{q}-{list(KINDS).index(k)}.pdf"
        target=self.root/name
        if not target.exists():
            target.write_bytes(data)
        # The access layer still resolves and verifies the asset on every request.
        key=(hashlib.sha256(data).digest(),self.req.font)
        if key in _pdf_shapes:
            return "\n".join(graphic(name,opts) for opts in _pdf_shapes[key])
        result=[]
        available=ref.BODY-ref.INDENT
        with fitz.open(stream=data,filetype="pdf") as doc:
            for page in doc:
                pix=page.get_pixmap(colorspace=fitz.csGRAY)
                ink=Image.frombytes("L",(pix.width,pix.height),pix.samples).point(lambda v:255 if v<255 else 0).getbbox()
                if not ink:
                    raise ExportError(f"{q} 的{k}素材存在空白页")
                x0=min(82.5, ink[0])
                x1=max(min(ref.RIGHT,page.rect.width),min(page.rect.width,ink[2]+3))
                width=x1-x0
                scale=min(self.req.font/10,available/width,672/page.rect.height)
                result.append("page=%d,trim=%gbp 0bp %gbp 0bp,clip,width=%gbp" %
                                      (page.number+1,x0,page.rect.width-x1,width*scale))
        if len(_pdf_shapes)>=4096:_pdf_shapes.pop(next(iter(_pdf_shapes)))
        _pdf_shapes[key]=tuple(result)
        return "\n".join(graphic(name,opts) for opts in result)

    def output_material(self, q,k,item,inline=False):
        """渲染一条状态为 ok 的素材（TeX 或 PDF）。"""
        scope=item.get("scope")
        prefix=self.field("范围",scope) if scope else ""
        if item["source"]=="TeX":
            try:
                deps,body=checked_tex("\n\\par\n".join(item["parts"]),item["dependencies"])
            except ValueError as exc:
                self.issue("TEX_UNSUPPORTED",str(exc),q,k)
                return self.field(k,"原文排版依赖待核验",COLORS[k])
            line=r"\begingroup"+"\n"+deps+"\n"+r"\KJfield{%s}{%s}{%%" % (k,COLORS[k])+"\n"+body+"\n"+r"}\endgroup"
            if inline:
                line=r"\begingroup"+"\n"+deps+"\n"+r"\color{KJsolution}"+ "\n"+body+"\n"+r"\par\endgroup"
        else:
            line=("" if inline else self.field(k,"",COLORS[k])+"\n")+self.pdf(q,k,item)
        self.materials.append(dict(qid=q,field=k,source=item["source"],scope=scope))
        return prefix+line

    def render_one(self, q, k, item):
        """渲染单个栏目；确实无可用资料时用「暂无X」，异常归入 issues。"""
        if item["status"] == "ok":
            return self.output_material(q, k, item)
        if item["status"] == "missing":
            return self.field(k, MISSING_TEXT.get(k, "暂无资料"), COLORS[k])
        self.issue("MATERIAL_" + item["status"].upper(), item.get("reason", "资料状态异常"), q, k)
        return self.field(k, "资料待核验", COLORS[k])

    def render_solhint(self, q, sol, hint):
        """解答与提示合并为「解答或提示」一栏，与原件一致（提示在前、解答在后）。"""
        for k, item in (("解答", sol), ("提示", hint)):
            if item.get("status") not in ("ok", "missing"):
                self.issue("MATERIAL_" + item["status"].upper(), item.get("reason", "资料状态异常"), q, k)
        sol_ok = sol.get("status") == "ok"
        hint_ok = hint.get("status") == "ok"
        if not sol_ok and not hint_ok:
            text = "暂无解答或提示" if (sol.get("status") == "missing" and hint.get("status") == "missing") else "资料待核验"
            return [self.field("解答或提示", text, COLORS["解答"])]
        available=[(k,v) for k,v in (("提示",hint),("解答",sol)) if v["status"]=="ok"]
        first=available[0][1]
        head=r"\par\noindent 解答或提示\kern1bp:\kern4bp"
        if first["source"]!="TeX" or first.get("scope"): head+=r"\par"
        if first["source"]=="PDF" and not first.get("scope"):
            with fitz.open(stream=first["data"],filetype="pdf") as doc:
                if re.match(r"解答或提示[:：]",re.sub(r"\s+","",doc[0].get_text())):
                    head=""
        return [head]+[self.output_material(q,k,v,inline=True) for k,v in available]

    def goal_field(self, label, content):
        try:
            _,tex=checked_tex(content)
        except ValueError as exc:
            self.issue("GOAL_TEX",str(exc))
            return self.field(label,content)
        return r"\KJfield{%s}{KJinfo}{%s}" % (esc(label),tex)

    def metadata(self, q, info):
        f=self.req.fields
        out=[]
        if "goals" in f:
            goals=info["goals"]
            out += [self.field("目标","")]
            out += [self.goal_field(g["goal_code"],g["content"] or "暂无现行正文") for g in goals]
            if not goals:
                out += [r"\noindent 暂无目标\par"]
        if "tags" in f:
            out += [self.field("标签","；".join(t["name"] for t in info["tags"] if formal_tag(t)) or "暂无标签","KJtags")]
        return out

    def footer(self, info, db):
        f=self.req.fields
        out=[]
        if "usage" in f:
            classes=[r["class_name"] for r in info["classes"]
                     if not self.req.usages or any(t in r["class_name"] for t in self.req.usages)]
            groups=defaultdict(list)
            for c in classes:
                m=re.fullmatch(r"(\d{4}届高[一二三])(\d+)班",c)
                if m: groups[m[1]].append(m[2])
                else: groups[c]
            items=[]
            for label,nums in groups.items():
                if not nums: items.append(label)
                elif self.req.edition=="teacher_simple": items.append(f"{label} {len(nums)} 个班")
                else: items.append(label+" "+"、".join(nums)+"班")
            out.append(self.field("使用记录","；".join(items) or "暂无使用记录","KJusage"))
        if "source" in f:
            out += [self.field("来源",source_display(info),"KJusage")]
        if "lecture_links" in f:
            labels=list(dict.fromkeys(x["lecture_no"]+" "+x["lecture_name"] for x in info["lectures"] if x["direct_count"]))
            out += [self.field("对应讲义","；".join(labels) or "暂无对应讲义","KJinfo")]
        if "rate" in f or "class_rates" in f:
            total=next((v for v in info["statistics"]["rates"] if v["口径"]=="确定题日"),None)
            rate=[]
            def ratio(a,b):
                return rf"$\dfrac{{{int(a)}}}{{{int(b)}}}$（{a/b:.2%}）".replace("%",r"\%") if b else "暂无样本"
            def field(label,value):
                return r"\KJfield{"+label+"}{"+("KJclass" if label.startswith("逐班") else "KJrate")+"}{"+value+"}"
            if "rate" in f: out.append(field("正确率（确定题日）",ratio(total["分子"],total["分母"]) if total else "暂无样本"))
            for g in self.req.grades:
                row=next((a for a in info["statistics"]["grades"] if a["grade"]==g),None)
                rate.append(g+" "+(ratio(row["raw_full"],row["raw_n"]) if row else "暂无样本"))
            if rate and "rate" in f: out.append(field("正确率（班级观察原行）","；".join(rate)))
            if rate and "rate" in f and self.req.choice.get("infer_grade"):
                inferred=db.inferred_rates(info["qid"])
                values=[a['grade']+' '+ratio(a['full'],a['n']) for a in inferred['items'] if a['grade'] in self.req.grades]
                out.append(field("正确率（推定年级题日）","；".join(values)+"（全题排除 "+str(inferred['excluded_n'])+" 题日）"))
            if "class_rates" in f:
                lines=[]
                empty=defaultdict(list)
                for row in db.class_rates(info["qid"])["items"]:
                    name=row["name"]
                    if self.req.usages and not any(t in name for t in self.req.usages):continue
                    if self.req.grades and not any(g in name for g in self.req.grades):continue
                    if not row["used"] and not row["n"]:continue
                    if not row["n"]:
                        match=re.fullmatch(r"(\d{4}届高[一二三])(\d+)班",name)
                        if match:
                            empty[match[1]].append(match[2])
                            continue
                    lines.append(r"\mbox{"+esc(name)+("（仅订正）" if not row["used"] else "")+
                                 " "+ratio(row["full"],row["n"])+(f"（跨班{row['shared']}）" if row["shared"] else "")+"}")
                if empty:
                    lines.append("无样本："+"；".join(k+" "+"、".join(nums)+"班" for k,nums in empty.items()))
                out.append(r"\begingroup\raggedright "+field("逐班正确率（班内题日，含跨班，排除冲突）",r"；\allowbreak ".join(lines) or "暂无样本")+r"\endgroup")
        return out

    def bodies(self,db,entries):
        kinds=[k for name,k in COLUMNS.items() if name in self.req.fields]
        jobs=((q,k) for _,q in entries for k in kinds)
        needs_metadata=bool(self.req.fields & {"goals","tags","usage","source","rate","lecture_links","class_rates"})
        with closing(db.iter_exports(jobs)) as export:
            for n,q in entries:
                parts=[]
                info=db.detail(q,materials=False) if needs_metadata else None
                if needs_metadata and info is None:
                    raise ValueError(f"正式库没有题号 {q}")
                picture=db.image(q) if self.req.edition!="teacher_sols" else None
                parts += [r"\begin{KJquestion}",self.stem(db,q,n,picture)]
                if info:
                    # The original places remarks before goals and labels.
                    meta=self.metadata(q,info)
                else:
                    meta=[]
                items = {}
                for k in kinds:
                    item = next(export)
                    if (item["qid"], item["kind"]) != (q, k):
                        raise ExportError("补充素材顺序与请求不符")
                    items[k] = item
                # 顺序：备注 → 目标/标签 → 答案 → 解答或提示
                if "备注" in kinds:
                    parts.append(self.render_one(q, "备注", items["备注"]))
                if meta:
                    parts.extend(meta)
                    meta = []
                if "答案" in kinds:
                    parts.append(self.render_one(q, "答案", items["答案"]))
                if "解答" in kinds or "提示" in kinds:
                    sol = items.get("解答", {"status": "missing", "source": None})
                    hint = items.get("提示", {"status": "missing", "source": None})
                    parts.extend(self.render_solhint(q, sol, hint))
                parts.extend(meta)
                if info:
                    parts.extend(self.footer(info,db))
                if self.req.space:
                    parts.append(r"\par\vskip %gcm\relax" % self.req.space)
                parts.append(r"\end{KJquestion}")
                yield parts

    def write(self,db,progress=lambda x:None):
        self.versions=stems.records()
        no,title,sections=self.sections(db)
        preface,count=self.preface(db,no)
        qids=[q for _,qs in sections for q in qs]
        parts=[r"\input{handout.tex}",wm_tex(self.req.mark),r"\KJhead{"+esc(title)+"}",
               r"\begin{document}",r"\KJbody{%g}{%g}" % (self.req.font,self.req.font*2.2),
               r"\KJtitle{"+esc(title)+"}",*preface]
        step=0
        entries=[(n,q) for _,qs in sections for n,q in enumerate(qs,1)]
        workers=min(8,(os.cpu_count() or 2)//2,len(entries)//90)
        if workers>1:
            from .prepare import prepare
            stream=prepare(self,db,entries,progress,workers)
        else:
            stream=self.bodies(db,entries)
        with closing(stream):
            for block,questions in sections:
                for n,q in enumerate(questions,1):
                    if self.req.separate and step:
                        parts.append(r"\newpage")
                    if n==1 and block and "sections" in self.req.fields:
                        count += 1
                        if (step==0 and no==ref.NO and block==ref.ORDER[0]
                                and {"lesson_goals","basics"}<=self.req.fields):
                            # The first printed section follows the second introductory region.
                            # Match its measured 257.08 bp baseline and 27.90 bp question gap.
                            parts += [r"\vskip-17.9bp",section(count,block),r"\vskip-7.1bp\nobreak"]
                        else:
                            parts.append(section(count,block))
                    step+=1
                    parts.append(r"\typeout{KJQ="+q+"}")
                    if workers<=1:progress(f"整理题目 {step}/{len(qids)}")
                    parts.extend(next(stream))
            if next(stream,None) is not None:raise ExportError("排版题量异常")
        parts.append(r"\typeout{KJEND}\end{document}")
        (self.root/"main.tex").write_text("\n".join(parts)+"\n",encoding="utf8")
        return len(qids)


def section(n,label):
    return r"\KJsection{%s}{%s}" % (NUMERALS[n-1] if n<=10 else str(n),esc(label))


def fast_pdf(directory,progress,*,pixel=False):
    """Convert disjoint ranges of a single XDV. Typeset only the folios separately."""
    aux=(directory/'main.aux').read_text('utf8',errors='replace')
    pages=int(re.search(r'\\KJtotal\s*\{(\d+)\}',aux)[1])
    driver=Path(shutil.which('xelatex')).with_name('xdvipdfmx.exe')
    workers=min(16,max(1,2*(os.cpu_count() or 2)//3),max(1,(pages+23)//24))
    raster=False
    if pixel and pages>=100 and workers>1:
        from .sharepdf import worker_count,flatten
        limit=worker_count(pages)
        if limit>=workers:
            workers,raster=limit,True
    size=(pages+workers-1)//workers
    # xdvipdfmx -s does not replay color pushes on preceding pages.
    # Walk XDV back-pointers and split only outside colored spans.
    xdv=(directory/'main.xdv').read_bytes()
    pos=int.from_bytes(xdv.rstrip(b'\xdf')[-5:-1],'big')
    if xdv[pos]!=248:raise ExportError("XDV 尾部无法识别")
    offsets=[pos]
    for _ in range(pages):
        k=pos+(1 if xdv[pos]==248 else 41)
        pos=int.from_bytes(xdv[k:k+4],'big')
        if pos>=offsets[-1] or xdv[pos]!=139:raise ExportError("XDV 分页索引异常")
        offsets.append(pos)
    offsets.reverse()
    starts=[1]
    warmup=0
    colors=[]
    for n,(a,b) in enumerate(zip(offsets,offsets[1:]),1):
        if n>1 and (not colors or colors==[b'color push gray 0']):
            # Page one may end inside a solution. Replay through the first
            # neutral boundary to initialize PGF without leaking its color.
            if not warmup:warmup=n-1
            if n>=starts[-1]+size:starts.append(n)
        part=xdv[a:b]
        for match in re.finditer(rb'\xef(.)color (push |pop)',part,re.S):
            op=part[match.start()+2:match.start()+2+match[1][0]]
            if op==b'color pop':colors.pop()
            else:colors.append(op)
    ends=dict(zip(starts,starts[1:]+[pages+1]))
    folios=r"""\documentclass[10pt]{article}
\usepackage[paperwidth=595.28bp,paperheight=841.89bp]{geometry}
\pagestyle{empty}
\font\KJdigits="Latin Modern Roman:script=latn;mapping=tex-text;" at 10bp
\def\KJfolio{\put(537.675bp,-43.5bp){\makebox[0pt][r]{-- \thepage\ of \KJtotal\ --}}}
\def\KJtotal{%d}
\AddToHook{shipout/foreground}{\KJdigits\KJfolio}
\begin{document}
\newcount\KJcount
\loop\null\newpage\advance\KJcount by 1\relax\ifnum\KJcount<%d\relax\repeat
\end{document}"""%(pages,pages)
    (directory/'folios.tex').write_text(folios,'utf8')
    def run(argv):
        result=subprocess.run(argv,cwd=directory,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
        if result.returncode:
            raise ExportError(result.stdout[-600:].decode('utf8','replace'))
    parallel_check=len(starts)>1 and pages>=100
    raster=raster and parallel_check
    def convert(a):
        end=ends[a]-1
        run([driver,'-z','2','-s',(f'1-{warmup},' if a>1 else '')+f'{a}-{end}','-o',f'p{a}.pdf','main.xdv'])
        if parallel_check:
            import sys
            numbers.result()
            run([sys.executable,'-E','-s','-B','-X','utf8',str(HERE/'edgecheck.py'),str(a),
                 str(warmup if a>1 else 0),str(end)]+(["raster"] if raster else []))
    from concurrent.futures import as_completed
    stage="并行生成与核验 300 DPI 像素版" if raster else "并行生成 PDF"
    progress(f'{stage} · {pages} 页 · {len(starts)} 组')
    with ThreadPoolExecutor(max_workers=workers+1) as pool:
        numbers=pool.submit(run,[shutil.which('xelatex'),'--disable-installer','--disable-write18','-interaction=nonstopmode','-halt-on-error','folios.tex'])
        for n,f in enumerate(as_completed([pool.submit(convert,a) for a in starts]),1):
            f.result()
            progress(stage+f' · 已完成 {n}/{len(starts)} 组')
        numbers.result()
    if raster:
        # Workers already stamped each page with the final folio. Write the
        # validated image streams directly instead of merging a second PDF.
        with _render_lock,fitz.open(directory/'folios.pdf') as nums:
            if len(nums)!=pages:raise ExportError('页码数量异常')
        frames=[(a-1,ends[a]-1,directory/f'f{a}.bin') for a in starts]
        flatten(None,directory/'main.pdf',_render_lock,progress,frames=frames)
    else:
        merge_segments(directory,progress,pages,starts,ends,warmup)
    if parallel_check:
        issues=[item for a in starts for item in json.loads((directory/f'p{a}.json').read_text('utf8'))]
        (directory/'checked.json').write_text(json.dumps(issues),'utf8')
    if raster:(directory/'raster.ok').touch()


def merge_segments(directory,progress,pages,starts,ends,warmup):
    from .edgecheck import check_resources
    progress('按原页序合并 PDF')
    with _render_lock,fitz.open() as merged,fitz.open(directory/'folios.pdf') as nums:
        if len(nums)!=pages:raise ExportError('页码数量异常')
        for a in starts:
            with fitz.open(directory/f'p{a}.pdf') as part:
                if len(part)!=ends[a]-a+(warmup if a>1 else 0):raise ExportError('分段页数异常')
                merged.insert_pdf(part,from_page=(warmup if a>1 else 0),links=False,annots=False)
        # Replaying the neutral prefix restores document-level PGF resources on every shard.
        for page in merged:
            check_resources(page,page.number+1 in starts and page.number)
        merged.save(directory/'main.pdf')


def cache_repeated_labels(source):
    """Reuse glyphs only within the fixed-size body of this XeTeX run.
    Unbox horizontally so paragraph wrapping and page breaks stay native.
    Empty headings, formulas, author TeX and the editable export are untouched.
    """
    import collections
    fields=re.compile(r'^\\KJfield\{(?:来源|备注|对应讲义|正确率[^}]+|标签|解答或提示|K[0-9A-Z]+|使用记录)\}'
                      r'\{KJ\w+\}\{[^$#\\{}%\n]+\}$',re.M)
    freq=collections.Counter(m[0] for m in fields.finditer(source))
    keys={k:str(i) for i,(k,f) in enumerate(freq.most_common(250)) if f>=3}
    if not keys:return source
    macro=(r"\def\KJfill#1#2#3#4{\par\noindent\ifcsname KJlabel#1\endcsname\else"
           r"\expandafter\newbox\csname KJlabel#1\endcsname"
           r"\global\setbox\csname KJlabel#1\endcsname=\hbox{#2\kern1bp:\kern4bp{\color{#3}#4}}"
           r"\fi\unhcopy\csname KJlabel#1\endcsname\par}")
    return fields.sub(lambda m:r"\KJfill{"+keys[m[0]]+"}"+m[0][8:] if m[0] in keys else m[0],
                      source.replace(r'\begin{document}',macro+r'\begin{document}',1))

def compile_tex(directory,progress=lambda x:None,*,fast=False,worker=None,inline=False,pixel=False):
    engine=shutil.which("xelatex")
    if not engine:
        raise ExportError("本机找不到 XeLaTeX")
    cmd=[engine,*(["--disable-installer","--disable-write18"] if "miktex" in str(engine).lower() else ["-no-shell-escape"]),"-interaction=nonstopmode",
         "-halt-on-error","-jobname=main","-file-line-error","main.tex"]
    source=(directory/"main.tex").read_text("utf8")
    markers=re.findall(r"\\typeout\{KJQ=(\d{6})\}",source)
    fast=(fast or inline) and os.name=="nt" and "miktex" in str(engine).lower() and source.startswith(r"\input{handout.tex}")
    if fast:
        # Same line mapping and same graphicx math as the standalone source.
        command=r"\def\KJfast{1}" if not inline else ""
        if not worker:command+=r"\def\KJdirect{1}\input{handout.tex}"
        if not inline and len(markers)>=24:source=cache_repeated_labels(source)
        (directory/"internal.tex").write_text(command+"\n"+source.split("\n",1)[1],"utf8")
    for i in range(1 if fast else 2):
        phase=f"XeLaTeX 第 {i+1}/2 遍 · "+("计算分页" if not i else "生成终稿")
        if fast:phase="XeLaTeX 单遍排版"
        progress(phase+" · 加载模板")
        args=cmd if i else cmd[:-1]+["-no-pdf",r"\def\KJdraft{1}\input{main.tex}"]
        if fast:args=cmd[:-1]+["-no-pdf","internal.tex"]
        loglines=[]
        start=time.monotonic()
        if fast and worker:
            worker.stdin.write(b"\\input{internal.tex}\n")
            worker.stdin.close()
        with (worker if fast and worker else subprocess.Popen(args,cwd=directory,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)) as result:
            timeout=threading.Timer(900,result.kill)
            timeout.start()
            try:
                done=0
                for raw in (iter(result.log_queue.get,None) if hasattr(result,"log_queue") else result.stdout):
                    line=raw.decode("utf8","replace")
                    loglines.append(line)
                    m=re.match(r"KJQ=(\d{6})",line)
                    if m:
                        done+=1
                        progress(f"{phase} · 第 {done}/{len(markers)} 题 · {m[1]}")
                    elif line.startswith("KJEND"):
                        progress(phase+(" · 写入 PDF 和字体" if i else " · 汇总页数"))
                result.wait()
            except InterruptedError:
                result.terminate()
                raise
            finally:
                timeout.cancel()
        if time.monotonic()-start>=900 and result.returncode:raise ExportError(phase+" 超过 15 分钟，请缩小题量")
        log="".join(loglines)
        if result.returncode:
            raise ExportError("XeLaTeX 编译失败\n"+ "\n".join(log.splitlines()[-20:]))
        if re.search(r"Missing character: There is no ",log):
            loglines=[]
            context=""
            for line in log.splitlines():
                if line.startswith("KJQ="):context="题号 "+line[4:10]+" · "
                if line.startswith("Missing character"):loglines.append(context+line)
            raise ExportError("字体存在缺字\n"+"\n".join(loglines[:8]))
    if fast:
        try:
            if inline:
                driver=Path(engine).with_name("xdvipdfmx.exe")
                subprocess.run([driver,'-z','2','-o','main.pdf','main.xdv'],cwd=directory,
                               stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True,timeout=900)
            else:fast_pdf(directory,progress,pixel=pixel)
        except InterruptedError:raise
        except Exception as exc:
            progress("并行转换不可用，切换常规编译 · "+str(exc)[:100])
            (directory/"folios.pdf").unlink(missing_ok=True)
            (directory/"checked.json").unlink(missing_ok=True)
            return compile_tex(directory,progress)+[dict(code="RECOVERED",message="并行转换已切换到常规编译，原因为 "+str(exc)[:160])]
    issues=[]
    q=""
    for line in log.splitlines():
        if line.startswith("KJQ="):q=line[4:10]
        m=re.search(r"Overfull \\([hv])box \(([\d.]+)pt too",line)
        if not m or float(m[2])<2:continue
        where=re.search(r"lines? (\d+)",line)
        pos=int(where[1]) if where else None
        issues.append(dict(code="LAYOUT",qid=q,field="排版",message=("行宽" if m[1]=="h" else "高度")+
            f"超出版心 {float(m[2]):.1f} pt"+(f" · TeX 第 {pos} 行" if pos else "")))
    return issues

def status(output_dir):
    """Read the completed task manifest. The caller owns queue and running states."""
    folder=Path(output_dir)
    for filename in ("result.json","error.json"):
        file=folder/filename
        if file.is_file():
            return json.loads(file.read_text("utf8"))
    return {"status":"pending"}


_pdf_shapes={}
_recent={}
_render_lock=threading.Lock()

def preview_page(folder, number, receipt):
    folder=Path(folder)
    if receipt.get("status") not in ("partial","ok") or not 1<=number<=receipt["pages"]:
        raise ValueError("无此预览页")
    target=folder/"preview"/f"{number:04d}.png"
    with _render_lock:
        if not target.exists() and receipt.get("on_demand"):
            tmp=target.with_suffix(".part.png")
            try:
                with fitz.open(folder/"main.pdf") as pdf:
                    pdf[number-1].get_pixmap(dpi=receipt["dpi"],alpha=False).save(tmp)
                tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
    return target

def generate(request, output_dir,progress=lambda x:None,*,on_demand=False):
    req=Request.parse(request)
    out=Path(output_dir).absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("目标目录已存在")
    out.parent.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter()
    with compiler.workspace(out.parent,prepare_template) as (tmp,bundle,worker):
        published=tmp/"result"
        published.mkdir()
        job=Job(req,bundle)
        try:
            with _render_lock,session() as db:
                count=job.write(db,progress)
                batch=db.health()["run"]
            if not count:
                raise ExportError("没有题目可导出")
            if job.issues:
                progress("资料预检 · "+json.dumps(job.issues,ensure_ascii=False))
            pixel_only=req.choice.get("pixel_only",False)
            pdf=tmp/"original.pdf" if pixel_only else published/"main.pdf"
            digest=hashlib.sha256()
            for f in sorted([bundle/"main.tex",bundle/"handout.tex",*(bundle/"assets").iterdir()]):
                if f.is_file():
                    digest.update(f.relative_to(bundle).as_posix().encode()+b"\0"+hashlib.sha256(f.read_bytes()).digest())
            key=(digest.digest(),pixel_only)
            hit=flat_hit=False
            # A normal PDF may be flattened. An image-only PDF must never be
            # returned in place of the editable version or rasterized again.
            for candidate in ([key,(key[0],False)] if pixel_only else [key]):
                cached=_recent.get(candidate)
                if not cached:continue
                dest=published/"main.pdf" if candidate[1] else pdf
                try:
                    with cached[0].open("rb") as original:
                        with dest.open("wb") as copy:
                            h=hashlib.sha256()
                            while chunk:=original.read(1024*1024):
                                h.update(chunk)
                                copy.write(chunk)
                except FileNotFoundError:
                    continue
                if h.digest()!=cached[1]:
                    dest.unlink()
                    continue
                progress("复用已核验的相同像素版" if candidate[1] else "复用相同源码及素材的 PDF")
                job.issues.extend(cached[2])
                hit,flat_hit,pdf=True,candidate[1],dest
                break
            def package():
                if pixel_only:return
                with zipfile.ZipFile(published/"tex.zip","w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as zip_file:
                    for file in [bundle/"main.tex",bundle/"handout.tex",*sorted((bundle/"assets").iterdir())]:
                        zip_file.write(file,file.relative_to(bundle),compress_type=zipfile.ZIP_STORED if file.suffix in (".png",".pdf") else zipfile.ZIP_DEFLATED)
                    zip_file.write(HERE/"资源包编译说明.md","编译说明.md")
            with ThreadPoolExecutor(max_workers=1) as zipper:
                packed=zipper.submit(package)
                if not hit:
                    job.issues.extend(compile_tex(bundle,progress,fast=True,worker=worker,pixel=pixel_only))
                    if pixel_only and (bundle/"raster.ok").exists():
                        flat_hit=True
                        pdf=published/"main.pdf"
                    (bundle/"main.pdf").replace(pdf)
                with _render_lock,fitz.open(pdf) as doc:
                    pages=len(doc)
                    if not hit and (bundle/'checked.json').exists():
                        job.issues.extend(json.loads((bundle/'checked.json').read_text('utf8')))
                    elif not hit:
                        job.issues.extend(check_edges(doc,progress))
                        if (bundle/"folios.pdf").exists():
                            progress("写入总页码")
                            with fitz.open(bundle/"folios.pdf") as nums:
                                for page in doc:
                                    page.show_pdf_page(page.rect,nums,page.number)
                            doc.saveIncr()
                    if pages==0:
                        raise ExportError("生成文档为空")
                if pixel_only and not flat_hit:
                    from .sharepdf import flatten
                    flatten(pdf,published/"main.pdf",_render_lock,progress)
                    pdf=published/"main.pdf"
                if req.png:
                    preview=published/"preview"
                    preview.mkdir()
                    with _render_lock,fitz.open(pdf) as doc:
                        for page in doc:
                            if on_demand and page.number:break
                            progress("渲染首页" if on_demand else f"渲染预览 {page.number+1}/{pages}")
                            page.get_pixmap(dpi=req.dpi,alpha=False).save(preview/f"{page.number+1:04d}.png")
                if not packed.done():progress("打包 TeX 资源")
                packed.result()
                fixes=[i for i in job.issues if i["code"]=="FIT"]
                if fixes and not pixel_only:
                    with (bundle/"handout.tex").open("a",encoding="utf8") as f:
                        for i in fixes:
                            f.write("\n"+r"\expandafter\def\csname KJfit"+str(i["page"])+r"\endcsname{"+i["matrix"]+"}\n")
                    package()
            result=dict(on_demand=bool(on_demand and req.png),dpi=req.dpi,reused=hit,status="partial" if any(i["code"] not in ("LAYOUT","FIT","RECOVERED") for i in job.issues) else "ok",pages=pages,
                        batch=batch,question_count=count,
                        files=dict(pdf="main.pdf",tex="tex.zip",preview="preview" if req.png else None),
                        issues=job.issues,materials=job.materials)
            result["pixel_only"]=pixel_only
            if pixel_only:result["files"]["tex"]=None
            with pdf.open("rb") as stream:pdfhash=hashlib.file_digest(stream,"sha256").digest()
            result["seconds"]=round(time.perf_counter()-started,3)
            (published/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
            published.rename(out)
            with _render_lock:
                if len(_recent)>=32:_recent.pop(next(iter(_recent)))
                _recent[key]=(out/"main.pdf",pdfhash,[x for x in job.issues if x["code"] in ("LAYOUT","EDGE","FIT")])
            return result
        except ValueError:
            raise
        except Exception as error:
            message=str(error).replace(str(tmp),"临时目录")
            (published/"error.json").write_text(json.dumps(dict(status="failed",message=message),ensure_ascii=False),encoding="utf8")
            for path in [published/"main.pdf", published/"tex.zip"]:
                path.unlink(missing_ok=True)
            if (published/"preview").exists():
                shutil.rmtree(published/"preview")
            published.rename(out)
            raise ExportError(message) from error



def prepare_template(bundle):
    """Install the shared handout template and optional portable fonts."""
    shutil.copyfile(HERE/"handout.tex",bundle/"handout.tex")
    # Only our pinned driver has the measured geometry and clip sequence used
    # by the private fast path. Standalone TeX uses stock graphicx throughout.
    tex=HERE.parent/"runtime/TeX"
    driver=tex/"tex/latex/graphics-def/xetex.def"
    exe=shutil.which("xelatex")
    if (exe and Path(exe).resolve().is_relative_to(tex.resolve()) and driver.is_file()
        and hashlib.sha256(driver.read_bytes()).hexdigest()=="13d509c28743a76de667c5b0f238256381661299a981ca3446f34947338fdb64"):
        template=bundle/"handout.tex"
        template.write_text(template.read_text("utf8").replace(r"\ifdefined\KJcachedPDF",r"\ifdefined\KJdirect"),"utf8")
    winfonts=Path(os.environ.get('SystemRoot','C:/Windows'))/'Fonts'
    if os.getenv('KJ_FALLBACK')=='1' or not all((winfonts/n).exists() for n in ('STZHONGS.TTF','simhei.ttf')):
        fonts=HERE.parent/'fonts'
        for n in ('NotoSerifSC-VF.ttf','NotoSansSC-VF.ttf','OFL.txt'):
            shutil.copyfile(fonts/n,bundle/'assets'/n)
        template=bundle/'handout.tex'
        template.write_text(template.read_text('utf8').replace(
            r'\setCJKmainfont[BoldFont=SimHei]{STZhongsong}',
            r'\setCJKmainfont[Path=assets/,BoldFont=NotoSansSC-VF.ttf]{NotoSerifSC-VF.ttf}').replace(
            r'\newCJKfontfamily\KJhei{SimHei}',r'\newCJKfontfamily\KJhei[Path=assets/]{NotoSansSC-VF.ttf}'),'utf8')
