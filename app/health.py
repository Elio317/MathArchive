"""题号集合覆盖与缺口下钻 + 运行状况面板。统计和下钻使用同一条集合定义。"""
from html import escape
import math, json, os, time
from datetime import datetime

SETS = {
    'goal': ('教学目标', 'select qid from question_goal where valid=1 and code in (select code from goal where is_current=1)'),
    'png': ('当前题图索引', "select qid from asset where kind='png'"),
    'tex': ('现行 TeX 文本', "select qid from text_source where kind='tex' and length(trim(text))>0"),
    'stem': ('PDF 题干裁片索引', "select qid from asset where kind='pdf_crop'"),
    'answer': ('答案文本', "select qid from text_source where kind in ('answer','answer_tex') and length(trim(text))>0"),
    'solution': ('答案或解答裁片索引', "select qid from asset where kind='pdf_answer_crop'"),
    'old': ('历史版本登记', 'select qid from question_version'),
    'tag': ('标签关联', 'select qid from question_tag'),
    'source': ('来源区间关联', 'select qid from idx.source'),
    'lecture': ('讲义关联', 'select qid from lecture_item')
}

def _fmt_ts(ts):
    if not ts: return '—'
    try: return datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M')
    except Exception: return str(ts)

def _newest_file(d):
    best = None
    if not d or not os.path.isdir(d): return None
    for name in os.listdir(d):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            m = os.path.getmtime(p)
            if best is None or m > best[1]: best = (name, m)
    return best

def _status_panel(c, root):
    """运行状况：服务/数据/备份/同步/研究/发布件。全部只读。"""
    cards = []
    # 服务状态
    svc = os.path.join(root, '系统', 'runtime', 'service.json')
    if os.path.isfile(svc):
        try:
            with open(svc, encoding='utf-8') as f: info = json.load(f)
            cards.append(('本地服务', '运行中', '端口 ' + str(info.get('port', '?')) + ' · PID ' + str(info.get('pid', '?'))))
        except Exception:
            cards.append(('本地服务', '运行中', 'runtime/service.json 无法解析'))
    else:
        cards.append(('本地服务', '未运行', '双击「启动题库.bat」启动'))
    # 题库总量与清单
    total = c.execute('select count(*) from question').fetchone()[0]
    cards.append(('题库总量', format(total, ','), '含全部学年历史题目'))
    # 最近构建（事实库版本 + 全链门禁结果）
    bt = c.execute("select value from meta where key='built_at'").fetchone()
    if not bt:
        bt = c.execute('select max(built_at) from version_manifest').fetchone()
    chain_tail = ''
    chain_log = os.path.join(root, '系统', '日志', 'db_rebuild_chain.log')
    if os.path.isfile(chain_log):
        try:
            with open(chain_log, 'rb') as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 6000))
                tail = f.read().decode('utf-8', errors='ignore')
            lines = [l.strip() for l in tail.splitlines() if l.strip()]
            if lines:
                chain_tail = lines[-1][-60:]
        except Exception:
            chain_tail = ''
    if bt:
        try:
            ts = float(bt[0])
        except Exception:
            ts = None
        cards.append(('最近构建', _fmt_ts(ts), ('全链日志: ' + chain_tail) if chain_tail else '构建时间戳（事实库 meta.built_at）'))
    else:
        cards.append(('最近构建', '未知', '运行「更新题库.bat」完成一次全链重建'))
    # 最近备份
    bdir = None
    try:
        from locations import locate
        cfg = locate(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        bdir = cfg.get('backup_dir') or cfg.get('backups')
    except Exception:
        bdir = None
    if bdir and os.path.isdir(bdir):
        best = _newest_file(bdir)
        try:
            n_backups = sum(1 for name in os.listdir(bdir) if os.path.isfile(os.path.join(bdir, name)) and name.startswith('facts_'))
        except Exception:
            n_backups = 0
        if best:
            size = os.path.getsize(os.path.join(bdir, best[0]))
            cards.append(('最近备份', _fmt_ts(best[1]), '共 %d 份 · %s · %s MB' % (n_backups, best[0], round(size / 1048576))))
        else:
            cards.append(('最近备份', '无', '运行「一键备份.bat」'))
    else:
        cards.append(('最近备份', '未配置', '检查 matharchive.json 的备份目录'))
    # 最近在线同步
    logdir = os.path.join(root, 'logs')
    syncs = []
    if os.path.isdir(logdir):
        for name in os.listdir(logdir):
            if name.startswith('sync_'):
                p = os.path.join(logdir, name)
                try:
                    if os.path.isfile(p): syncs.append((name, os.path.getmtime(p)))
                except Exception: pass
    if syncs:
        syncs.sort(key=lambda t: t[1], reverse=True)
        syncs = syncs[:3]
        cards.append(('最近同步', _fmt_ts(syncs[0][1]), '、'.join(n for n, _ in syncs)))
    else:
        cards.append(('在线同步', '从未运行', '「更新题库.bat」含增量同步'))
    # 研究版本（指针文件或最新派生版本）
    rv = os.path.join(root, '研究成果', '现行版本.json')
    if not os.path.isfile(rv):
        derived = os.path.join(root, '研究成果', '派生版本')
        if os.path.isdir(derived):
            dirs = sorted((os.path.join(derived, d) for d in os.listdir(derived) if os.path.isdir(os.path.join(derived, d))), key=lambda p: os.path.getmtime(p))
            if dirs:
                rv = os.path.join(dirs[-1], '研究版本.json')
    if os.path.isfile(rv):
        try:
            with open(rv, encoding='utf-8') as f: rj = json.load(f)
            name = rj.get('name') if isinstance(rj, dict) else None
            cards.append(('研究版本', name or '现行', _fmt_ts(os.path.getmtime(rv))))
        except Exception:
            cards.append(('研究版本', '现行', _fmt_ts(os.path.getmtime(rv))))
    # 发布件版本
    row = c.execute("select value from meta where key='manifest_sha256'").fetchone()
    if row:
        v = c.execute("select built_at from version_manifest where name='独立HTML离线页'").fetchone()
        cards.append(('发布件校验', row[0][:12] + '…', '构建于 ' + _fmt_ts(float(v[0]) if v else None)))
    # 磁盘
    try:
        import shutil
        du = shutil.disk_usage(root)
        cards.append(('磁盘剩余', '%s GB' % round(du.free / 1073741824, 1), '共 %s GB' % round(du.total / 1073741824, 1)))
    except Exception:
        pass
    out = '<div class=stat-grid>'
    for title, big, small in cards:
        out += '<div class=stat-card><div class=stat-title>%s</div><div class=stat-big>%s</div><div class=stat-small>%s</div></div>' % (escape(title), escape(str(big)), escape(str(small)))
    return out + '</div>'

def _tools_panel(root):
    rows = [
        ('更新题库.bat', '在线增量同步 + 全链重建 + 离线页面发布（一键更新）'),
        ('一键备份.bat', '事实库与研究成果完整备份'),
        ('检查数据完整性.bat', '全量门禁：计数/哈希/集合/清单'),
        ('维护中心.py', '20 项维护操作：备份/恢复/回滚/迁移/发布/健康检查'),
    ]
    out = '<h2>操作指引</h2><table><thead><tr><th>入口</th><th>用途</th><th>状态</th></tr></thead><tbody>'
    for name, desc in rows:
        p = os.path.join(root, name)
        ok = '存在' if os.path.isfile(p) else '缺失'
        out += '<tr><th scope=row>%s</th><td>%s</td><td>%s</td></tr>' % (escape(name), escape(desc), ok)
    return out + '</tbody></table>'

def render(c, params, page, link, paging, root=None):
    metric = params.get('metric')
    if metric:
        if metric not in SETS: raise ValueError('未知指标')
        label, sql = SETS[metric]
        missing = 'select qid from question except ' + sql
        rows = c.execute('select qid from (' + missing + ') order by qid limit 26 offset ?', ((page - 1) * 25,)).fetchall()
        out = '<h1>' + label + ' · 未覆盖题目</h1>' + link('返回数据健康', view='health')
        out += ''.join('<article>' + link(row[0], view='detail', qid=row[0]) + '</article>' for row in rows[:25])
        return out + (paging(params, page, len(rows) > 25) if rows else '<p>本页没有未覆盖题目。</p>')
    total = c.execute('select count(*) from question').fetchone()[0]
    out = '<h1>数据健康</h1>'
    if root:
        out += _status_panel(c, root)
    out += '<p>以当前 ' + format(total, ',') + ' 个题号为分母。素材栏统计索引登记情况；历史版本覆盖率用于说明馆藏范围。点击「未覆盖」数字可下钻到题号列表。</p>'
    out += '<table><thead><tr><th>资料</th><th>已覆盖</th><th>覆盖率</th><th>未覆盖</th></tr></thead><tbody>'
    for key, (label, sql) in SETS.items():
        present = c.execute('select count(*) from (select qid from question intersect ' + sql + ')').fetchone()[0]
        missing = total - present
        ratio = f'{present / total:.2%}' if total else '—'
        out += '<tr><th scope=row>' + label + '</th><td>' + format(present, ',') + '</td><td>' + ratio + '</td><td>' + link(format(missing, ','), view='health', metric=key) + '</td></tr>'
    out += '</tbody></table><h2>记录规模</h2>'
    for label, table in [('讲义', 'lecture'), ('有序讲义条目', 'lecture_item'), ('学习记录原始行（含班级镜像及得分版本）', 'student_record')]:
        out += '<p>' + label + '　' + format(c.execute('select count(*) from ' + table).fetchone()[0], ',') + '</p>'
    sha = c.execute("select value from meta where key='goal_sha256'").fetchone()
    out += '<details><summary>统计依据</summary><p>当前请求在一个只读事务内读取事实库。教学目标规范转储 SHA-256（goal/goal_unit/question_goal/lecture_goal）：</p><pre>' + escape(sha[0] if sha else '未知') + '</pre></details>'
    if root:
        out += _tools_panel(root)
    return out
