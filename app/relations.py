"""从事实库的来源区间生成可丢弃的查询索引（教学目标已数据库化，索引仅保留来源）。"""
import re,sqlite3,uuid
from pathlib import Path
from contextlib import closing
from app import APP,DATA,DB,connect
INDEX=APP.parent/'runtime/relations.sqlite'
def build():
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    tmp=INDEX.with_name(uuid.uuid4().hex+'.sqlite')
    try:
        with closing(sqlite3.connect(tmp)) as dst,closing(connect()) as src:
            src.execute('begin')
            dst.executescript('create table source(name text,qid text,primary key(name,qid)) without rowid;')
            ids=set(r[0] for r in src.execute('select qid from question'))
            for name,ranges in src.execute('select source,qid_range from raw_source_range'):
                for item in re.split('[;；,，]',ranges or ''):
                    if not item.strip():continue
                    m=re.fullmatch(r'\s*(\d+)(?:\s*[-~—]\s*(\d+))?\s*',item)
                    if not m:raise ValueError('来源区间格式无法识别')
                    a=int(m[1]);b=int(m[2] or m[1])
                    if not a<=b<=999999:raise ValueError('来源范围异常')
                    for i in range(a,b+1):
                        q = f'{i:06d}'
                        if q in ids: dst.execute('insert or ignore into source values(?,?)',(name,q))
            dst.commit()
        tmp.replace(INDEX)
    finally:tmp.unlink(missing_ok=True)
