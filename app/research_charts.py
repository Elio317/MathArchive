"""PIL + numpy 自绘图表工具（本机无 matplotlib）。

提供：画布/坐标轴/折线/散点/文字/误差棒、marching-squares 等值线、
高斯核密度（1D/2D）、均值置信椭圆。research_charts 的 PNG 与
research_matrix 的交互 HTML 共用等值线与 KDE 计算。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 公开版字体（OFL）：使用随仓库分发的 Noto Sans CJK；文件缺失时回退 PIL 内置字体。
_VENDOR_FONT = Path(__file__).resolve().parent / "src" / "vendor" / "fonts" / "NotoSansCJKsc-Regular.otf"

FONT_CANDIDATES = [
    str(_VENDOR_FONT),
]


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def new_canvas(w: int, h: int, bg=(255, 255, 255)) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (w, h), bg)
    return img, ImageDraw.Draw(img)


def scale_fn(dlo: float, dhi: float, plo: float, phi: float):
    def f(v: float) -> float:
        return plo + (float(v) - dlo) / (dhi - dlo) * (phi - plo)
    return f


class Axes:
    """简单坐标轴：矩形绘图区 + 刻度 + 网格。"""

    def __init__(self, draw: ImageDraw.ImageDraw, rect: tuple[float, float, float, float],
                 xlim: tuple[float, float], ylim: tuple[float, float],
                 xlabel: str = "", ylabel: str = "",
                 xticks: list[float] | None = None, yticks: list[float] | None = None,
                 tick_fmt="{:.0f}", tick_size: int = 13, label_size: int = 16,
                 grid: bool = True, title: str = "", title_size: int = 18):
        self.draw = draw
        self.x0, self.y0, self.x1, self.y1 = rect
        self.xlim, self.ylim = xlim, ylim
        self.sx = scale_fn(xlim[0], xlim[1], self.x0, self.x1)
        self.sy = scale_fn(ylim[1], ylim[0], self.y0, self.y1)
        self.tick_font = load_font(tick_size)
        self.label_font = load_font(label_size)
        self.title_font = load_font(title_size)
        self.line_color = (40, 40, 40)
        self.grid_color = (225, 225, 225)
        self.draw.rectangle([self.x0, self.y0, self.x1, self.y1], outline=self.line_color, width=1)
        xt = np.linspace(xlim[0], xlim[1], 6) if xticks is None else xticks
        yt = np.linspace(ylim[0], ylim[1], 6) if yticks is None else yticks
        for v in xt:
            px = self.sx(v)
            self.draw.line([px, self.y1, px, self.y1 + 4], fill=self.line_color)
            t = tick_fmt.format(v)
            bb = self.draw.textbbox((0, 0), t, font=self.tick_font)
            self.draw.text((px - (bb[2] - bb[0]) / 2, self.y1 + 6), t,
                           fill=self.line_color, font=self.tick_font)
            if grid:
                self.draw.line([px, self.y0, px, self.y1], fill=self.grid_color)
        for v in yt:
            py = self.sy(v)
            self.draw.line([self.x0 - 4, py, self.x0, py], fill=self.line_color)
            t = tick_fmt.format(v)
            bb = self.draw.textbbox((0, 0), t, font=self.tick_font)
            self.draw.text((self.x0 - 8 - (bb[2] - bb[0]), py - (bb[3] - bb[1]) / 2), t,
                           fill=self.line_color, font=self.tick_font)
            if grid:
                self.draw.line([self.x0, py, self.x1, py], fill=self.grid_color)
        if xlabel:
            self.draw.text(((self.x0 + self.x1) / 2, self.y1 + 30), xlabel,
                           fill=self.line_color, font=self.label_font, anchor="mm")
        if ylabel:
            self.draw.text((self.x0 - 44, (self.y0 + self.y1) / 2), ylabel,
                           fill=self.line_color, font=self.label_font, anchor="mm")
        if title:
            self.draw.text(((self.x0 + self.x1) / 2, self.y0 - 26), title,
                           fill=self.line_color, font=self.title_font, anchor="mm")

    def scatter(self, x, y, color=(31, 119, 180), r: float = 2.5, alpha: int = 200):
        for xi, yi in zip(x, y):
            px, py = self.sx(float(xi)), self.sy(float(yi))
            self.draw.ellipse([px - r, py - r, px + r, py + r], fill=color + (alpha,))

    def polyline(self, x, y, color=(220, 50, 50), width: int = 2):
        pts = [(self.sx(float(xi)), self.sy(float(yi))) for xi, yi in zip(x, y)]
        if len(pts) >= 2:
            self.draw.line(pts, fill=color, width=width)

    def errorbar(self, x, y, err, color=(100, 100, 100), width: int = 2):
        for xi, yi, ei in zip(x, y, err):
            px, py = self.sx(float(xi)), self.sy(float(yi))
            ph = self.sy(float(yi) + float(ei))
            pl = self.sy(float(yi) - float(ei))
            self.draw.line([px, pl, px, ph], fill=color, width=width)
            self.draw.line([px - 3, pl, px + 3, pl], fill=color, width=width)
            self.draw.line([px - 3, ph, px + 3, ph], fill=color, width=width)
            self.draw.ellipse([px - 3, py - 3, px + 3, py + 3], fill=color)

    def hline(self, y, color=(150, 150, 150), width: int = 1):
        py = self.sy(float(y))
        self.draw.line([self.x0, py, self.x1, py], fill=color, width=width)

    def text(self, x, y, s, color=(40, 40, 40), font=None, anchor="la", offset=(0, 0)):
        font = font or self.label_font
        self.draw.text((self.sx(float(x)) + offset[0], self.sy(float(y)) + offset[1]), s,
                       fill=color, font=font, anchor=anchor)


def gaussian_kernel_1d(x: np.ndarray, grid: np.ndarray, bw: float) -> np.ndarray:
    """一维高斯核密度（朴素实现，规模小）。"""
    d = (grid[:, None] - x[None, :]) / bw
    return np.exp(-0.5 * d ** 2).sum(axis=1) / (len(x) * bw * np.sqrt(2.0 * np.pi))


def gaussian_kernel_2d(x: np.ndarray, y: np.ndarray, gx: np.ndarray, gy: np.ndarray,
                       bw: float) -> np.ndarray:
    """二维高斯核密度 → (len(gy), len(gx))。"""
    z = np.zeros((len(gy), len(gx)))
    for xi, yi in zip(x, y):
        z += np.exp(-0.5 * (((gx - xi) / bw) ** 2)[None, :]
                    - 0.5 * (((gy - yi) / bw) ** 2)[:, None])
    return z / (len(x) * bw * bw * 2.0 * np.pi)


def contour_lines(z: np.ndarray, gx: np.ndarray, gy: np.ndarray,
                  level: float) -> list[list[tuple[float, float]]]:
    """marching squares：返回 level 等值线的折线列表（数据坐标）。"""
    ny, nx = z.shape
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []

    def interp(p1: tuple[int, int], p2: tuple[int, int]):
        z1, z2 = z[p1], z[p2]
        t = (level - z1) / (z2 - z1) if z2 != z1 else 0.5
        return (gx[p1[1]] + t * (gx[p2[1]] - gx[p1[1]]),
                gy[p1[0]] + t * (gy[p2[0]] - gy[p1[0]]))

    for i in range(ny - 1):
        for j in range(nx - 1):
            tl = z[i, j] >= level
            tr = z[i, j + 1] >= level
            br = z[i + 1, j + 1] >= level
            bl = z[i + 1, j] >= level
            case = (tl << 3) | (tr << 2) | (br << 1) | bl
            if case in (0, 15):
                continue
            top = (i, j), (i, j + 1)
            right = (i, j + 1), (i + 1, j + 1)
            bottom = (i + 1, j), (i + 1, j + 1)
            left = (i, j), (i + 1, j)
            if case in (1, 14):
                segments.append((interp(*left), interp(*bottom)))
            elif case in (2, 13):
                segments.append((interp(*bottom), interp(*right)))
            elif case in (3, 12):
                segments.append((interp(*left), interp(*right)))
            elif case in (4, 11):
                segments.append((interp(*top), interp(*right)))
            elif case in (6, 9):
                segments.append((interp(*top), interp(*bottom)))
            elif case in (7, 8):
                segments.append((interp(*top), interp(*left)))
            elif case == 5:
                segments.append((interp(*left), interp(*top)))
                segments.append((interp(*bottom), interp(*right)))
            elif case == 10:
                segments.append((interp(*left), interp(*bottom)))
                segments.append((interp(*top), interp(*right)))
    # 拼接线段为折线
    polylines: list[list[tuple[float, float]]] = []
    used = [False] * len(segments)
    for i, seg in enumerate(segments):
        if used[i]:
            continue
        used[i] = True
        line = [seg[0], seg[1]]
        extended = True
        while extended:
            extended = False
            for j, s2 in enumerate(segments):
                if used[j]:
                    continue
                if s2[0] == line[-1]:
                    line.append(s2[1])
                    used[j] = True
                    extended = True
                elif s2[1] == line[-1]:
                    line.append(s2[0])
                    used[j] = True
                    extended = True
                elif s2[1] == line[0]:
                    line.insert(0, s2[0])
                    used[j] = True
                    extended = True
                elif s2[0] == line[0]:
                    line.insert(0, s2[1])
                    used[j] = True
                    extended = True
        polylines.append(line)
    return polylines


def confidence_ellipse(center: tuple[float, float], cov: np.ndarray,
                       radius: float = 5.991, n_pts: int = 200) -> list[tuple[float, float]]:
    """均值置信椭圆：r² = (x−μ)' Σ⁻¹ (x−μ) ≤ radius（Σ=协方差矩阵，可为 cov/n）。"""
    w, v = np.linalg.eigh(cov)
    w = np.clip(w, 1e-30, None)
    t = np.linspace(0.0, 2.0 * np.pi, n_pts)
    pts = center + np.sqrt(radius) * (v @ np.diag(np.sqrt(w)) @ np.vstack([np.cos(t), np.sin(t)])).T
    return [(float(p[0]), float(p[1])) for p in pts]


def save_png(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG", optimize=False)
