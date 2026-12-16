# -*- coding: utf-8 -*-
"""900002 两个斜率根代回验证（确定性程序，MA-003E-IMPLEMENT §1.1 要求）。"""
import math

def verify(k: float) -> tuple:
    """把斜率 k 代回面积公式，返回 (面积, 目标, 误差)。"""
    # 椭圆 x^2/4 + y^2 = 1；F=(-√3,0)；l: y=kx+1 → kx-y+1=0
    d = abs(1 - math.sqrt(3) * k) / math.sqrt(1 + k * k)          # F 到 l 距离
    ab = abs(8 * k / (1 + 4 * k * k)) * math.sqrt(1 + k * k)      # 弦长 |AB|
    s = 0.5 * d * ab
    target = 2 * math.sqrt(3) / 3
    return s, target, abs(s - target)

# 竖直直线 x=0：交椭圆于 (0,±1)，AB=2，F 到 x=0 距离 √3 → S=√3
vertical_s = math.sqrt(3)

roots = [(math.sqrt(3) + math.sqrt(5)) / 2, (math.sqrt(3) - math.sqrt(5)) / 2]
ok = True
for k in roots:
    s, t, err = verify(k)
    print(f"k = {k:+.12f}   S = {s:.12f}   目标 = {t:.12f}   误差 = {err:.2e}")
    ok = ok and err < 1e-9
print(f"竖直直线 x=0: S = {vertical_s:.12f} ≠ 目标（{2*math.sqrt(3)/3:.12f}），排除。")
print("VERIFY-900002:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
