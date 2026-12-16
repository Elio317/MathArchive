"""MA-004C-07 研究版本管理（安全激活）。

流程：暂存构建（研究成果/.staging/<version>）→ 逐条核验 output sha256
（与 版本.json.outputs 一致）→ 原子更新 现行版本.json 指针 → 移入
研究成果/重算版本/<version>/。任何一步失败：清空暂存、抛
ResearchPublishError、指针保持指向上一有效版本（FI-08）。
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from research_common import (CURRENT_PTR, RESEARCH_OUT, STAGING, VERSIONS,
                             fmt, json_bytes, json_dumps, load_config, sha256_file)


class ResearchPublishError(RuntimeError):
    """研究发布/激活失败（上一有效版本保持不变）。"""


def version_name(seed: int, results_bytes: bytes, ts: str) -> str:
    """版本名 = <yyyyMMdd_HHmmss>_<sha256(研究结果.json)[:8]>。

    同种子同配置重算 → hex 相同（仅时间戳前缀不同）。
    """
    import hashlib
    return f"{ts}_{hashlib.sha256(results_bytes).hexdigest()[:8]}"


def write_manifest(path: Path, version: str, seed: int, outputs: dict[str, str]) -> bytes:
    """写 版本.json（version=目录名、outputs=相对路径→sha256），返回字节。"""
    data = {"version": version, "seed": int(seed), "outputs": outputs}
    b = json_bytes(data)
    path.write_bytes(b)
    return b


def read_manifest(path: Path) -> dict:
    import json
    return json.loads(path.read_text(encoding="utf-8"))


def verify(staging_dir: Path, manifest: dict) -> None:
    """逐条核验 output sha256；不符 → ResearchPublishError。"""
    for rel, expected in manifest["outputs"].items():
        f = staging_dir / rel
        if not f.exists():
            raise ResearchPublishError(f"核验失败：输出缺失 {rel}")
        actual = sha256_file(f)
        if actual != expected:
            raise ResearchPublishError(f"核验失败：{rel} sha256 不符（期望 {expected}，实际 {actual}）")


def atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def publish(files: dict[str, Path], seed: int, results_bytes: bytes, ts: str) -> dict:
    """files: 相对路径 → 已写入暂存目录的文件路径（调用方负责暂存）。"""
    cfg = load_config()
    ver = version_name(seed, results_bytes, ts)
    staging_dir = STAGING / ver
    staging_dir.mkdir(parents=True, exist_ok=True)
    try:
        # 1) 暂存构建：写入全部输出文件
        for rel, src in files.items():
            dst = staging_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
        # 2) 计算 sha 并写版本.json
        outputs = {rel: sha256_file(staging_dir / rel) for rel in files}
        manifest = {"version": ver, "seed": int(seed), "outputs": outputs}
        write_manifest(staging_dir / "版本.json", ver, seed, outputs)
        # 3) 核验（自检：重新读取清单，逐条比对）
        verify(staging_dir, read_manifest(staging_dir / "版本.json"))
        # 4) 移入重算版本目录
        final_dir = VERSIONS / ver
        if final_dir.exists():
            shutil.rmtree(final_dir)
        shutil.move(str(staging_dir), str(final_dir))
        # 5) 原子更新现行版本.json 指针
        ptr = {
            "现行版本": ver,
            "seed": int(seed),
            "outputs": outputs,
            "说明": "公开版演示配置；研究数据为独立生成的模拟数据。",
        }
        atomic_write(CURRENT_PTR, json_bytes(ptr))
        return {"版本": ver, "目录": str(final_dir), "outputs": outputs,
                "现行版本.json": str(CURRENT_PTR)}
    except Exception:
        # 失败：清空暂存；指针不动 → 上一有效版本完好（FI-08）
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise


def read_current_ptr(base: Path | None = None) -> dict | None:
    """读取现行版本指针；缺失/损坏返回 None（由调用方决定如何处理）。"""
    import json
    p = (base or RESEARCH_OUT) / "现行版本.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "现行版本" not in data:
            return None
        return data
    except (OSError, ValueError):
        return None
