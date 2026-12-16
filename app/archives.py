"""按题号和版本号独立寻址的历史档案。"""
from html import escape as esc
from urllib.parse import urlencode

def catalog(c,p,page,paging,link):
    q=p.get('q','').strip()
    where=" where v.qid=? or v.qid in(select qid from text_source where kind=? and instr(text,?)>0)" if q else ""
    args=[q,'old',q] if q else []
    rows=c.execute('select v.qid,v.version_no,v.kind from question_version v'+where+' order by v.qid,v.version_no limit 26 offset ?',args+[(page-1)*25]).fetchall()
    out='<h1>历史档案</h1><form><input type=hidden name=view value=history><input name=q placeholder="历史题号或原文关键词" aria-label="历史检索" value="'+esc(q)+'"><button>检索</button></form>'
    for qid,v,k in rows[:25]:
        out+='<article>'+link(qid+' · '+k,view='compare',qid=qid,version=v)+'</article>'
    return out+(paging(p,page,len(rows)>25) if rows else '<p>没有匹配的历史版本。</p>')

def compare(c,p,link):
    from app import tex_block
    q=p.get('qid','');v=int(p.get('version','0'))
    row=c.execute('select kind,asset_id,note from question_version where qid=? and version_no=?',(q,v)).fetchone()
    if not row:return '<h1>未找到指定历史版本</h1>'+link('返回历史档案',view='history')
    asset_id=row[1]
    hist=c.execute("select rel_path from asset where asset_id=? and qid=? and kind='old_tex'",(asset_id,q)).fetchone()
    if not asset_id and row[0]=='old_2022':
        # 此版导入器把版本外键留空。仅对唯一的2022版本和唯一旧TeX作配对。
        matches=c.execute("select asset_id,rel_path from asset where qid=? and kind='old_tex'",(q,)).fetchall()
        versions=c.execute("select count(*) from question_version where qid=? and kind='old_2022'",(q,)).fetchone()[0]
        if versions==1 and len(matches)==1:
            asset_id=matches[0][0];hist=(matches[0][1],)
    out='<h1>'+esc(q)+' · 版本对照</h1><article><h2>历史档案 · '+esc(row[0])+'</h2>'
    if hist:
        # 实际文件是该版本的权威原文。索引文本仅供检索。
        from app import ORIG
        path=(ORIG/hist[0]).resolve()
        if path.is_relative_to(ORIG.resolve()) and path.is_file():
            raw=path.read_bytes()
            for enc in ('utf-8-sig','gb18030'):
                try:text=raw.decode(enc);break
                except UnicodeDecodeError:continue
            else:text='该文件编码尚未识别，请保存原件查看。'
            out+='<p><a download href="/asset?'+esc(urlencode({'id':asset_id}))+'">保存此版 TeX 原件</a></p>'
            out+=tex_block('历史 TeX 原文',text,'old',q,'&version='+str(v),note='编译版为行内公式渲染；完整文档请下载原件或查看对应 PDF。')
        else:out+='<p>索引指向的原件暂不可用。</p>'
    else:out+='<p>缺少该版本原件索引。</p>'
    current=c.execute("select text from text_source where qid=? and kind='tex'",(q,)).fetchone()
    if current is None:
        current=c.execute("select content from question where qid=?",(q,)).fetchone()
        label='现行题库摘要'
        return out+'</article><article><h2>'+label+'</h2><pre>'+esc(str(current[0] or '') if current else '未收录')+'</pre>'+link('打开现行题目',view='detail',qid=q)+'</article>'
    return out+'</article>'+tex_block('现行 TeX 原文',current[0] or '','tex',q)+link('打开现行题目',view='detail',qid=q)
