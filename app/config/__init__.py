"""公共配置内核（MA-002B）。

公开版所有模块的单一配置来源：paths（严格内部路径解析）与 loader（配置加载与
子进程环境构建）。公开版使用 MA_* 环境变量命名空间，绝不读取或继承 KJ_*。
"""
from .paths import ConfigPathError, resolve_internal_path, authorize_external_path, is_reparse_point
from .loader import ConfigError, load_config, build_env

__all__ = [
    "ConfigPathError", "ConfigError",
    "resolve_internal_path", "authorize_external_path", "is_reparse_point",
    "load_config", "build_env",
]
