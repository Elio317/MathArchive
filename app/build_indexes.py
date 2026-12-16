"""从 SQLite 生成标签、来源、讲义三个独立页面，使用原有模板及本地导出素材。"""
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from uuid import uuid4
import csv
import hashlib
import json
import runpy
import shutil
import sqlite3
import sys
import tempfile

from locations import APP,DB,PATHS

TABLES = {
    "题库明细_全量.csv": ("id,来源,原卷题号,前序,内容,origin原文",
        "select qid,source,orig_no,prefix,content,origin_text from question order by raw_row"),
    "标签字典_层级总表.csv": ("层级,标签,题数,题号范围",
        "select level,tag,cnt,qid_range from raw_tag_level order by row_no"),
    "来源题号范围.csv": ("来源,题目数量,题号范围,段数,题号标注",
        "select source,cnt,qid_range,segs,note from raw_source_range order by row_no"),
    "题目讲义总表.csv": ("题号,讲义编号,类别,名称,板块,位置",
        "select i.qid,i.lecture_id,i.category,l.name,i.block,i.pos from lecture_item i join lecture l using(lecture_id) order by i.row_no")
}

def generate(parent):
    source = Path(PATHS["math_script"]).parents[2] / "复现说明"
    parent.mkdir(exist_ok=True,parents=True)
    version = datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+uuid4().hex[:8]
    with tempfile.TemporaryDirectory(dir=parent) as tmp, closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)) as c:
        folder = Path(tmp)
        data = folder/"数据"
        scripts = data/"生成程序"
        scripts.mkdir(parents=True)
        c.execute("begin")
        hashes = {}
        for name,(header,sql) in TABLES.items():
            path=data/name
            with path.open("w",encoding="utf-8-sig",newline="") as stream:
                writer=csv.writer(stream)
                writer.writerow(header.split(","))
                writer.writerows(c.execute(sql))
            with path.open("rb") as stream:hashes[name]=hashlib.file_digest(stream,"sha256").hexdigest()
        # 保留人工分类和原始标签空值、占位符的区别。
        for name in ("暂无标签_题号列表.txt","无标签_题号列表.txt","人工分类/矩阵及行列式_题号列表.txt"):
            original = source.parent/name
            target = data/name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(original,target)
            with target.open("rb") as stream:hashes[name]=hashlib.file_digest(stream,"sha256").hexdigest()
        # 公用模板从原位置读取字体、脚本和 PDF 素材，发布目标单独设在暂存目录。
        sys.path.insert(0,str(source))
        import offline_pages as pages
        pages.PAGES = folder/"离线页面"
        pages.PAGES.mkdir()
        pages.export_runtime = lru_cache(maxsize=1)(pages.export_runtime)
        old_publish=pages.publish
        def publish(path,html):
            if path.parent!=pages.PAGES or html.count("</body>") < 1:
                raise ValueError("离线页面目标或模板异常")
            stamp=f'<footer>数据发布版本 {version} · 生成时间 {created}</footer>'
            pre,post=html.rsplit("</body>",1)
            old_publish(path,pre+stamp+"</body>"+post)
        pages.publish=publish
        created=datetime.now().astimezone().isoformat(timespec="seconds")
        for name in ("build_html.py","build_source_html.py","build_lecture_html.py"):
            path=scripts/name
            shutil.copyfile(source/name,path)
            runpy.run_path(str(path),run_name="__main__")
        outputs={}
        for key in ("tag","source","lecture"):
            path=pages.PAGES/pages.NAMES[key]
            with path.open("rb") as stream:outputs[path.name]=hashlib.file_digest(stream,"sha256").hexdigest()
        (pages.PAGES/"版本.json").write_text(json.dumps(dict(version=version,created=created,inputs=hashes,outputs=outputs),ensure_ascii=False,indent=2),encoding="utf8")
        pages.PAGES.rename(parent/version)
        print(parent/version)

if __name__=="__main__":
    generate(APP.parent/"离线构建版本")
