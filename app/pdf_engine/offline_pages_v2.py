"""单文件网页的发布位置、内嵌资源与页面打包（TASK-002D 统一数据层变体）。

与冻结版差异：export_runtime() 不再读取资料/题库.js、解答NNN.js，改为：
- bank-data = 资料/bank_payload.json（事实库统一内容读取层 build_bank 的产出）
- bank-meta = 资料/bank_meta.json（数据版本、事实库哈希、目标/清单哈希）
- bridge 脚本设置 window.__KJBank / __KJBANK_META / KJAnswerIds
- 原版书块流机制、original-index、originals.js 保持冻结机制不变
其余公开 API 与冻结版完全一致（NAMES/PAGES/publish/publish_export/publish_card_page/integrated_views/form_style/layout_fields/form_template）。
"""
import base64
import hashlib
import gzip
import json
from pathlib import Path
import re

try:
    import fitz
except ImportError:
    fitz = None

DATA = Path(__file__).resolve().parents[1]
PROJECT = DATA.parent.parent
PAGES = PROJECT / "独立网页"
PAGES.mkdir(exist_ok=True)
PDF = DATA / "PDF导出"
NAMES = {
    "tag": "标签字典.html", "source": "来源索引.html", "lecture": "讲义索引.html",
    "objectives": "教学目标.html", "wrong": "学生错题.html", "pdf": "PDF导出.html",
}
START = "<!--EXPORT_RUNTIME_START-->"
END = "<!--EXPORT_RUNTIME_END-->"


def packed(value):
    return base64.b64encode(gzip.compress(value.encode("utf-8"), compresslevel=3, mtime=0)).decode("ascii")


def block(name, value):
    return f'<script id="{name}" type="application/octet-stream">{value}</script>'


def script(path):
    code = path.read_text("utf8")
    code = re.sub(r"(?im)^//# sourceMappingURL=.*$", "", code)
    return "<script>" + re.sub(r"</script", r"<\\/script", code, flags=re.I) + "\n</script>"


def export_runtime():
    assets = PDF / "资料"
    bank_text = (assets / "bank_payload.json").read_text("utf8").strip()
    meta_text = (assets / "bank_meta.json").read_text("utf8").strip()
    parts = [START, script(PDF / "vendor/pako_inflate.min.js"), script(PDF / "unpack.js"), script(PDF / "numbering.js"),
             script(PDF / "vendor/jspdf-4.2.0.umd.min.js"),
             block("bank-data", packed(bank_text)),
             block("bank-meta", packed(meta_text)),
             script(assets / "字体.js")]
    library = PROJECT / "项目资料/题目原文"
    originals = {}; resources = set(); recipes = {}; paths = {}
    for folder in ("原版PDF", "排版"):
        source = library / folder
        entries = json.loads((source / "索引.json").read_text("utf8"))
        paths.update({item[0]: source for item in entries.values()})
        originals.update(entries)
    source = library / "原版解答"
    supplements = json.loads((source / "索引.json").read_text("utf8"))
    paths.update({value[0]: source for fields in supplements.values() for value in fields.values()})
    for q, fields in json.loads((library / "排版/字段索引.json").read_text("utf8")).items():
        supplements.setdefault(q, {}).update(fields)
    if (library / "学案双基/handout-review.pdf").exists():
        paths["handout-review"] = library / "学案双基"
    for book, source in sorted(paths.items()):
        raw = (source / (book + ".pdf")).read_bytes()
        rest = bytearray(); cursor = 0; recipe = []
        for match in re.finditer(rb"(?<!end)stream\r?\n(.*?)\r?\nendstream", raw, re.S):
            start, end = match.span(1)
            if end - start < 4096:
                continue
            chunk = match[1]; key = hashlib.sha256(chunk).hexdigest()[:32]
            rest.extend(raw[cursor:start]); recipe.append([len(rest), key]); cursor = end
            if key not in resources:
                resources.add(key)
                parts.append(block("stream-" + key, base64.b64encode(chunk).decode("ascii")))
        rest.extend(raw[cursor:]); recipes[book] = recipe
        parts.append(block("original-" + book, base64.b64encode(gzip.compress(bytes(rest), compresslevel=3, mtime=0)).decode("ascii")))
    grouped = {}
    for q, fields in supplements.items():
        if "解答或提示" in fields:
            book, solution_pages = fields["解答或提示"]
            grouped.setdefault(book, []).append((q, solution_pages[0][0]))
    ai = {}
    for book, entries in grouped.items():
        if fitz is None:
            raise RuntimeError("需要 PyMuPDF（可选开发依赖）重建原版PDF页面；已发布产物不依赖它")
        with fitz.open(paths[book] / (book + ".pdf")) as doc:
            for q, first in entries:
                prefix = doc[first].get_text()[:200]
                if re.search(r"generated\s*by|AI\s*(?:生成|解答)", prefix, re.I):
                    ai[q] = 1
    bundle = {"aiSolutions": ai, "stems": originals, "answers": supplements, "recipes": recipes}
    parts.extend([block("original-index", packed(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")))),
                  script(PDF / "vendor/pdf-lib.min.js"), script(PDF / "originals.js")])
    parts.append('<script>window.__KJBank=JSON.parse(unpack(document.getElementById("bank-data").textContent));'
                 'window.__KJBANK_META=JSON.parse(unpack(document.getElementById("bank-meta").textContent));'
                 'window.KJAnswerIds=new Set();</script>')
    parts.extend([script(PDF / "pdf.js"), script(PDF / "export.js"), END])
    return "\n".join(parts)


def publish(path, text):
    temp = path.with_suffix(".building")
    temp.write_text(text, encoding="utf8", newline="\n")
    temp.replace(path)


def publish_export(name, shell):
    publish(PAGES / NAMES[name], shell.replace("<!--EXPORT_RUNTIME-->", export_runtime()))


def integrated_views():
    parts = [export_runtime()]
    for key, name in NAMES.items():
        page = (PAGES / name).read_text("utf8")
        if START in page:
            pre, rest = page.split(START, 1)
            _, post = rest.split(END, 1)
            page = pre + "<script>window.KJExport=parent.KJExport;window.unpack=parent.unpack;window.sectionNumber=parent.sectionNumber;</script>" + post
        parts.append(block("view-" + key, packed(page)))
    return "\n".join(parts)


def form_style():
    return "<style>" + (PDF / "form.css").read_text("utf8") + "</style>"


def layout_fields():
    return (PDF / "排版设置.html.in").read_text("utf8")


def form_template():
    return (PDF / "导出表单.html.in").read_text("utf8").replace("<!--LAYOUT_FIELDS-->", layout_fields())


def publish_card_page(key, shell):
    form = re.search(r"<form .*?</form>", form_template(), re.S).group()
    dialog = ('<dialog class="kj-dialog" id="cardExportDialog" aria-labelledby="cardExportTitle">'
              '<header><h2 id="cardExportTitle">导出设置</h2><button type="button">关闭</button></header>'
              + form + '</dialog><!--EXPORT_RUNTIME-->' + script(PDF / "form.js") + script(PDF / "card-export.js"))
    head = form_style() + script(PDF / "card-button.js")
    source = Path(__file__).parent
    head += "<style>" + (source / "index-layout.css").read_text("utf8") + "</style>" + script(source / "index-tools.js")
    if key == "objectives":
        head += script(PDF / "vendor/katex.min.js") + script(source / "objective-math.js")
    if key == "lecture":
        head += script(PDF / "numbering.js")
    publish_export(key, shell.replace("</head>", head + "</head>").replace("</body>", dialog + "</body>"))


if __name__ == "__main__":
    publish_export("pdf", form_template().replace("<!--FORM_STYLE-->", form_style()).replace("<!--FORM_SCRIPT-->", script(PDF / "form.js")))
