"""Read-only published metrics. No student identifiers leave these functions."""
from collections import defaultdict,Counter
from datetime import datetime
from contextlib import closing
from pathlib import Path
import sqlite3,json,re
from .materials import ROOT,FILES,stamp,Updating

def class_rates(b,q):
    b._require(q)
    used={r['class_name'] for r in b._rows('select class_name from class_usage where question_id=?',(q,))}
    days=defaultdict(set)
    bad=set()
    for r in b._rows('select sid,date_norm,class_raw,parse_status from attempt_raw where qid=?',(q,)):
        k=r['sid'],r['date_norm']
        days[k].add(r['class_raw'])
        if r['parse_status']!='ok' or not all(k):bad.add(k)
    states={(r['sid'],r['date_norm']):r for r in b._rows('select sid,date_norm,day_state,is_conflict from qid_date_judge where qid=?',(q,))}
    counts=defaultdict(Counter)
    summary=Counter()
    for key in days.keys()|states.keys():
        names=days[key]
        valid={n for n in names if n and re.fullmatch(r'\d{4}届高[一二三]\d+班',n)}
        row=states.get(key)
        conflict=row and row['is_conflict']
        eligible=row and not conflict and key not in bad and row['day_state'] in ('full','wrong','part','partial')
        ambiguous=len(names)>1
        exclusive=len(valid)==len(names)==1
        summary['days']+=1
        if ambiguous:summary['multiple']+=1
        if not valid or valid!=names:summary['unknown']+=1
        if conflict:summary['conflicts']+=1
        elif not eligible:summary['invalid']+=1
        else:
            summary['n']+=1
            summary['full']+=int(row['day_state']=='full')
            if exclusive:summary['single']+=1
        for name in valid:
            c=counts[name]
            if conflict:c['conflicts']+=1
            elif not eligible:c['invalid']+=1
            else:
                full=int(row['day_state']=='full')
                c['n']+=1;c['full']+=full
                if exclusive:c['single_n']+=1;c['single_full']+=full
                else:c['shared']+=1
    items=[]
    for name in sorted(used|counts.keys()):
        c=counts[name]
        item={k:c[k] for k in ('n','full','single_n','single_full','shared','conflicts','invalid')}
        for prefix in ('','single_'):
            n=c[prefix+'n']
            item[prefix+'rate']=c[prefix+'full']/n if n else None
        items.append(dict(item,name=name,used=name in used))
    return dict(qid=q,items=items,summary={k:summary[k] for k in ('days','multiple','unknown','conflicts','invalid','n','full','single')})

from functools import lru_cache

@lru_cache(maxsize=2)
def raw_totals(raw,version,wal):
    with closing(sqlite3.connect(raw.as_uri()+'?mode=ro',uri=True)) as src:
        src.execute('pragma query_only=on')
        src.execute('begin')
        return {k:src.execute('select count(*) from '+k).fetchone()[0] for k in ('question','lecture_raw','goal_question','question_tag','class_question','correction_raw')}

def dashboard(b):
    now=lambda t:datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')
    raw=ROOT/'题库.sqlite'
    files=[]
    for f in (raw,*FILES):
        if f.suffix!='.sqlite':continue
        st=stamp(f)
        files.append([f.name,round(st[1]/1048576,2),now(st[2]/1e9)] if st else [f.name,None,None])
    version=lambda:(stamp(raw),stamp(Path(str(raw)+'-wal')))
    old=version()
    raw_counts=raw_totals(raw,*old)
    if old!=version():raise Updating('原始库发生更新，请刷新')
    counts={t:b._one('select count(*) n from '+t)['n'] for t in ('question','tag','tag_question_direct','lecture','lecture_item','lecture_occurrence','teaching_goal','goal_question_direct','class','class_usage','student','student_class_observation','question_source','试卷目录','来源系列')}
    stat=b._one('''select sum(raw_count) raw,sum(sub_count_raw) subs,sum(version_count) versions,
        sum(distinct_sid_date) days,sum(day_conflict) conflicts,sum(raw_count>0) covered,
        sum(day_conflict>0) conflict_questions,sum(distinct_sid_date-day_conflict between 1 and 3) tiny
        from question_stat''')
    stat={k:v or 0 for k,v in stat.items()}
    codes=b._rows('select kind,count(*) n from teaching_goal group by kind')
    cats=b._rows('select lecture_cat category,count(*) n from lecture group by lecture_cat order by n desc')
    cohorts=b._rows('''select c.grad_year year,count(distinct c.class_name) classes,count(distinct u.question_id) questions,
        count(u.question_id) links from class c left join class_usage u on u.class_name=c.class_name
        group by c.grad_year order by 1''')
    images=None
    if b._images is not None:
        images=list(b._images.execute("select count(distinct qid),sum(decodable=0),sum(is_blank=1) from image where source='new'").fetchone())
    materials=[]
    if b._src:
        tx,ix,_=b._src
        for kind in ('备注','答案','解答','提示'):
            a={r[0] for r in tx.execute('select distinct 题号 from 现行补充内容 where 类别=?',(kind,))}
            p={r[0] for r in ix.execute('select distinct qid from 已核验 where selected=1 and kind=?',(kind,))}
            materials.append([kind,len(a),len(p),len(a&p),len(a|p)])
    sync=ROOT/'讲义排版引擎/题图版本'
    progress=None
    if (sync/'记录.jsonl').exists():
        latest={}
        for line in (sync/'记录.jsonl').read_text('utf8').splitlines():
            try:r=json.loads(line)
            except ValueError:continue
            latest[r['qid']]=bool(r.get('new'))
        progress=[sum(1 for _ in (sync/'老图备份').glob('*.png')),sum(latest.values()),sum(not x for x in latest.values()),now((sync/'记录.jsonl').stat().st_mtime)]
    return dict(health=b.health(),files=files,raw=raw_counts,counts=counts,stat=stat,codes=codes,cats=cats,cohorts=cohorts,images=images,materials=materials,progress=progress,at=now(datetime.now().timestamp()))

def infer_grade(grad,date):
    """Conservative September-June rule, never a student-status assertion."""
    if not grad:return '届别不确定'
    try:
        dt=datetime.strptime(date,'%Y-%m-%d')
    except (TypeError,ValueError):
        return '日期异常'
    if dt.month in (7,8):return '暑期'
    year=dt.year+int(dt.month>=9)
    return {2:'高一',1:'高二',0:'高三'}.get(grad-year,'学制外')

def inferred_rates(b,q):
    b._require(q)
    if not hasattr(b,'_cohorts'):
        b._cohorts={r[0]:r[1] for r in b._db.execute("""
          select s.sid,s.sid_grad from student s join student_class_observation o using(sid)
          where s.cross_grad=0 and s.sid_grad=s.sid_year+3
          group by s.sid having count(*)=count(o.grad_year)
          and min(o.grad_year)=s.sid_grad and max(o.grad_year)=s.sid_grad""")}
        b._day_grade={}
    grades=('高一','高二','高三')
    items={g:dict(grade=g,n=0,full=0) for g in grades}
    excluded=Counter()
    for sid,day,state,conflict in b._db.execute("select sid,date_norm,day_state,is_conflict from qid_date_judge where qid=?",(q,)):
        if conflict or state not in ('full','part','wrong','partial'):
            excluded['成绩冲突或无效']+=1
            continue
        key=(b._cohorts.get(sid),day)
        if key not in b._day_grade:b._day_grade[key]=infer_grade(*key)
        grade=b._day_grade[key]
        if grade not in grades:excluded[grade]+=1
        else:
            items[grade]['n']+=1
            items[grade]['full']+=int(state=='full')
    return dict(qid=q,items=list(items.values()),excluded=dict(excluded),excluded_n=sum(excluded.values()))
