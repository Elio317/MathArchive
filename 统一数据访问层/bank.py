"""Local question bank API. One short session per request; no network server."""
from contextlib import ExitStack, contextmanager
from functools import wraps
import re
if __package__:
    from .materials import Assets, KINDS, Updating
else:
    from materials import Assets, KINDS, Updating


def qid(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9]{6}',value):
        raise ValueError('题号必须是六位数字字符串')
    return value


def guarded(fn):
    @wraps(fn)
    def call(self,*args,**kwargs):
        self.check()
        result=fn(self,*args,**kwargs)
        self.check()
        return result
    return call


def conditions(cols):
    names,params=[],[]
    for field,value in cols.items():
        if value is not None:
            names.append(field+'=?')
            params.append(value)
    return ' and '.join(names) or '1',params


# SQL fragments here are constants, never supplied by clients.
CATALOG = {
    'tags': ('tag','name','depth,level_path,tag_id',{'parent':'parent_name','depth':'depth'}),
    'series': ('来源系列','系列','浏览分类,系列',{'category':'浏览分类'}),
    'papers': ('试卷目录','试卷名称','系列,系列序号,试卷名称,浏览分类',{'series':'系列','category':'浏览分类'}),
    'lectures': ('lecture','lecture_name','lecture_no,lecture_cat,lecture_name',
                 {'category':'lecture_cat','lecture':'lecture_no'}),
    'goals': ("""(select g.code,g.kind,g.unit_no,g.version,g.content,g.parent_code,r.status
                   from teaching_goal g left join goal_reference r on r.code=g.code
                   union all select r.code,null,null,null,null,null,r.status from goal_reference r
                   where not exists(select 1 from teaching_goal g where g.code=r.code))""",
              'content','code',{'parent':'parent_code','kind':'kind','unit':'unit_no','version':'version','status':'status'}),
    'classes': ('class','class_name','class_name',{'grad':'grad_year','grade':'grade','number':'cls_no'}),
}


_ALL_ROWS=object()

class Session(Assets):
    def __init__(self,stack,students,trace,data_only=False):
        self._data_only=data_only
        self._students=students
        self._trace=trace
        self.connect(stack)

    def _rows(self,query,params=()):
        if self._trace is not None:
            self._trace(query,params)
        return [dict(row)for row in self._db.execute(query,params)]

    def _one(self,*args):
        rows=self._rows(*args)
        return rows[0] if rows else None

    @guarded
    def question_count(self):
        return self._one('select count(*) as n from question')['n']

    def collect(self,fn,*args,**kwargs):
        # Only the non-student directories and the small search projection.
        if fn not in (self.catalog,self.search,self.paper,self.lecture):
            raise ValueError('此接口必须按页读取')
        return fn(*args,limit=_ALL_ROWS,offset=0,**kwargs)['items']

    def _page(self,query,params,limit,offset):
        if limit is _ALL_ROWS:
            return {'items':self._rows(query,params),'next':None}
        if type(limit)!=int or not 1<=limit<=100 or type(offset)!=int or not 0<=offset<2**63:
            raise ValueError('limit 取 1 至 100，offset 为非负整数')
        rows=self._rows(query+' limit ? offset ?',(*params,limit+1,offset))
        return {'items':rows[:limit],'next':offset+limit if len(rows)>limit else None}

    @guarded
    def catalog(self,kind_name,*,text='',limit=30,offset=0,**filters):
        if kind_name not in CATALOG:
            raise ValueError('目录类型无效')
        table,name,order,fields=CATALOG[kind_name]
        if filters.keys()-fields.keys():
            raise ValueError('目录筛选项无效')
        where,args=conditions({fields[k]:v for k,v in filters.items()})
        if text:
            where+=f' and instr({name},?)>0'
            args.append(text)
        return self._page(f'select * from {table} where {where} order by {order}',args,limit,offset)

    @guarded
    def search(self,*,prefix=None,text=None,tag=None,descendants=False,source=None,
               category=None,series=None,paper=None,lecture=None,block=None,goal=None,
               include_children=False,unit=None,class_name=None,metric=None,
               min_rate=None,max_rate=None,min_n=None,limit=30,offset=0):
        clauses=[];args=[]
        def add(expr,*values):
            clauses.append(expr)
            args.extend(values)
        if prefix is not None:
            if not isinstance(prefix,str) or not re.fullmatch('[0-9]{1,6}',prefix):
                raise ValueError('题号前缀无效')
            add('q.qid between ? and ?',prefix.ljust(6,'0'),prefix.ljust(6,'9'))
        if text:
            add('instr(q.content,?)>0',text)
        if tag is not None:
            if descendants:
                add("""q.qid in (with recursive tree(name) as (select name from tag where name=?
                     union select t.name from tag t join tree p on t.parent_name=p.name)
                     select question_id from tag_question_direct where tag_name in tree)""",tag)
            else:
                add('q.qid in (select question_id from tag_question_direct where tag_name=?)',tag)
        if source is not None:
            add('q.qid in (select question_id from question_source where source_raw_text=?)',source)
        if any(x is not None for x in (category,series,paper)):
            sql,p=conditions(dict(category=category,series=series,title=paper,is_exam=1 if paper else None))
            add(f'q.qid in (select qid from paper_link where {sql})',*p)
        if lecture is not None or block is not None:
            sql,p=conditions(dict(lecture_no=lecture,block=block))
            add(f'q.qid in (select base_qid from lecture_item where direct_count>0 and {sql})',*p)
        if goal is not None:
            if include_children:
                add("""q.qid in (select question_id from goal_question_direct where goal_code=?
                    or goal_code in (select code from teaching_goal where parent_code=?))""",goal,goal)
            else:
                add('q.qid in (select question_id from goal_question_direct where goal_code=?)',goal)
        if unit is not None:
            add("""q.qid in (select question_id from goal_question_direct where goal_code in
                (select code from teaching_goal where unit_no=?))""",unit)
        if class_name is not None:
            add('q.qid in (select question_id from class_usage where class_name=?)',class_name)
        if any(x is not None for x in (metric,min_rate,max_rate,min_n)):
            if not metric:
                raise ValueError('按正确率筛选必须指定统计口径')
            if not self._db.execute('select 1 from rate_basis where qid=(select min(qid) from rate_basis) and metric=?',(metric,)).fetchone():
                if not self._db.execute('select 1 from rate_basis where metric=? limit 1',(metric,)).fetchone():
                    raise ValueError('未知正确率口径')
            if any(x is not None and not 0<=x<=1 for x in (min_rate,max_rate)) or (
                    min_n is not None and (type(min_n)!=int or min_n<0)):
                raise ValueError('比率或样本数无效')
            expr='题号=q.qid and 口径=?';p=[metric]
            for field,value in [('比率>=',min_rate),('比率<=',max_rate),('分母>=',min_n)]:
                if value is not None:
                    expr+=' and '+field+'?'
                    p.append(value)
            add(f'exists (select 1 from 题目正确率 where {expr})',*p)
        where=' and '.join(clauses)or '1'
        return self._page('select q.qid,q.content,q.source_name,q.paper_no,q.prefix from question q where '
                          +where+' order by q.qid',args,limit,offset)

    @guarded
    def paper(self,title,*,series=None,category=None,limit=30,offset=0):
        if not title: raise ValueError('需要试卷名')
        where,p=conditions({'归组名称':title,'系列':series,'浏览分类':category})
        return self._page('select * from 试卷题目 where '+where+
                          ' order by 排序号 is null,排序号,题号',p,limit,offset)

    @guarded
    def lecture(self,no,*,block=None,category=None,name=None,related=False,limit=30,offset=0):
        if not no: raise ValueError('需要讲义编号')
        where,p=conditions(dict(lecture_no=no,block=block,lecture_cat=category,lecture_name=name))
        if not related:
            where+=' and direct_count>0'
        return self._page('select * from lecture_item where '+where+
            ' order by lecture_cat,lecture_name,block,position_no is null,position_no,position,base_qid,suffix',
            p,limit,offset)

    def _require(self,q):
        if not self._db.execute('select 1 from question where qid=?',(qid(q),)).fetchone():
            raise KeyError('题号不存在')

    @guarded
    def statistics(self,q):
        self._require(q)
        return {
            'overview':self._one('select * from 题目概览 where 题号=?',(q,)),
            'counts':self._one('select * from question_stat where qid=?',(q,)),
            'rates':self._rows('select * from 题目正确率 where 题号=? order by 口径',(q,)),
            'subitems':self._rows('select * from sub_question_stat where qid=? order by sub_idx',(q,)),
            'grades':self._rows('select * from grade_basis where qid=? order by grade',(q,)),
            'extra':self._one('select * from rate_extra where qid=?',(q,))}

    @guarded
    def blocks(self,no,*,category=None,name=None):
        if not no: raise ValueError('需要讲义编号')
        where,p=conditions(dict(lecture_no=no,lecture_cat=category,lecture_name=name))
        return self._rows('''select lecture_cat,lecture_name,block,count(*) as positions,
             count(distinct base_qid) as questions from lecture_item where direct_count>0 and '''
             +where+' group by lecture_cat,lecture_name,block order by lecture_cat,lecture_name,block',p)

    @guarded
    def image(self,q):
        self._require(q)
        return self._picture(q,True)

    @guarded
    def material(self,q,kind,mode='summary'):
        self._require(q)
        return self._material(q,kind,mode)

    def iter_exports(self,requests):
        """Yield one authorised asset per (qid,kind) in input order. Consume inside session()."""
        self.check()
        with self.outputs.batch() as group:
            for q,k in requests:
                self.check()
                self._require(q)
                r=self._material(q,k,'export',group)
                self.check()
                yield dict(r,qid=q,kind=k)

    @guarded
    def cache_stats(self):
        return dict(self.outputs.count)

    @guarded
    def detail(self,q,*,materials=True):
        row=self._one('select * from question where qid=?',(qid(q),))
        if row is None:
            return None
        row.update(image=self._picture(q),run=self.run,
            tags=self._rows("""select t.* from tag_question_direct r join tag t on t.name=r.tag_name
                where r.question_id=? order by t.tag_id""",(q,)),
            source_links=self._rows('select * from question_source where question_id=? order by source_raw_text',(q,)),
            sources=self._rows('select * from 来源检索 where 题号=? order by 归组名称,排序号',(q,)),
            lectures=self._rows("""select * from lecture_item where base_qid=?
                order by lecture_no,lecture_cat,lecture_name,block,position_no,position,suffix""",(q,)),
            goals=self._rows("""select r.goal_code,g.kind,g.content,g.parent_code,g.unit_no,g.version,h.status
                from goal_question_direct r left join teaching_goal g on g.code=r.goal_code
                left join goal_reference h on h.code=r.goal_code where r.question_id=? order by r.goal_code""",(q,)),
            classes=self._rows("""select u.class_name,c.grad_year,c.grade,c.cls_no
                from class_usage u left join class c using(class_name)
                where question_id=? order by u.class_name""",(q,)),
            statistics=self.statistics(q))
        if materials:
            row['materials']={k:self._material(q,k)for k in KINDS}
        return row

    @guarded
    def batch(self,questions,*,materials=True):
        if not isinstance(questions,(list,tuple)) or len(questions)>100:
            raise ValueError('每批最多100个题号')
        rows={q:self.detail(q,materials=materials)for q in dict.fromkeys(questions)}
        return [rows[q] for q in questions]

    @guarded
    def class_rates(self,q):
        from .metrics import class_rates
        return class_rates(self,qid(q))

    @guarded
    def inferred_rates(self,q):
        from .metrics import inferred_rates
        return inferred_rates(self,qid(q))

    @guarded
    def dashboard(self):
        from .metrics import dashboard
        return dashboard(self)

    def _private(self,sid):
        if not self._students:
            raise PermissionError('学生数据默认关闭')
        if not isinstance(sid,str) or not sid.strip():
            raise ValueError('需要学号')

    @guarded
    def find_students(self,text,*,limit=30,offset=0):
        if not self._students: raise PermissionError("学生数据默认关闭")
        text=text.strip()
        if not 1<=len(text)<=32:raise ValueError("请填写学号或姓名")
        result=self._page("""select s.sid from student s where instr(s.sid,?)>0 or
            exists(select 1 from student_name n where n.sid=s.sid and instr(n.name,?)>0)
            order by s.sid<>?,s.sid""",(text,text,text),limit,offset)
        for item in result["items"]:
            sid=item["sid"]
            names=self._rows("""select n.name,exists(select 1 from student_name m where
                m.name=n.name and m.sid<>n.sid) duplicate from student_name n
                where n.sid=? order by last_date desc,n.name""",(sid,))
            item.update(names=[r["name"] for r in names],duplicate=any(r["duplicate"] for r in names),
                classes=[r["class_name"] for r in self._rows("select class_name from student_class_observation where sid=? order by last_date desc,class_name",(sid,))])
        return result

    @guarded
    def student(self,sid):
        self._private(sid)
        row=self._one('select * from student where sid=?',(sid,))
        if row:
            row.update(stat=self._one('select * from student_stat where sid=?',(sid,)),
                       days=self._one('select * from student_daily where sid=?',(sid,)),
                       observations=self._rows('select * from student_class_observation where sid=? order by first_date,class_name',(sid,)))
        return row

    @guarded
    def wrong(self,sid,*,limit=30,offset=0):
        self._private(sid)
        return self._page("""select s.qid,q.content,s.first_date,s.last_date,s.last_wrong_date,
          s.wrong_date_count,s.has_correct_after_wrong,r.after_last
          from student_question_status s join question q on q.qid=s.qid
          left join recovered r on r.sid=s.sid and r.qid=s.qid
          where s.sid=? and s.ever_wrong=1 order by s.last_wrong_date desc,s.qid""",(sid,),limit,offset)

    @guarded
    def records(self,*,sid=None,q=None,level='day',limit=30,offset=0):
        if not self._students:
            raise PermissionError('学生数据默认关闭')
        if sid is not None:
            self._private(sid)
        if q is not None:
            qid(q)
        if sid is None and q is None:
            raise ValueError('至少指定一个学号或题号')
        tables={'day':('qid_date_judge','*',''),
                'version':('attempt_version','*',',scores_norm'),
                'raw':('attempt_raw','id,src_id,sid,qid,date_norm,class_raw,scores_raw,sub_count,parse_status',',scores_norm,id'),
                'sub':('sub_question','attempt_id,sid,qid,date_norm,sub_idx,score_raw,score_num,is_full,is_valid',',attempt_id,sub_idx')}
        if level not in tables:
            raise ValueError('成绩层次无效')
        table,fields,order=tables[level]
        where,args=conditions(dict(sid=sid,qid=q))
        return self._page(f'select {fields} from {table} where {where} order by sid,qid,date_norm'+order,
                          args,limit,offset)


@contextmanager
def session(*,students=False,_trace=None,data_only=False):
    with ExitStack() as stack:
        yield Session(stack,students is True,_trace,data_only)



def source_display(row):
    # 只用原始明示字段，不用归组名称、推算年份或排序号。
    name=row.get('source_name') or ''
    no=row.get('paper_no')
    prev=row.get('prefix')
    if no not in (None,''):
        name+='试题'+str(no)
    if prev not in (None,''):
        name+='（前序：'+str(prev)+'）'
    return name
