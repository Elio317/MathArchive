"""MA-002B-PATCH-02A 配置加载内核（公共版唯一配置来源：matharchive.json）。

设计契约（ChatGPT MA-002B-PATCH-02）：
1. 路径字段显式列举（PATH_FIELDS），不按"值是不是字符串"推断用途；
2. PATH_DEFAULTS 只用于【生成配置模板】和【定义合法路径字段】，
   配置损坏时不做自动回退；
3. matrix 与 research_matrix 合并为唯一 matrix 字段，旧接口经兼容层读取；
4. demo 属于公开发行候选的安全边界（数据模式由适配器决定）；
5. 兼容映射（compat）只包含源码实证消费过的 KJ_* 变量，禁止推测；
6. 任何缺失/损坏/非法 → ConfigError，绝不回退私人路径；
7. 网络开关 true → 拒绝加载（当前公开版必须离线）；
8. 旧环境变量（KJ_*/MA_*）不能覆盖新配置：build_env 先剔除再注入。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .paths import ConfigPathError, check_path_syntax, resolve_internal_path

CONFIG_VERSION = 1

# —— 路径字段：公开版 matharchive.json 的全部合法路径键（唯一事实来源） ——
PATH_FIELDS: tuple[str, ...] = (
    "data", "facts", "records", "materials", "images", "publish",
    "gen_cat", "gen_chain", "log", "archive", "research_prog", "research",
    "matrix", "box", "grade", "research_input", "evidence", "sources",
    "repo", "stage", "asset_hash", "usage_dir", "backup_dir",
    "history_dir", "dingzheng_src", "paper_prog", "pdf_export",
    "math_script", "objectives",
)

# —— 路径默认模板：只用于 write_demo_config 生成模板，绝不用于回退 ——
PATH_DEFAULTS: dict[str, str] = {
    "data": "database/original",
    "facts": "database/facts.sqlite",
    "records": "database/learning_records.sqlite",
    "materials": "database/materials",
    "images": "assets/question_images",
    "publish": "build/html",
    "gen_cat": "src/generators/question_category",
    "gen_chain": "src/generators/database_chain",
    "log": "logs",
    "archive": "database/archive",
    "research_prog": "src/generators/research",
    "research": "research",
    "matrix": "research/matrix_data.csv",
    "box": "database/import",
    "grade": "database/import",
    "research_input": "research/input",
    "evidence": "evidence",
    "sources": "database/external_sources.json",
    "repo": "src",
    "stage": "build/staging",
    "asset_hash": "database/asset_index.json",
    "usage_dir": "database/usage",
    "backup_dir": "backups",
    "history_dir": "database/history",
    "dingzheng_src": "database/import/dingzheng.sqlite",
    "paper_prog": "src/generators/pdf",
    "pdf_export": "build/html/pdf_export.html",
    "math_script": "src/generators/question_category/pdf_gen/vendor/katex.min.js",
    "objectives": "database/import/question_objectives.csv",
}

# —— 品牌字段 ——
BRAND_DEFAULTS: dict[str, str] = {
    "title": "MathArchive",
    "name": "MathArchive",
    "watermark": "MathArchive 演示版",
}

# —— 兼容层：KJ_* 环境变量映射（仅源码实证消费过的，app 侧；生成程序侧待下一轮核实） ——
# 依据：grep 系统/app/*.py 中 os.environ.get("KJ_*") 实际消费点。
COMPAT_ENV: dict[str, str] = {
    "KJ_ROOT": "MA_ROOT",
    "KJ_FACTS": "MA_FACTS",
    "KJ_DZ": "MA_RECORDS",
    "KJ_ORIG": "MA_MATERIALS",
    "KJ_CAT": "MA_GEN_CAT",
    "KJ_CHAIN": "MA_GEN_CHAIN",
    "KJ_LOG": "MA_LOG",
    "KJ_ARCH": "MA_ARCHIVE",
    "KJ_RESEARCH": "MA_RESEARCH",
    "KJ_RESEARCH_PROG": "MA_RESEARCH_PROG",
    "KJ_MATRIX": "MA_MATRIX",
    "KJ_EVIDENCE": "MA_EVIDENCE",
    "KJ_SOURCES": "MA_SOURCES",
    "KJ_REPO": "MA_REPO",
    "KJ_STAGE": "MA_STAGE",
    "KJ_PUBLISH": "MA_PUBLISH",
    "KJ_PAGES": "MA_PUBLISH",
    "KJ_PROJECT": "MA_ROOT",
}

_JSON_DUP_ERR = object()


def _load_json_no_dups(text: str, source: str) -> dict:
    def hook(pairs):
        doc = {}
        for key, value in pairs:
            if key in doc:
                raise ConfigError(f"配置含重复键 {key!r}: {source}")
            doc[key] = value
        return doc
    return json.loads(text, object_pairs_hook=hook)


class ConfigError(ConfigPathError):
    """配置缺失/损坏/非法。"""


def _require_sections(doc: dict, source: str) -> tuple[dict, dict, dict, dict]:
    if not isinstance(doc, dict):
        raise ConfigError(f"配置根必须是对象: {source}")
    version = doc.get("version")
    if version != CONFIG_VERSION:
        raise ConfigError(f"配置结构版本不匹配（需要 {CONFIG_VERSION}，得到 {version!r}）: {source}")
    paths = doc.get("paths")
    branding = doc.get("branding")
    data = doc.get("data")
    network = doc.get("network")
    if not isinstance(paths, dict):
        raise ConfigError(f"缺少 paths 节: {source}")
    if not isinstance(branding, dict):
        raise ConfigError(f"缺少 branding 节: {source}")
    if not isinstance(data, dict):
        raise ConfigError(f"缺少 data 节: {source}")
    if not isinstance(network, dict):
        raise ConfigError(f"缺少 network 节: {source}")
    return paths, branding, data, network


def load_config(config_dir: Path) -> dict:
    """加载 matharchive.json。任何缺失/损坏/非法 → ConfigError，无回退。"""
    config_file = Path(config_dir) / "matharchive.json"
    if not config_file.is_file():
        raise ConfigError(f"缺少配置文件: {config_file}")
    text = config_file.read_text(encoding="utf-8")
    try:
        doc = _load_json_no_dups(text, str(config_file))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置 JSON 解析失败: {config_file}: {exc}") from exc
    paths, branding, data, network = _require_sections(doc, str(config_file))

    # —— 路径节校验：未知字段拒绝、缺失字段拒绝、逐个解析合法性 ——
    unknown = [k for k in paths if k not in PATH_FIELDS]
    if unknown:
        raise ConfigError(f"配置含未知路径字段 {unknown}: {config_file}")
    missing = [k for k in PATH_FIELDS if not paths.get(k)]
    if missing:
        raise ConfigError(f"配置缺少路径字段 {missing}: {config_file}")
    for key, value in paths.items():
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"路径字段 {key} 必须是非空字符串: {config_file}")
        # 结构级校验：绝对路径 / . .. 组件 / 保留设备名在加载期即拒绝
        try:
            check_path_syntax(value)
        except ConfigPathError as exc:
            raise ConfigError(f"路径字段 {key} 非法: {exc}") from exc

    # —— data 节：demo 必须为 bool ——
    demo = data.get("demo")
    if not isinstance(demo, bool):
        raise ConfigError(f"data.demo 必须是布尔值，得到 {demo!r}: {config_file}")

    # —— 网络节：公开版当前必须离线 ——
    enabled = network.get("enabled")
    if enabled not in (False, None):
        raise ConfigError(f"network.enabled 当前必须为 false（公开版离线），得到 {enabled!r}")

    # —— 品牌节 ——
    for key in ("title", "name", "watermark"):
        if not isinstance(branding.get(key), str) or not branding[key].strip():
            raise ConfigError(f"branding.{key} 必须是非空字符串: {config_file}")

    return doc


def validate_paths(project_root: Path, config: dict) -> dict[str, Path]:
    """把配置中的全部路径字段解析为项目内绝对路径（违规即 ConfigError）。"""
    paths = config["paths"]
    root = Path(project_root).resolve()
    resolved: dict[str, Path] = {}
    for key, value in paths.items():
        # resolve_internal_path 会拒绝绝对路径/../保留设备名/越界重解析点
        resolved[key] = resolve_internal_path(root, value)
    return resolved


def build_env(project_root: Path, config: dict, *, resolved: dict[str, Path] | None = None) -> dict:
    """构建子进程环境：先剔除继承的 KJ_*/MA_*，再注入经校验的新配置。

    兼容变量 KJ_* 由公开版配置重新生成，不从私人版继承；MA_* 同理。
    """
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("KJ_") or k.startswith("MA_"))}
    root = Path(project_root).resolve()
    env["MA_ROOT"] = str(root)
    rp = resolved if resolved is not None else validate_paths(root, config)
    for key, path in rp.items():
        env[f"MA_{key.upper()}"] = str(path)
    for kj, ma in COMPAT_ENV.items():
        if ma in env:
            env[kj] = env[ma]
    return env


def write_demo_config(target_dir: Path, *, overwrite: bool = False) -> Path:
    """生成 matharchive.json 模板（隔离目录，不覆盖已有配置）。

    PATH_DEFAULTS 在这里的唯一用途：生成配置模板。
    """
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    out = target / "matharchive.json"
    if out.exists() and not overwrite:
        raise ConfigError(f"目标配置已存在，拒绝覆盖: {out}")
    doc = {
        "version": CONFIG_VERSION,
        "paths": dict(PATH_DEFAULTS),
        "branding": dict(BRAND_DEFAULTS),
        "data": {"source_adapter": "demo", "demo": True},
        "network": {"enabled": False},
        "compat": dict(COMPAT_ENV),
    }
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out
