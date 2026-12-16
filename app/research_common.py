"""MA-004C 公共常量与工具（公开版统计研究中心模块）。

路径约定（MA-004C 公共路径）：
- 研究数据：app/研究数据/ —— 全部模拟研究数据（CSV + research.sqlite），
  与研究题库（app/database/）完全隔离，绝不写入 facts.sqlite。
- 研究成果：app/研究成果/ —— 重算版本/<yyyyMMdd_HHmmss_8位hex>/ 版本化输出，
  现行版本.json 指针 + .staging 暂存区。

本模块不导入 kjenv / locations，独立可用；research.py（页面）另行组合。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

APP = Path(__file__).resolve().parent
RESEARCH_DATA = APP / "研究数据"
RESEARCH_OUT = APP / "研究成果"
VERSIONS = RESEARCH_OUT / "重算版本"
STAGING = RESEARCH_OUT / ".staging"
CURRENT_PTR = RESEARCH_OUT / "现行版本.json"

CONFIG_FILE = APP / "research_config.json"

# 页面固定免责声明（原文，MA-004C-06 要求固定显示）
DISCLAIMER = ("本研究中心使用独立生成的模拟教育数据。所有人员、记录及成绩均为虚构。"
              "残差和相关分析仅用于展示统计方法，不代表任何真实教育群体，"
              "也不能据此判定个人作弊或推断因果关系。")

# 指标定义（页面必须公开，MA-004C-02）
INDICATOR_DEFS = [
    ("E", "加权考试正确率：Σ(得分×类别权重) ÷ Σ(满分×类别权重)，权重取自 research_config.json 的“考试类别及权重”。"),
    ("N", "已记录作业正确率：已记录作业正确小题数 ÷ 已记录作业小题数（已记录 = 实交且判分的小题）。"),
    ("作业提交率", "已记录作业小题数 ÷ 应交小题数。注意：提交率 ≠ 原研究的“提交稳定度”，两者口径不同。"),
    ("作业失分率", "已记录作业中的错误比例 = 1 − N。"),
    ("作业缺交率", "未记录作业小题数 ÷ 应交小题数 = 1 − 提交率。"),
    ("残差", "预测考试正确率 − 实际考试正确率（预测值来自线性残差模型）。"),
    ("残差百分位", "残差在有效研究样本中的相对位置（0–100，越大越靠前；并列按所记录方法处理）。"),
]

# 回归输出必须携带的说明（MA-004C-04）
REGRESSION_NOTE = "回归结果为关联估计，不是因果效应。"
CLUSTER_WARNING = "聚类数过少、推断可靠性有限"
ELLIPSE_LABEL = "近似均值置信区域（χ²=5.991 椭圆），不代表 95% 个体保证"
KDE_LABEL = "KDE 密度等值线为平滑密度分布示意，不是预测个人升学结果的确定性分类边界"


def load_config(path: Path | str | None = None) -> dict:
    p = Path(path) if path is not None else CONFIG_FILE
    return json.loads(p.read_text(encoding="utf-8"))


def canonical_config(config: dict) -> str:
    return json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fmt(x: float, digits: int = 6) -> str:
    """固定小数位格式化（确定性输出；研究结果 JSON 统一走此函数）。"""
    if x is None:
        return ""
    return f"{float(x):.{digits}f}"


def json_dumps(obj) -> str:
    """确定性 JSON（排序键、确保非 ASCII 直写）。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)


def json_bytes(obj) -> bytes:
    return (json_dumps(obj) + "\n").encode("utf-8")


def safe_embed_json(obj) -> str:
    """把 JSON 注入 HTML <script> 前做安全转义（MA-004C-06：不得让数据逃逸脚本上下文）。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
