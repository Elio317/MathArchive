"""MathArchive 公共数据库内核 —— 结构定义模块（MA-002A）。

契约：
- 导入本模块零副作用：不建库、不删库、不访问任何项目路径、不读取任何数据。
- 初始化与填充分离：create_schema() 只执行结构 DDL；数据填充见 demo_seed.py。
- 结构来源：正式生成程序 db_build.py / db_classify.py / db_classify_v02.py 的 DDL
  静态只读提取（未执行原脚本），保留全部主键/外键/UNIQUE/NOT NULL/DEFAULT/索引/视图。
"""
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def schema_sql() -> str:
    """返回完整结构 DDL（每次调用现读，保证与 schema.sql 文件一致）。"""
    return _SCHEMA_PATH.read_text(encoding="utf-8")


class SchemaError(Exception):
    """结构初始化失败（非空库、调用方活动事务、DDL 出错等）。"""


def _split_sql(script: str) -> list[str]:
    """按完整语句切分 SQL 脚本（用 sqlite3.complete_statement，可处理触发器 BEGIN...END）。"""
    stmts: list[str] = []
    buf = ""
    for line in script.splitlines():
        if line.strip().startswith("--"):
            continue
        buf += line + "\n"
        if buf.strip() and sqlite3.complete_statement(buf):
            stmts.append(buf.strip())
            buf = ""
    if buf.strip():
        stmts.append(buf.strip())
    return stmts


def create_schema(conn: sqlite3.Connection, *, _ddl: str | None = None) -> None:
    """初始化空白数据库结构并提交（MA-002B-PATCH-02D 事务契约）。

    契约：
    1. 拒绝非空数据库：已存在任何用户对象（sqlite_master 中非 sqlite_% 项）→ SchemaError，
       原有记录保持不变；
    2. 拒绝活动事务：调用方已开启事务（conn.in_transaction）→ SchemaError，
       不提交调用方事务；
    3. 明确事务边界：整个 DDL 在单一事务中执行，成功后提交；
       DDL 中途出错 → 回滚，不留部分初始化结构。

    _ddl 仅供故障注入测试使用（默认取 schema.sql）。
    """
    # 1) 非空检查（只读，不开启事务）
    has_user_obj = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1"
    ).fetchone()
    if has_user_obj:
        raise SchemaError("数据库非空：拒绝初始化，原有对象保持不变")
    # 2) 活动事务检查
    if conn.in_transaction:
        raise SchemaError("检测到调用方活动事务：拒绝初始化，不提交调用方事务")

    ddl = schema_sql() if _ddl is None else _ddl
    try:
        conn.execute("BEGIN IMMEDIATE")
        for stmt in _split_sql(ddl):
            conn.execute(stmt)
        conn.execute(
            "INSERT INTO meta(key,value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


if __name__ == "__main__":
    c = sqlite3.connect(":memory:")
    create_schema(c)
    tables = c.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()[0]
    views = c.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='view'"
    ).fetchone()[0]
    indexes = c.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()[0]
    print(f"schema v{SCHEMA_VERSION}: tables={tables} views={views} indexes={indexes}")
