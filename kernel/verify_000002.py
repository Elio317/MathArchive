# -*- coding: utf-8 -*-
"""000002 两个斜率根代回验证（确定性程序，MA-003E-IMPLEMENT §1.1 要求）。

椭圆 x^2/4 + y^2/3 = 1，过左焦点 F1(-1,0) 斜率为 k 的直线交椭圆于 A,B。
弦中点横坐标 = -1/2 ⟹ k = ±√3/2。本脚本把每个根代回韦达公式验证。
"""
import math

def mid_x(k: float) -> float:
    """直线 y=k(x+1) 与椭圆交点的两横坐标之和的一半。"""
    # (3+4k²)x² + 8k²x + (4k²-12) = 0 → x1+x2 = -8k²/(3+4k²)
    s = -8.0 * k * k / (3.0 + 4.0 * k * k)
    return s / 2.0

target = -0.5
roots = [math.sqrt(3) / 2, -math.sqrt(3) / 2]
ok = True
for k in roots:
    mx = mid_x(k)
    err = abs(mx - target)
    print(f"k = {k:+.12f}   中点横坐标 = {mx:.12f}   目标 = {target}   误差 = {err:.2e}")
    ok = ok and err < 1e-12
# 排除 k=0（中点横坐标 0 ≠ -1/2）
print(f"k=0: 中点横坐标 = {mid_x(0.0):.6f} ≠ 目标，排除。")
print("VERIFY-000002:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
