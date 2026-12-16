# -*- coding: utf-8 -*-
"""失分判定共享语义（MA-004C/MA-004D 裁决：在线与离线统一 <0.9995 口径）。

三个层次：
- scores：原始小题得分顺序（原始证据，保留）；
- is_loss：任一小题得分率 <1 的底层记录标志（原始记录标志，保留）；
- 用户可见失分统计：任一有效小题得分率 <0.9995（学习档案、错题集及离线页面）。

SQL 等价条件（与 learning.py 保持一致）：
    WHERE is_loss = 1
    AND EXISTS (
        SELECT 1 FROM json_each(scores)
        WHERE CAST(value AS REAL) < 0.9995
    )

Python 与 SQL 对合法得分数组必须产生相同结果；损坏或非数值数据应明确报错，
不得通过强制转换误判为零分。
"""
from __future__ import annotations

import math

LOSS_THRESHOLD = 0.9995


def is_learning_loss(value: float) -> bool:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Non-finite score")
    return value < LOSS_THRESHOLD


def loss_item_indices(scores) -> list[int]:
    return [
        index
        for index, score in enumerate(scores, start=1)
        if is_learning_loss(score)
    ]
