import io, sys

def parse_range(s):
    ids = set()
    if not s:
        return ids
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            ids.update(range(int(a), int(b) + 1))
        else:
            ids.add(int(part))
    return ids

def colon(s):
    """把题号区间显示从 000001-000733 改为 000001:000733。"""
    import re
    return re.sub(r"(\d{6})-(\d{6})", r"\1:\2", s or "")


def colonize(obj):
    """递归转换 HTML 数据中的 range/exclusive 字段（不动名称、正文）。"""
    if isinstance(obj, dict):
        return {k: (colon(v) if k in ("range", "exclusive") and isinstance(v, str) else colonize(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [colonize(x) for x in obj]
    return obj


def fmt_range(ids):
    xs = sorted(ids)
    if not xs:
        return ""
    out, a, b = [], xs[0], xs[0]
    for x in xs[1:]:
        if x == b + 1:
            b = x
        else:
            out.append((a, b)); a = b = x
    out.append((a, b))
    return "; ".join(f"{a:06d}-{b:06d}" if a != b else f"{a:06d}" for a, b in out)

def semantic_parent(T, names):
    # 1) 类型后缀：指数函数 -> 函数；周期数列 -> 数列；无穷等比数列 -> 等比数列
    for L in range(len(T) - 1, 0, -1):
        suf = T[len(T) - L:]
        if suf in names and suf.endswith(("函数", "数列")):
            return suf
    # 2) 前缀概念：函数最值 -> 函数；三角函数的单调性 -> 三角函数
    for L in range(len(T) - 1, 0, -1):
        pre = T[:L]
        if pre in names:
            return pre
    return None

def build_tree(items):
    # items: [(name, cnt, rng)]
    info = {n: (c, r) for n, c, r in items}
    names = [n for n, _, _ in items]  # 保持输入顺序（层级总表已按逻辑排序）
    name_set = set(names)
    children = {}
    for n in names:
        children.setdefault(semantic_parent(n, name_set), []).append(n)

    def node(name):
        cnt, rng = info[name]
        kids = children.get(name, [])  # 保持输入顺序
        if not kids:
            return {"name": name, "count": cnt, "range": rng, "exclusive": rng, "children": []}
        union = set()
        for k in kids:
            union |= parse_range(info[k][1])
        excl = parse_range(rng) - union
        return {
            "name": name, "count": cnt, "range": rng,
            "exclusive": fmt_range(excl),
            "excl_count": len(excl),
            "children": [node(k) for k in kids],
        }

    roots = [n for n in names if semantic_parent(n, name_set) is None]
    return [node(r) for r in roots]


class TreeRenderer:
    """把树渲染成纯 CSS 可折叠的小卡片网格（多列），父卡片展开时子卡片独占一整行网格。"""
    def __init__(self, esc):
        self.esc = esc
        self.counter = 0
        self.rules = []

    def _id(self):
        self.counter += 1
        return "g" + str(self.counter)

    def leaf(self, nd):
        i = self._id()
        e = self.esc
        return (
            f'<div class="tcard"><input class="ltoggle" id="{i}" type="checkbox">'
            f'<label class="thead" for="{i}"><span class="name">{e(nd["name"])}</span>'
            f'<span class="cnt">{nd["count"]}</span><span class="arrow">▸</span></label>'
            f'<div class="tbody"><div class="rngline"><pre>{e(nd["range"])}</pre>'
            f'<button class="copybtn">复制题号</button></div></div></div>'
        )

    def parent(self, nd):
        i = self._id()
        e = self.esc
        kids = "".join(self.node(k) for k in nd["children"])
        n = nd.get("excl_count", 0)
        if len(nd["children"]) < 3:
            # 小父卡：像叶片一样原地展开，子卡嵌套在下方（不占整行）
            return (
                f'<div class="tcard"><input class="ltoggle" id="{i}" type="checkbox">'
                f'<label class="thead" for="{i}"><span class="name">{e(nd["name"])}</span>'
                f'<span class="cnt">{nd["count"]}</span><span class="arrow">▸</span></label>'
                f'<div class="tbody">'
                f'<div class="rngline"><span class="excl-label">子标签除外 · 独有 {n} 题</span>'
                f'<pre>{e(nd["exclusive"])}</pre><button class="copybtn">复制题号</button></div>'
                f'<div class="kids-inline">{kids}</div>'
                f'</div></div>'
            )
        self.rules.append(f"#{i}:checked ~ #k{i}{{display:grid;animation:drop .18s ease}}")
        return (
            f'<input class="pg" id="{i}" type="checkbox">'
            f'<label class="thead tcard parent" for="{i}"><span class="name">{e(nd["name"])}</span>'
            f'<span class="cnt">{nd["count"]}</span><span class="excl-badge">独有{n}</span>'
            f'<span class="arrow">▸</span></label>'
            f'<div class="kids" id="k{i}">'
            f'<div class="exclline"><span class="excl-label">子标签除外 · 独有 {n} 题</span>'
            f'<pre>{e(nd["exclusive"])}</pre><button class="copybtn">复制题号</button></div>'
            f'{kids}</div>'
        )

    def node(self, nd):
        return self.parent(nd) if nd.get("children") else self.leaf(nd)

    def render(self, tree):
        html = "".join(self.node(nd) for nd in tree)
        style = "<style>" + "".join(self.rules) + "</style>"
        return style + f'<div class="cards">{html}</div>'
