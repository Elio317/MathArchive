"""工程位置及素材路径（MathArchive 公开版）：全部来自公共配置内核。

保留旧模块的变量名与调用契约（ROOT/PATHS/EXTRA/DATA/DB/ORIG/cfgp/locate），
取值一律来自 kjenv 已验证的公共配置，禁止任何私有路径回退。
"""
from pathlib import Path
import os
import kjenv  # 配置内核入口（加载 matharchive.json 并注入验证后的环境）

APP = Path(__file__).resolve().parent
ROOT = kjenv.ROOT
PATHS = dict(kjenv.PATHS)
EXTRA = {}

DATA = PATHS['data']
DB = PATHS['facts']
ORIG = PATHS['materials']

# 旧名兼容：research_matrix 即公开版唯一 matrix 字段
PATHS['research_matrix'] = PATHS['matrix']


def locate(app_dir=None):
    """旧调用契约：返回 (ROOT, PATHS, EXTRA)。取值不变，来自配置内核。"""
    return ROOT, PATHS, EXTRA


def cfgp(name, default):
    """扩展配置项读取：EXTRA → KJ_* 环境变量（均为配置内核注入的验证值）→ 默认值。

    继承环境中的 KJ_*/MA_* 已被 kjenv 全部清除，这里读到的 KJ_* 只能来自
    公开版配置本身，不存在外部覆盖路径。
    """
    env = os.environ.get('KJ_' + name.upper())
    if env:
        return Path(env)
    v = EXTRA.get(name)
    if v:
        return Path(v)
    return Path(default)
