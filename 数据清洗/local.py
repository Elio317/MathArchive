"""Map raw local questions into the public clean schema without inventing links."""
import re

def sync_questions(raw,clean,ids):
    """Use caller-owned staging connections. The caller controls both commits."""
    for q in ids:
        if not re.fullmatch(r"[0-9]{6}",q):
            raise ValueError("无效题号")
        src=raw.execute("select content,origin from question where id=?",(q,)).fetchone()
        if not src or src[1]!="{}":
            raise ValueError("本地题干不存在或含需单独解析的来源")
        cur=clean.execute("""insert into question(qid,content,origin_raw,src_id,data_status)
          values(?,?,?,?,'local') on conflict(qid) do update set content=excluded.content,
          origin_raw=excluded.origin_raw where question.data_status='local'""",(q,*src,q))
        if cur.rowcount!=1:
            raise ValueError("禁止覆盖非本地题 "+q)
