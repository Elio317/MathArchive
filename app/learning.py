# -*- coding: utf-8 -*-
"""本地学习档案；支持学号精确、姓名精确、姓名模糊查询，选定后以学号查询。"""
from datetime import date
from html import escape
import json


def _class_info(connection, sid):
    rows = connection.execute(
        'select stage,class_no from student_class where sid=? order by stage,class_no', (sid,))
    seen = []
    for stage, cls in rows:
        item = f'{stage}{cls}班'
        if item not in seen:
            seen.append(item)
    return ' · '.join(seen)


def _resolve(connection, text):
    """返回 (状态, 学号, 学生行列表)。状态: sid=学号精确 name=姓名唯一 ambig=同名需选择 fuzzy=模糊列表 none=无结果"""
    row = connection.execute('select sid,name,cohort from student where sid=?', (text,)).fetchone()
    if row:
        return 'sid', row[0], [row]
    exact = connection.execute('select sid,name,cohort from student where name=? order by sid', (text,)).fetchall()
    if len(exact) == 1:
        return 'name', exact[0][0], exact
    if len(exact) > 1:
        return 'ambig', None, exact
    fuzzy = connection.execute(
        "select sid,name,cohort from student where instr(name,?)>0 order by name,sid limit 31",
        (text,)).fetchall()
    return ('fuzzy', None, fuzzy) if fuzzy else ('none', None, [])


def _student_cards(connection, rows):
    out = ''
    for sid, name, cohort in rows:
        info = _class_info(connection, sid)
        out += ('<article>'+f'<a href="/?view=learning&amp;student={sid}">{escape(name)}</a>'
                f'　<span>学号 {sid}</span>'
                + (f'　<span>届别 {escape(str(cohort or ""))}</span>' if cohort else '')
                + (f'　<span>历次分班：{escape(info)}</span>' if info else '')
                + '</article>')
    return out


def render(connection, params, page, paging, link, select_button):
    sid = params.get('student', '').strip()
    start = params.get('from', '')
    end = params.get('to', '')
    mode = params.get('scope', 'loss')
    modes = {'loss': '失分题目', 'sub': '失分小题明细', 'rows': '原始记录（含班级镜像）'}
    if mode not in modes:
        raise ValueError('未知范围')
    for value in (start, end):
        if value and date.fromisoformat(value).isoformat() != value:
            raise ValueError('日期格式错误')
    if start and end and start > end:
        raise ValueError('开始日期晚于结束日期')
    options = ''.join('<option value="' + k + '" ' + ('selected' if k == mode else '') + '>' + v + '</option>'
                      for k, v in modes.items())
    body = ('<h1>学习档案</h1><form><input type=hidden name=view value=learning>'
            '<label>学号或姓名 <input name=student required autocomplete=off value="' + escape(sid) + '"></label>'
            '<label>开始日期 <input type=date name=from value="' + escape(start) + '"></label>'
            '<label>结束日期 <input type=date name=to value="' + escape(end) + '"></label>'
            '<select name=scope aria-label="查询范围">' + options + '</select><button>查询</button></form>')
    if not sid:
        return body + '<p>输入获授权查看的学号或姓名，查询历次分班的记录。姓名支持精确与关键词匹配；同名学生按届别、班级区分，不会合并。</p>'

    # 姓名/学号解析：学号精确优先；姓名精确唯一直接用；同名列表或模糊结果供选择
    state, resolved, rows = _resolve(connection, sid)
    if state in ('ambig', 'fuzzy'):
        tip = '同名学生在读期间分属不同届别或班级，请按学号选择，档案不会合并：' if state == 'ambig' else '按姓名关键词匹配到以下学生，请选择：'
        body += '<p><b>' + tip + '</b></p>' + _student_cards(connection, rows)
        if state == 'fuzzy' and len(rows) > 30:
            body += '<p>匹配较多，仅显示前 30 名，请补充更多姓名文字。</p>'
        return body
    if state == 'none':
        return body + '<p>未找到匹配的学号或姓名。</p>'
    if state == 'name':
        body += '<p>已选定：<b>' + escape(rows[0][1]) + '</b>（学号 ' + rows[0][0] + '）</p>'
    # 此后一律使用唯一学号查询，与原有统计口径完全一致
    where = ['sid=?']
    binds = [resolved]
    for field, operator in [(start, '>='), (end, '<=')]:
        if field:
            where.append('exam_date' + operator + '?'); binds.append(field)
    table = 'student_record'
    if mode in ('loss', 'sub'):
        where.append('is_loss=1')
    if mode == 'loss':
        where.append('exists(select 1 from json_each(scores) where cast(value as real)<0.9995)')
        fields = 'qid,count(distinct exam_date) as days,max(exam_date) as latest'
        tail = ' group by qid order by latest desc,qid'
        body += '<p>按题号列出。日期数按出现失分的不同日期计算，同一天有多条记录只计一天。</p>'
        ids = [r[0] for r in connection.execute('select qid from student_record where ' + ' and '.join(where) + ' group by qid order by max(exam_date) desc,qid', binds)]
        if ids:
            body += '<button type=button id=add-loss data-ids="' + escape(json.dumps(ids)) + '">将筛出的 ' + str(len(ids)) + ' 题加入组卷工作台</button>'
    elif mode == 'sub':
        table = 'student_record join json_each(student_record.scores) as sub'
        where.append('cast(sub.value as real)<0.9995')
        fields = 'qid,exam_date,cast(sub.key as integer)+1,group_concat(distinct cast(sub.value as real))'
        tail = ' group by qid,exam_date,sub.key order by exam_date desc,qid,cast(sub.key as integer)'
        body += '<p>按题号、日期及原始得分数组中的小题位置合并；同一小题有多个失分率时全部显示。</p>'
    else:
        fields = 'qid,exam_date,cls,scores'
        tail = ' order by exam_date desc,qid,cls,scores_norm'
        body += '<p>每行对应一条保存的得分版本，保留班级镜像。行数不能直接作为作答次数。</p>'
    rows = connection.execute('select ' + fields + ' from ' + table + ' where ' + ' and '.join(where) + tail + ' limit 26 offset ?', [*binds, (page - 1) * 25]).fetchall()
    for row in rows[:25]:
        if mode == 'loss':
            summary = '失分日期 ' + str(row[1]) + ' 天　最近 ' + escape(str(row[2]))
        elif mode == 'sub':
            summary = escape(str(row[1])) + '　第 ' + str(row[2]) + ' 小题　得分率 ' + escape(str(row[3]))
        else:
            summary = '　'.join(escape(str(x)) for x in row[1:])
        body += '<article>' + link(row[0], view='detail', qid=row[0]) + '　' + summary + select_button(row[0]) + '</article>'
    if not rows:
        return body + '<p>当前范围没有可显示的记录。</p>'
    return body + paging(params, page, len(rows) > 25)
