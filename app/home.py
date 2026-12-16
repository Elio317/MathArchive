"""本地应用首页与用户入口。"""
from datetime import datetime
from html import escape
from locations import APP, ROOT, DB, PATHS

def home(connection, link):
    count = connection.execute("select count(*) from question").fetchone()[0]
    lectures = connection.execute("select count(*) from lecture").fetchone()[0]
    tags = connection.execute("select count(*) from tag").fetchone()[0]
    sources = connection.execute("select count(distinct source) from question").fetchone()[0]
    usage = connection.execute("select count(*) from usage_record").fetchone()[0]
    losses = connection.execute("select count(*) from student_record where is_loss=1").fetchone()[0]
    content = '<section class="welcome"><h1>MathArchive 演示题库</h1><form action="/" role="search"><input type="hidden" name="view" value="search"><input name="q" aria-label="题号或关键词" placeholder="输入题号、题干或原文关键词"><button>搜索题库</button></form>'
    content += f'<p>当前收录 <b>{count:,}</b> 道题目，<b>{lectures:,}</b> 份讲义。</p></section>'
    stat_cards = [
        ("题目总量", f"{count:,}"),
        ("讲义", f"{lectures:,}"),
        ("标签", f"{tags:,}"),
        ("来源", f"{sources:,}"),
        ("使用记录", f"{usage:,}"),
        ("失分小题", f"{losses:,}"),
    ]
    content += '<div class="stat-grid">' + ''.join(
        '<div class="stat-card"><span class="stat-num">' + num + '</span><span class="stat-label">' + label + '</span></div>'
        for label, num in stat_cards) + '</div>'
    modules = [
        ("备课与组卷", [("lectures","讲义中心"),("paper","组卷工作台"),("goal","教学目标")]),
        ("检索与溯源", [("tags","标签字典"),("source","来源索引"),("history","历史档案")]),
        ("学习与研究", [("learning","错题与学习记录"),("research","统计研究")]),
        ("档案维护", [("health","数据健康"),("offline","独立离线题库"),("maintenance","维护与恢复")]),
    ]
    content += '<div class="modules">'
    for name, links in modules:
        content += '<section><h2>'+name+'</h2>'+''.join(link(label,view=key) for key,label in links)+'</section>'
    updated = datetime.fromtimestamp(DB.stat().st_mtime).astimezone().isoformat(timespec="minutes")
    return content + '</div><p><small>事实库文件修改时间 '+escape(updated)+'</small></p>'

def offline():
    files = [ROOT/'题库检索.html',*(PATHS['pdf_export'].parent.glob('*.html'))]
    rows = []
    for path in files:
        if path.is_file():
            rows.append('<tr><th scope="row">'+escape(path.stem)+'</th><td>'+escape(str(path.relative_to(ROOT)))+'</td></tr>')
    return '<h1>独立离线题库</h1><p>关闭服务后仍可在项目文件夹双击以下 HTML。请保留该版本附带的本地素材。</p><table><thead><tr><th>功能</th><th>项目内位置</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table>'

def maintenance():
    import maintenance as maint
    st = maint.gather_status()
    rows = []
    def kv(label, value):
        if value is None:
            value = "—"
        rows.append('<tr><th scope="row">'+escape(str(label))+'</th><td>'+escape(str(value))+'</td></tr>')
    db, svc, chk = st.get("数据库", {}), st.get("服务", {}), st.get("核验", {})
    res, off, bak = st.get("研究成果", {}), st.get("离线构建", {}), st.get("备份", {})
    tsk, rec = st.get("任务", {}), st.get("可恢复", {})
    kv("事实库", str(db.get("大小MB"))+" MB · "+str(db.get("修改时间")))
    kv("目标指纹 goal_sha256", db.get("目标指纹 goal_sha256"))
    kv("清单指纹 manifest_sha256", db.get("清单指纹 manifest_sha256"))
    kv("服务", "端口 "+str(svc.get("端口"))+" · "+str(svc.get("状态")))
    kv("最近全链结果", (chk.get("链日志最近结果") or {}).get("result"))
    kv("上次完整核验", chk.get("上次完整核验"))
    kv("核验是否仍有效", chk.get("当前仍有效"))
    kv("现行研究版本", res.get("现行版本"))
    kv("最新离线构建", off.get("最新"))
    kv("快照数量", bak.get("快照数量"))
    kv("可恢复性", "快照可恢复" if rec.get("快照可恢复") else "无快照可恢复")
    kv("当前维护任务锁", tsk.get("锁"))
    if tsk.get("最近失败"):
        kv("最近失败", tsk["最近失败"])
    todo = st.get("待办") or []
    if todo:
        kv("尚未完成的维护操作", "；".join(str(t) for t in todo))
    table = '<table><tbody>'+''.join(rows)+'</tbody></table>'
    ops = [("health","快速健康检查","数秒完成：数据库核心表/清单指纹/服务/磁盘/研究版本/索引"),
           ("verify","完整核验","正式完整门禁（全量 db_check），数分钟"),
           ("rebuild-db","本地重建数据库","全链重建；失败自动回滚到链前备份并恢复服务"),
           ("rebuild-index","本地重建索引","检索索引 relations.sqlite"),
           ("build-html","生成独立HTML","暂存构建目录，核验后发布"),
           ("rebuild-research","重建研究成果","输出到新版本目录，不动现行版本"),
           ("check-online","检查在线变化","离线自检；--online 仅连通性探测"),
           ("update","增量更新","范围 db/index/html/research/all，全程版本记录"),
           ("quick-backup","快速备份","双库快照+产品文件，内容寻址版本库"),
           ("full-backup","完整档案备份","含原始素材与已登记外部来源"),
           ("restore","恢复及回滚","按版本恢复到独立目录，核验后切换"),
           ("rollback","恢复上一有效版本","最新快照恢复到独立目录"),
           ("migrate","迁移自检","异路径迁移自检报告（硬编码扫描+KJ_ROOT 矩阵）"),
           ("status","刷新状态","重建维护状态")]
    oprows = ''.join('<tr><th scope="row"><code>'+escape(cmd)+'</code></th><td>'+escape(name)+'</td><td>'+escape(desc)+'</td></tr>' for cmd,name,desc in ops)
    return ('<h1>维护中心</h1><p>统一操作入口：双击 <code>系统维护.bat</code>（图形界面，全部 14 项操作）；'
            '命令行 <code>py -3 -X utf8 "系统\\app\\maintenance.py" 命令</code>。所有操作单写锁保护、记录任务日志、磁盘预检。</p>'
            '<h2>当前状态</h2>'+table
            +'<h2>操作入口（14 项）</h2><table><thead><tr><th>命令</th><th>功能</th><th>说明</th></tr></thead><tbody>'+oprows+'</tbody></table>'
            +'<p><small>状态生成时间 '+escape(str(st.get("generated")))+'</small></p>')
