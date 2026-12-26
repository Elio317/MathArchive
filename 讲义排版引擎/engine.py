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
    if mark.keys() - defaults.keys():
        raise ValueError("未知水印选项")
    data = defaults | mark
    boolean(data["enabled"], "enabled")
    boolean(data["repeat"], "repeat")
    string(data["text"], 60, "水印文字")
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
                "font_size", "question_space_cm", "page_per_question", "png", "dpi", "watermark",
                "grades", "usage_filter", "title", "mistake_dates", "infer_grade"}
        if not isinstance(data, dict) or data.keys() - keys:
            raise ValueError("请求有未知字段")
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
    if not mark["enabled"] or not mark["text"] or not mark["opacity"]:
        return ""
    shift = {"center": 0, "top": 154, "bottom": -154}[mark["position"]]
    # Coordinates relative to the top left of the physical page (shipout hook).
    repeated=mark["repeat"]
    if repeated:
        import random
        rng=random.Random(mark["text"]+str(mark["angle"]))
        positions=[(x+rng.uniform(-29,29),-70-140*i+shift*.22+rng.uniform(-10,10),
                    mark["angle"]+rng.uniform(-9,9)) for i in range(6) for x in (144,451)]
    else:
        positions=[(297.64,-420.945+shift,mark["angle"])]
    definitions=[]
    nodes=[]
    for i,(x,y,angle) in enumerate(positions):
        box=r"\KJstamp"+chr(65+i)
        stamp=(r"\sbox{\KJstamp}{\tikz{\node[inner sep=0pt,rotate=%g,text=KJwatermark,text opacity=%g]"
               r"{\fontsize{%gbp}{%gbp}\selectfont %s};}}" %
               (angle,mark["opacity"],mark["size"],mark["size"]+2,esc(mark["text"])))
        if repeated:
            stamp+=(r"\ifdim\wd\KJstamp>238bp\sbox{\KJstamp}{\resizebox{238bp}{!}{\usebox{\KJstamp}}}\fi"
                    r"\ifdim\ht\KJstamp>116bp\sbox{\KJstamp}{\resizebox{!}{116bp}{\usebox{\KJstamp}}}\fi")
        definitions.append(r"\newsavebox{"+box+r"}\AtBeginDocument{"+stamp.replace(r"\KJstamp",box)+"}")
        nodes.append(r"\put(%gbp,%gbp){\makebox(0,0){\usebox{%s}}}"%(x,y,box))
    return (r"\definecolor{KJwatermark}{HTML}{"+mark["color"][1:]+"}\n"+
            "\n".join(definitions)+"\n"+
            r"\AddToHook{shipout/foreground}{\ifdefined\KJdraft\else "+
            "%\n".join(nodes)+r"\fi}")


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
        if no == ref.NO:
            requested = (["lesson"] if "lesson_goals" in fields else []) + (
                ["basics1", "basics2"] if "basics" in fields else [])
            if requested:
                united = len(requested)==3
                if united:
                    requested=["intro","basics2"]
                preface = ref.preface_assets(self.root, requested)
                if united:
                    name,height=preface["intro"]
                    out += [graphic(name, f"width={ref.BODY}bp,height={height}bp"),r"\newpage"]
                    name,height=preface["basics2"]
                    out += [graphic(name, f"width={ref.BODY}bp,height={height}bp")]
                    index += 2
                if "lesson" in preface:
                    name, height = preface["lesson"]
                    out += [graphic(name, f"width={ref.BODY}bp,height={height}bp")]
                    index += 1
                if "basics1" in preface:
                    if out:
                        out += [r"\vskip14bp"]
                    name, height = preface["basics1"]
                    out += [graphic(name, f"width={ref.BODY}bp,height={height}bp"), r"\newpage"]
                    name, height = preface["basics2"]
                    out += [graphic(name, f"width={ref.BODY}bp,height={height}bp")]
                    index += 1
            if "unit_goals" in fields:
                record = next((x for x in self.pages(db.catalog, "goals", kind="D", unit="08")
                               if x["code"] == ref.UNIT), None)
                if record and record["content"]:
                    index += 1
                    out += [section(index, "单元目标"), self.goal_field("单元目标", ref.UNIT+" "+record["content"])]
                else:
                    self.issue("UNIT_GOAL", "当前教学目标目录没有该单元目标正文")
        else:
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
                result.append(graphic(name,"page=%d,trim=%gbp 0bp %gbp 0bp,clip,width=%gbp" %
                                      (page.number+1,x0,page.rect.width-x1,width*scale)))
        return "\n".join(result)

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

    def write(self,db,progress=lambda x:None):
        self.versions=stems.records()
        no,title,sections=self.sections(db)
        preface,count=self.preface(db,no)
        qids=[q for _,qs in sections for q in qs]
        kinds=[k for name,k in COLUMNS.items() if name in self.req.fields]
        jobs=((q,k) for q in qids for k in kinds)
        needs_metadata=bool(self.req.fields & {"goals","tags","usage","source","rate","lecture_links","class_rates"})
        parts=[r"\input{handout.tex}",wm_tex(self.req.mark),r"\KJhead{"+esc(title)+"}",
               r"\begin{document}",r"\KJbody{%g}{%g}" % (self.req.font,self.req.font*2.2),
               r"\KJtitle{"+esc(title)+"}",*preface]
        step=0
        with closing(db.iter_exports(jobs)) as export:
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
                    progress(f"整理题目 {step}/{len(qids)}")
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
        parts.append(r"\typeout{KJEND}\end{document}")
        (self.root/"main.tex").write_text("\n".join(parts)+"\n",encoding="utf8")
        return len(qids)


def section(n,label):
    return r"\KJsection{%s}{%s}" % (NUMERALS[n-1] if n<=10 else str(n),esc(label))


def fast_pdf(directory,progress):
    """Convert disjoint ranges of a single XDV. Typeset only the folios separately."""
    aux=(directory/'main.aux').read_text('utf8',errors='replace')
    pages=int(re.search(r'\\KJtotal\s*\{(\d+)\}',aux)[1])
    driver=Path(shutil.which('xelatex')).with_name('xdvipdfmx.exe')
    workers=min(8,max(1,(os.cpu_count() or 2)//2),max(1,(pages+49)//50))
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
    folios=r"""\input{handout.tex}
\def\KJtotal{%d}
\AddToHook{shipout/foreground}{\color{black}\KJbody{10}{12}\KJfolio\special{pdf:code EMC}}
\begin{document}
\newcount\KJcount
\loop\null\newpage\advance\KJcount by 1\relax\ifnum\KJcount<%d\relax\repeat
\end{document}"""%(pages,pages)
    (directory/'folios.tex').write_text(folios,'utf8')
    def run(argv):
        result=subprocess.run(argv,cwd=directory,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
        if result.returncode:
            raise ExportError(result.stdout[-600:].decode('utf8','replace'))
    def convert(a):
        end=ends[a]-1
        run([driver,'-z','2','-s',(f'1-{warmup},' if a>1 else '')+f'{a}-{end}','-o',f'p{a}.pdf','main.xdv'])
    from concurrent.futures import as_completed
    progress(f'并行生成 PDF · {pages} 页 · {len(starts)} 组')
    with ThreadPoolExecutor(max_workers=workers+1) as pool:
        numbers=pool.submit(run,[shutil.which('xelatex'),'--disable-installer','--disable-write18','-interaction=nonstopmode','-halt-on-error','folios.tex'])
        for n,f in enumerate(as_completed([pool.submit(convert,a) for a in starts]),1):
            f.result()
            progress(f'生成 PDF · 已完成 {n}/{len(starts)} 组')
        numbers.result()
    progress('按原页序合并 PDF')
    with _render_lock,fitz.open() as merged,fitz.open(directory/'folios.pdf') as nums:
        if len(nums)!=pages:raise ExportError('页码数量异常')
        for a in starts:
            with fitz.open(directory/f'p{a}.pdf') as part:
                if len(part)!=ends[a]-a+(warmup if a>1 else 0):raise ExportError('分段页数异常')
                merged.insert_pdf(part,from_page=(warmup if a>1 else 0),links=False,annots=False)
        # Replaying the neutral prefix restores document-level PGF resources on every shard.
        for page in merged:
            stream=page.read_contents()
            if page.number+1 in starts and page.number and b" rg" in stream.partition(b"/KJBody BMC")[0]:
                raise ExportError("分段起始颜色异常")
            for name in set(re.findall(rb"/(pgf@(?:ca|CA)[0-9.]+)\s+gs",stream)):
                if merged.xref_get_key(page.xref,"Resources/ExtGState/"+name.decode())[0]=="null":
                    raise ExportError(f"第 {page.number+1} 页透明度资源未继承")
        merged.save(directory/'main.pdf')


def compile_tex(directory,progress=lambda x:None,*,fast=False):
    engine=shutil.which("xelatex")
    if not engine:
        raise ExportError("本机找不到 XeLaTeX")
    cmd=[engine,*(["--disable-installer","--disable-write18"] if "miktex" in str(engine).lower() else ["-no-shell-escape"]),"-interaction=nonstopmode",
         "-halt-on-error","-jobname=main","-file-line-error","main.tex"]
    source=(directory/"main.tex").read_text("utf8")
    markers=re.findall(r"\\typeout\{KJQ=(\d{6})\}",source)
    fast=False
    for i in range(1 if fast else 2):
        phase=f"XeLaTeX 第 {i+1}/2 遍 · "+("计算分页" if not i else "生成终稿")
        if fast:phase="XeLaTeX 单遍排版"
        progress(phase+" · 加载模板")
        args=cmd if i else cmd[:-1]+["-no-pdf",r"\def\KJdraft{1}\input{main.tex}"]
        if fast:args=cmd[:-1]+["-no-pdf",r"\def\KJfast{1}\input{main.tex}"]
        loglines=[]
        start=time.monotonic()
        with subprocess.Popen(args,cwd=directory,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as result:
            timeout=threading.Timer(900,result.kill)
            timeout.start()
            try:
                done=0
                for raw in result.stdout:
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
        try:fast_pdf(directory,progress)
        except InterruptedError:raise
        except Exception as exc:
            progress("并行转换不可用，切换常规编译 · "+str(exc)[:100])
            (directory/"folios.pdf").unlink(missing_ok=True)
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

def check_edges(doc, progress=lambda x:None):
    """Measure a disposable copy without the header and watermark. Preserve native PDF objects."""
    warnings=[]
    tag=b"/KJBody BMC q"
    def bounds(page):
        box=fitz.Rect()
        for kind,rect in page.get_bboxlog():
            if kind in ("fill-text","fill-image","fill-path","stroke-path"):
                box.include_rect(rect)
        return box
    with fitz.open(doc.name) as probe:
        for page in probe:
            n=page.number+1
            if n%25==1 or n==len(doc):
                progress(f"检查与适配纸张 · 第 {n}/{len(doc)} 页")
            data=page.read_contents()
            body,sep,_=data.partition(b"/KJForeground BMC")
            if not sep or tag not in body or len(page.get_contents())!=1:
                warnings.append(dict(code="EDGE",qid="",field="纸张边界",message=f"第 {n} 页无法分离水印，请检查"))
                continue
            xref=page.get_contents()[0]
            probe.update_stream(xref,body+b" Q",compress=False)
            box=bounds(page)
            w,h=page.rect.width,page.rect.height
            if box.is_empty or min(box.x0,box.y0,w-box.x1,h-box.y1)>=35:
                continue
            # Clipped tiles and PDF paths can have invisible extents beyond the sheet.
            # Only rasterize suspect pages for measurement, never replace vector output.
            if max(abs(v) for v in box)<2200:
                expanded=fitz.Rect(min(0,box.x0)-4,min(0,h-box.y1)-4,max(w,box.x1)+4,max(h,h-box.y0)+4)
                page.set_mediabox(expanded)
                pix=page.get_pixmap(colorspace=fitz.csGRAY,alpha=False)
                ink=Image.frombytes("L",(pix.width,pix.height),pix.samples).point(lambda v:255-v).getbbox()
                page.set_mediabox(fitz.Rect(0,0,w,h))
                if not ink:
                    continue
                visible=fitz.Rect(ink)+(expanded.x0,h-expanded.y1,expanded.x0,h-expanded.y1)
                if min(visible.x0,visible.y0,w-visible.x1,h-visible.y1)>=35:
                    continue
            # A4 XeTeX origin is one inch in from top left. Leave the running head fixed.
            scale=min(1,(w-76)/box.width,(h-102)/box.height)
            x=max(38,min(box.x0,w-38-box.width*scale))
            y=max(64,min(box.y0,h-38-box.height*scale))
            tx=x-72-scale*(box.x0-72)
            ty=72-y+scale*(box.y0-72)
            matrix=f"{scale:.8f} 0 0 {scale:.8f} {tx:.5f} {ty:.5f} cm"
            new=tag+b" "+matrix.encode()+b" "
            probe.update_stream(xref,body.replace(tag,new,1)+b" Q",compress=False)
            if not page.rect.contains(bounds(page)):
                warnings.append(dict(code="EDGE",qid="",field="纸张边界",message=f"第 {n} 页适配后仍有越界，请核对"))
                continue
            doc.update_stream(xref,data.replace(tag,new,1))
            warnings.append(dict(code="FIT",qid="",field="自动适配",page=n,matrix=matrix,
                                 message=f"第 {n} 页正文已调整到纸内，比例 {scale:.1%}，水印与页眉不变"))
    if any(i["code"]=="FIT" for i in warnings):
        doc.saveIncr()
    return warnings


def status(output_dir):
    """Read the completed task manifest. The caller owns queue and running states."""
    folder=Path(output_dir)
    for filename in ("result.json","error.json"):
        file=folder/filename
        if file.is_file():
            return json.loads(file.read_text("utf8"))
    return {"status":"pending"}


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
    with tempfile.TemporaryDirectory(prefix="typeset-",dir=out.parent) as temp:
        tmp=Path(temp)
        bundle=tmp/"bundle"
        bundle.mkdir()
        (bundle/"assets").mkdir()
        published=tmp/"result"
        published.mkdir()
        shutil.copyfile(HERE/"handout.tex",bundle/"handout.tex")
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
        job=Job(req,bundle)
        try:
            with _render_lock,session() as db:
                count=job.write(db,progress)
                batch=db.health()["run"]
            if not count:
                raise ExportError("没有题目可导出")
            if job.issues:
                progress("资料预检 · "+json.dumps(job.issues,ensure_ascii=False))
            pdf=published/"main.pdf"
            digest=hashlib.sha256()
            for f in sorted(bundle.rglob("*")):
                if f.is_file():
                    digest.update(f.relative_to(bundle).as_posix().encode()+b"\0"+hashlib.sha256(f.read_bytes()).digest())
            key=digest.digest()
            cached=_recent.get(key)
            hit=False
            if cached and cached[0].is_file():
                data=cached[0].read_bytes()
                if hashlib.sha256(data).digest()==cached[1]:
                    progress("复用相同源码及素材的 PDF")
                    pdf.write_bytes(data)
                    job.issues.extend(cached[2])
                    hit=True
            def package():
                with zipfile.ZipFile(published/"tex.zip","w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as zip_file:
                    for file in [bundle/"main.tex",bundle/"handout.tex",*sorted((bundle/"assets").iterdir())]:
                        zip_file.write(file,file.relative_to(bundle),compress_type=zipfile.ZIP_STORED if file.suffix in (".png",".pdf") else zipfile.ZIP_DEFLATED)
                    zip_file.write(HERE/"资源包编译说明.md","编译说明.md")
            with ThreadPoolExecutor(max_workers=1) as zipper:
                packed=zipper.submit(package)
                if not hit:
                    job.issues.extend(compile_tex(bundle,progress,fast=True))
                    (bundle/"main.pdf").replace(pdf)
                with _render_lock,fitz.open(pdf) as doc:
                    pages=len(doc)
                    if not hit:
                        job.issues.extend(check_edges(doc,progress))
                        if (bundle/"folios.pdf").exists():
                            progress("写入总页码")
                            with fitz.open(bundle/"folios.pdf") as nums:
                                for page in doc:
                                    page.show_pdf_page(page.rect,nums,page.number)
                            doc.saveIncr()
                    if pages==0:
                        raise ExportError("生成文档为空")
                    if req.png:
                        preview=published/"preview"
                        preview.mkdir()
                        for page in doc:
                            if on_demand and page.number:break
                            progress("渲染首页" if on_demand else f"渲染预览 {page.number+1}/{pages}")
                            page.get_pixmap(dpi=req.dpi,alpha=False).save(preview/f"{page.number+1:04d}.png")
                if not packed.done():progress("打包 TeX 资源")
                packed.result()
                fixes=[i for i in job.issues if i["code"]=="FIT"]
                if fixes:
                    with (bundle/"handout.tex").open("a",encoding="utf8") as f:
                        for i in fixes:
                            f.write("\n"+r"\expandafter\def\csname KJfit"+str(i["page"])+r"\endcsname{"+i["matrix"]+"}\n")
                    package()
            result=dict(on_demand=bool(on_demand and req.png),dpi=req.dpi,reused=hit,status="partial" if any(i["code"] not in ("LAYOUT","FIT","RECOVERED") for i in job.issues) else "ok",pages=pages,
                        seconds=round(time.perf_counter()-started,3),batch=batch,question_count=count,
                        files=dict(pdf="main.pdf",tex="tex.zip",preview="preview" if req.png else None),
                        issues=job.issues,materials=job.materials)
            (published/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
            pdfhash=hashlib.sha256(pdf.read_bytes()).digest()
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

