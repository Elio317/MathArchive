"""MathArchive 公开版兼容入口（MA-002B-PATCH-02C）。

从确定性目录结构加载 matharchive.json（经公共配置内核），
清理继承的 KJ_*/MA_*，注入经校验的新配置；配置错误即终止。

本模块不再包含：
- os.environ.setdefault（外部环境覆盖）；
- 静默失败/回退到私人路径；
- 自行读取第二份配置文件。
"""
from pathlib import Path
import os
import sys

APP = Path(__file__).resolve().parent
PROJECT_ROOT = APP  # 公开版启动器与 app.py 同目录：项目根=应用目录（确定性结构）
_KERNEL = APP.parent / 'staging' / 'core_dev'
if str(_KERNEL) not in sys.path:
    sys.path.insert(0, str(_KERNEL))

from config.loader import ConfigError, build_env, load_config, validate_paths  # noqa: E402

try:
    _doc = load_config(PROJECT_ROOT)          # 缺失/损坏/非法 → ConfigError
    _rp = validate_paths(PROJECT_ROOT, _doc)  # 全部路径解析 + 越界校验
    _env = build_env(PROJECT_ROOT, _doc, resolved=_rp)
except ConfigError as _exc:
    raise SystemExit(f'MathArchive 配置加载失败：{_exc}') from None

# 五条铁律之 2/3：删除当前进程继承的 KJ_*/MA_*，写入验证后的新配置
for _k in [k for k in os.environ if k.startswith('KJ_') or k.startswith('MA_')]:
    del os.environ[_k]
os.environ.update(_env)

ROOT = PROJECT_ROOT.resolve()
PATHS = {k: v for k, v in _rp.items()}
