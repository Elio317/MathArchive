"""Bounded parallel material preparation using the same read-only query API."""
from pathlib import Path
import sys,json,subprocess
from concurrent.futures import ThreadPoolExecutor,as_completed

def prepare(job,db,entries,progress,workers):
    groups=[[] for _ in range(workers)]
    owners={}
    for index,(n,q) in enumerate(entries):
        # Repetitions retain their own number and position. Only one process writes
        # any given asset path, including repeats across sections.
        owner=owners.setdefault(q,len(owners)%workers)
        groups[owner].append((index,n,q))
    def run(group):
        payload=json.dumps([job.req.choice,db.token,group],ensure_ascii=False).encode('utf8')
        proc=subprocess.run([sys.executable,'-E','-s','-B','-X','utf8',__file__],
            cwd=job.root,input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=900)
        if proc.returncode:
            raise RuntimeError("素材准备失败 "+proc.stderr.decode('utf8','replace')[-220:])
        data=json.loads(proc.stdout)
        if isinstance(data,dict):raise ValueError(data['error'])
        if len(data)!=len(group):raise ValueError('组卷素材数量不一致')
        return group,data
    records=[None]*len(entries)
    done=0
    progress(f"并行整理题目 · {len(entries)} 题 · {min(len(owners),workers)} 组")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in as_completed([pool.submit(run,g) for g in groups if g]):
            group,data=f.result()
            for (index,n,q),(qid,parts,issues,materials) in zip(group,data,strict=True):
                if qid!=q:raise ValueError("题号与导出顺序不匹配")
                records[index]=parts,issues,materials
            done+=len(group)
            progress(f"整理题目 {done}/{len(entries)}")
    db.check()
    for parts,issues,materials in records:
        job.issues.extend(item for item in issues if item not in job.issues)
        job.materials.extend(materials)
        yield parts

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    from 讲义排版引擎.engine import Job,Request,session,stems
    choice,token,group=json.load(sys.stdin.buffer)
    job=Job(Request.parse(choice),Path.cwd())
    job.versions=stems.records()
    try:
        out=[]
        with session() as db:
            if json.loads(json.dumps(db.token))!=token:raise ValueError("正式数据已切换，请重新生成")
            for (_,n,q),parts in zip(group,job.bodies(db,[(n,q) for _,n,q in group]),strict=True):
                out.append((q,parts,job.issues,job.materials))
                job.issues,job.materials=[],[]
            db.check()
    except ValueError as exc:
        out={'error':str(exc)}
    sys.stdout.buffer.write(json.dumps(out,ensure_ascii=False).encode('utf8'))
