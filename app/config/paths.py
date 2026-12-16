"""MA-002B-02 严格内部路径解析器（公开版配置内核）。

规则：
1. 内部路径只接受相对路径（不允许盘符、UNC、绝对路径）；
2. 不允许 .. 组件与保留设备名（NUL/CON/COM1-9/LPT1-9 等）；
3. 已存在的 junction/符号链接（重解析点）解析后不得越出项目根；
4. 用户主动选择的外部路径（导入文件、外部素材、备份盘）必须走
   authorize_external_path 授权接口，本模块不做任何隐式放行。

这只是应用层路径检查，不是操作系统沙箱；实际隔离运行测试仍需执行。
"""
from __future__ import annotations

import stat
from pathlib import Path, PureWindowsPath


class ConfigPathError(ValueError):
    """配置路径非法（越界、保留名、绝对路径等）。"""


_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_RESERVED_BASE = {"CON", "PRN", "AUX", "NUL", "CLOCK$"}


def _is_reserved(name: str) -> bool:
    base = name.split(".")[0].rstrip().upper()
    if base in _RESERVED_BASE:
        return True
    if len(base) == 4 and base[:3] in ("COM", "LPT") and base[3].isdigit():
        return True
    return False


def is_reparse_point(path: Path) -> bool:
    """junction/符号链接检测（不跟随链接）。"""
    info = path.lstat()
    attrs = getattr(info, "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & _REPARSE_FLAG)


def check_path_syntax(configured_path: str) -> None:
    """仅做结构检查（绝对路径 / . .. 组件 / 保留设备名），不依赖项目根。"""
    raw = configured_path.strip()
    if not raw:
        raise ConfigPathError("内部路径为空")
    pp = PureWindowsPath(raw)
    if pp.is_absolute() or pp.drive or pp.root:
        raise ConfigPathError(f"内部路径不允许绝对路径: {raw!r}")
    parts = pp.parts
    if not parts or any(p in ("..", ".") for p in parts):
        raise ConfigPathError(f"内部路径不允许 . 或 .. 组件: {raw!r}")
    for part in parts:
        if _is_reserved(part):
            raise ConfigPathError(f"内部路径含保留设备名: {part!r}")


def resolve_internal_path(
    root: Path,
    configured_path: str,
    *,
    must_exist: bool = False,
) -> Path:
    """解析公开版内部配置路径，任何违规直接抛 ConfigPathError。

    root 为项目根（绝对路径）。configured_path 必须为项目内相对路径。
    """
    root = root.resolve()
    raw = configured_path.strip()
    check_path_syntax(raw)
    parts = PureWindowsPath(raw).parts

    # 逐级检查已存在的重解析点：junction/符号链接解析后不得越出 root
    cur = root
    for part in parts:
        cur = cur / part
        if cur.exists() and is_reparse_point(cur):
            target = cur.resolve()
            if not target.is_relative_to(root):
                raise ConfigPathError(f"重解析点指向项目外: {cur} -> {target}")

    resolved = root.joinpath(*parts).resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise ConfigPathError(f"解析结果越出项目根: {resolved}")
    if must_exist and not resolved.exists():
        raise ConfigPathError(f"路径不存在: {resolved}")
    return resolved


def authorize_external_path(path: str, *, reason: str) -> Path:
    """外部路径授权接口（MA-002B 占位实现）：公开版默认拒绝。

    用户显式授权的路径以后由外部授权配置提供（profiles 或授权清单），
    未授权的一律 ConfigPathError，绝不隐式放行。
    """
    raise ConfigPathError(f"外部路径未授权（{reason}）: {path!r}")
