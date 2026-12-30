"""Read-only bulk queries for the local library UI. Use within bank.session()."""
import json
from .bank import guarded,source_display

@guarded
def browse(b,*,text='',within=None,exclude='',order='编号',minimum=0,low=0,high=100,metric='确定题日',exact=False):
    sort={'编号':'q.qid','倒序':'q.qid desc','正确率升序':'pct is null,pct,q.qid',
          '正确率降序':'pct is null,pct desc,q.qid','使用班级':'uses desc,q.qid','样本量':'n desc,q.qid'}
    if order not in sort or metric not in ('确定题日','首次确定','最近确定','成绩版本','原行整题'):
        raise ValueError('排序或口径无效')
    if not (0<=low<=high<=100 and minimum>=0):raise ValueError('请检查正确率范围和样本数')
    terms=[];values=[metric]
    if text:
        if exact:
            terms.append('q.qid=?');values.append(text)
        else:
            terms.append("""(instr(q.qid,?)>0 or instr(lower(q.content),lower(?))>0 or instr(lower(q.source_name),lower(?))>0
                    or instr(q.source_name||'试题'||q.paper_no,?)>0)""")
            values.extend([text]*4)
    if within is not None:
        terms.append('q.qid in (select value from json_each(?))')
        values.append(json.dumps(within))
    if exclude:
        terms.append('q.qid not in (select question_id from class_usage where class_name=?)');values.append(exclude)
    if minimum or low or high!=100:
        terms.append('r.denominator>=? and cast(r.numerator as real)*100 between r.denominator*? and r.denominator*?')
        values.extend([max(minimum,1),low,high])
    sql="""select q.qid,q.content,q.source_name,q.paper_no,q.prefix,
          cast(r.numerator as integer) as hits,r.denominator n,cast(r.numerator as real)/nullif(r.denominator,0) pct,
          (select count(*) from class_usage u where u.question_id=q.qid and u.class_name is not null) uses
          from question q left join rate_basis r on r.qid=q.qid and r.metric=? where """
    return b._rows(sql+(' and '.join(terms) or '1')+' order by '+sort[order],values)

@guarded
def tags_for(b,ids):
    return b._rows("""select tag_name name,question_id qid from tag_question_direct
       where question_id in (select value from json_each(?)) order by tag_name,question_id""",(json.dumps(ids),))

@guarded
def student_topics(b,sid):
    b._private(sid)
    return b._rows("""select t.tag_name name,count(*) n,sum(s.ever_wrong) losses,
       sum(case when r.after_last=1 then 1 else 0 end) recovered
       from student_question_status s join tag_question_direct t on t.question_id=s.qid
       left join recovered r on r.sid=s.sid and r.qid=s.qid
       where s.sid=? group by t.tag_name order by losses desc,n desc,t.tag_name""",(sid,))

@guarded
def tag_relations(b,name):
    return b._rows("""select z.tag_name name,count(*) n from tag_question_direct a
       join tag_question_direct z on z.question_id=a.question_id
       where a.tag_name=? and z.tag_name<>? group by z.tag_name order by n desc,name""",(name,name))

@guarded
def student_answers(b,q,*,text='',class_name='',state='',offset=0,limit=20):
    """One page of people, each with every matching day and all versions on it."""
    from collections import defaultdict, Counter
    if not b._students:raise PermissionError('学生数据默认关闭')
    b._require(q)
    if type(offset)!=int or offset<0 or type(limit)!=int or not 1<=limit<=50:
        raise ValueError('分页范围无效')
    if state not in ('','full','part','wrong','conflict','other'):
        raise ValueError('题日状态无效')
    names=defaultdict(list)
    for x in b._rows('select sid,name from student_name order by sid,cnt desc,name'):
        names[x['sid']].append(x['name'])
    days={}
    for x in b._rows('select sid,date_norm,day_state,is_conflict from qid_date_judge where qid=?',(q,)):
        key=x['sid'],x['date_norm']
        days[key]='conflict' if x['is_conflict'] else {'full':'full','part':'part','partial':'part','wrong':'wrong'}.get(x['day_state'],'other')
    versions=defaultdict(dict)
    classes=set()
    for x in b._rows("""select sid,date_norm,class_raw,scores_norm,parse_status,has_anomaly
                        from attempt_raw where qid=? order by sid,date_norm desc,scores_norm,id""",(q,)):
        sid,day=x['sid'],x['date_norm']
        key=sid,day
        label=x['class_raw'] or '班级未记'
        classes.add(label)
        v=versions[key].setdefault(x['scores_norm'],[Counter(),False])
        v[0][label]+=1
        if x['parse_status']!='ok' or x['has_anomaly']:v[1]=True
    people=defaultdict(list)
    totals=Counter()
    text=text.strip().casefold()
    for (sid,day),group in versions.items():
        if text and text not in str(sid).casefold() and not any(text in n.casefold() for n in names[sid]):continue
        if class_name and not any(class_name in v[0] for v in group.values()):continue
        status=days.get((sid,day),'other')
        if state and status!=state:continue
        people[sid].append((day,status,group))
        totals[status]+=1
    rows=[]
    for sid in list(people)[offset:offset+limit]:
        item=dict(sid=sid,names=names[sid],days=[])
        for day,status,group in people[sid]:
            detail=[]
            for scores,(observed,flag) in group.items():
                try:values=json.loads(scores,parse_float=str)
                except (ValueError,TypeError):values=None
                if not isinstance(values,list) or not values:flag=True;values=[]
                detail.append(dict(scores=values,classes=observed,anomaly=flag))
            item['days'].append(dict(date=day,state=status,versions=detail))
        rows.append(item)
    return dict(items=rows,total=len(people),days=sum(totals.values()),counts=totals,classes=sorted(classes),
                offset=offset,next=offset+limit if offset+limit<len(people) else None)
