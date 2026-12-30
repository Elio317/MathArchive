"""Generate reproducible, scattered marks for A4, in physical PDF points."""
import math
import random
from functools import lru_cache

COUNT = 20
LAYOUTS = 19

@lru_cache(maxsize=32)
def scatter(seed, direction):
    # Precompute arrangements and reuse the same tilted TeX boxes across pages.
    rng = random.Random(seed + "|" + str(direction))
    angles = tuple(direction + rng.uniform(-8, 8) for _ in range(COUNT))
    axes = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in angles]
    layouts = []
    for _ in range(3*LAYOUTS):
        if len(layouts)==LAYOUTS:
            break
        points = []
        for c,s in axes:
            # Limit ink to 168 x 20 bp before rotation. Include clearance for glyphs.
            mx = 84*abs(c) + 10*abs(s) + 7
            my = 84*abs(s) + 10*abs(c) + 7
            best = -1
            for trial in range(320):
                if trial>=36 and best>=0:
                    break
                x = rng.uniform(mx,595.28-mx)
                y = -rng.uniform(my,841.89-my)
                quality = 1e6
                for a,b in points:
                    dx,dy = x-a,y-b
                    # In this stamp's axes the other box may be tilted by up to
                    # 16 degrees. Separate on at least one axis, then fill gaps.
                    u,v = abs(dx*c+dy*s), abs(dy*c-dx*s)
                    if u < 178 and v < 53:
                        quality = -1
                        break
                    quality = min(quality, u*u + 2.6*v*v)
                if quality > best:
                    best, place = quality,(x,y)
            if best < 0:
                # Rare tight fits. A fresh pattern is safer than overlapping ink.
                break
            points.append(place)
        if len(points)==COUNT:
            layouts.append(tuple(points))
    if not layouts:
        raise ValueError("无法排布水印，请调整角度")
    return angles, tuple(layouts)


def render(mark, escape):
    if not mark["enabled"] or not mark["text"] or not mark["opacity"]:
        return ""
    if mark["repeat"]:
        angles,layouts = scatter(mark["text"],mark["angle"])
    else:
        shift = {"center":0,"top":154,"bottom":-154}[mark["position"]]
        angles,layouts = [mark["angle"]], [[(297.64,-420.945+shift)]]
    setup = [r"\definecolor{KJwatermark}{HTML}{"+mark["color"][1:]+"}"]
    boxes = []
    for i,angle in enumerate(angles):
        box = r"\KJstamp"+chr(65+i)
        boxes.append(box)
        stamp = (r"\sbox{\KJstamp}{\color{KJwatermark}\fontsize{%gbp}{%gbp}\selectfont %s}" %
                 (mark["size"],mark["size"]+2,escape(mark["text"])))
        if mark["repeat"]:
            stamp += (r"\ifdim\wd\KJstamp>168bp\sbox{\KJstamp}{\resizebox{168bp}{!}{\usebox{\KJstamp}}}\fi"
                      r"\ifdim\dimexpr\ht\KJstamp+\dp\KJstamp\relax>20bp"
                      r"\sbox{\KJstamp}{\resizebox*{!}{20bp}{\usebox{\KJstamp}}}\fi")
        stamp += (r"\sbox{\KJstamp}{\tikz{\node[inner sep=0pt,rotate=%g,text opacity=%g]"
                  r"{\usebox{\KJstamp}};}}" % (angle,mark["opacity"]))
        setup.append(r"\newsavebox{"+box+r"}\AtBeginDocument{"+stamp.replace(r"\KJstamp",box)+"}")
    setup.append(r"\newcount\KJlayout")
    patterns = ["%\n".join(r"\put(%.2fbp,%.2fbp){\makebox(0,0){\usebox{%s}}}" % (x,y,box)
                            for (x,y),box in zip(points,boxes,strict=True)) for points in layouts]
    if len(patterns)>1:
        for i,pattern in enumerate(patterns):
            saved=r"\KJsheet"+chr(65+i)
            setup.append(r"\newsavebox{"+saved+r"}\AtBeginDocument{\sbox{"+saved+"}{"+pattern+"}}")
            patterns[i]=r"\usebox{"+saved+"}"
    n = len(patterns)
    setup.append(r"\AddToHook{shipout/foreground}{\ifdefined\KJdraft\else "
                 r"\KJlayout=\numexpr\value{page}-1\relax\divide\KJlayout by %d\relax"
                 r"\ifcase\numexpr\value{page}-1-\KJlayout*%d\relax" % (n,n)
                 + "\\or%\n".join(patterns)+r"\fi\fi}")
    return "\n".join(setup)
