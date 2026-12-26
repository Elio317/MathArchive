const $=id=>document.getElementById(id),fmt=x=>typeof x==='number'?x.toLocaleString('zh-CN'):x??'—'
function node(t,x){const n=document.createElement(t);if(x!=null)n.textContent=x;return n}
function table(parent,cols,rows){
 const box=node('div'),t=node('table');box.className='scroll'
 const head=t.createTHead().insertRow()
 for(const x of cols)head.append(node('th',x))
 const body=t.createTBody()
 for(const row of rows){const tr=body.insertRow();for(const v of row)tr.insertCell().textContent=fmt(v)}
 box.append(t);parent.append(box)
}
async function get(url){
 const r=await fetch(url);if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'读取失败，检查数据更新状态后重试')
 return r.json()
}
function heading(id,title){let h=node('h2',title);h.id=id;$('data').append(h)}
function rows(headers,items){table($('data'),headers,items)}
async function load(){
 $('refresh').disabled=true;$('state').textContent='正在核对各层数据量，首次读取原始库需要几秒…'
 try{
 const d=await get('/api/monitor'),c=d.counts,s=d.stat,r=d.raw
 $('state').textContent='查询时间 '+d.at+' · '+d.health.rule+' · '+d.health.materials
 $('high').replaceChildren();$('data').replaceChildren()
 for(const [label,value] of [['正式题目',c.question],['有订正题目',s.covered],['可观察学生',c.student],['讲义',c.lecture],['试卷',c.试卷目录],['教学目标',c.teaching_goal]]){
 let block=node('div',label);block.append(node('strong',fmt(value)));$('high').append(block)}
 heading('balance','数据量核对')
 rows(['对象','原始库','清洗层','数量差（后−前）'],[['题目',r.question,c.question],['订正行',r.correction_raw,s.raw],['讲义返回行 → 命中链',r.lecture_raw,c.lecture_occurrence],['直接标签关联',r.question_tag,c.tag_question_direct],['直接目标关联',r.goal_question,c.goal_question_direct],['班级使用关联',r.class_question,c.class_usage]].map(([l,a,b])=>[l,a,b,b-a]))
 $('data').append(node('p','数量差用于定位需核对的范围。数量相同不能证明内容相同。订正与小题汇总取自清洗层逐题统计。'))
 rows(['作答统计','数量','含义'],[['原始小题',s.subs,'含跨班重复'],['有序成绩版本',s.versions,'同一学生题日按有序成绩归并'],['学生题日',s.days,'同人同题同日一次'],['同日异分',s.conflicts,'涉及 '+s.conflict_questions+' 题，正确率排除'],['无订正题目',c.question-s.covered,'不能视为答错'],['确定题日仅 1–3 个的题目',s.tiny,'小样本'],['班级观察关系',c.student_class_observation,'不等同学籍']])
 heading('assets','资料覆盖')
 if(d.images)$('data').append(node('p','正式图片索引 '+fmt(d.images[0])+' 个题号 · 无法解码 '+d.images[1]+' · 空白 '+d.images[2]))
 if(d.progress){const [old,n,f,date]=d.progress;$('data').append(node('p','老图备份 '+fmt(old)+' · 学生图同步成功 '+fmt(n)+' · 剩余 '+fmt(old-n)+'（含失败 '+f+'） · 最后回执 '+date))}
 rows(['栏目','现行 TeX','核验 PDF','两者都有','合并题数','占正式题目'],d.materials.map(r=>[...r,(100*r[4]/c.question).toFixed(2)+'%']))
 $('data').append(node('p','按索引题号去重。未逐件重验指纹，实际可导出内容以生成时校验为准。'))
 heading('usage','班级与讲义')
 rows(['届别','班级','使用不同题号','使用关联'],d.cohorts.map(r=>[r.year,r.classes,r.questions,r.links]))
 rows(['讲义类别','数量'],d.cats.map(r=>[r.category,r.n]))
 rows(['其他对象','数量'],[['讲义条目',c.lecture_item],['标签',c.tag],['来源关联',c.question_source],['来源系列',c.来源系列],...d.codes.map(r=>['目标 '+r.kind,r.n])])
 heading('files','版本与文件')
 $('data').append(node('p','正式批次 '+d.health.run))
 rows(['数据库','MiB','文件修改时间'],d.files)
 }catch(e){$('data').replaceChildren();$('high').replaceChildren();$('state').textContent=e.message}finally{$('refresh').disabled=false}
}
let result
const ratio=(x,n)=>n?x+'/'+n+'（'+(100*x/n).toFixed(2)+'%）':'无样本'
function draw(){
 if(!result)return
 const s=result.summary,items=result.items.filter(r=>r.name.includes($('grade').value)&&(!$('samples').checked||r.n))
 $('msg').textContent=result.qid+' · 全题 '+ratio(s.full,s.n)+' · 跨班题日 '+s.multiple+' · 班级未知或异常 '+s.unknown+' · 成绩冲突 '+s.conflicts+' · 其他无效 '+s.invalid+' · 当前显示 '+items.length+' 班'
 $('classes').replaceChildren()
 if(result.inferred){
 const a=result.inferred
 $('classes').append(node('p','推定作答年级（按订正日期与一致届别，每人每题每日一次） · 未计入 '+a.excluded_n+' 个题日 '+Object.entries(a.excluded).map(([k,v])=>k+' '+v).join('、')))
 table($('classes'),['推定年级','推定正确率'],a.items.map(r=>[r.grade,ratio(r.full,r.n)]))
 }
 table($('classes'),['班级','有使用记录','班内正确率','仅单班正确率','含跨班题日','冲突','无效'],items.map(r=>[r.name,r.used?'有':'无',ratio(r.full,r.n),ratio(r.single_full,r.single_n),r.shared,r.conflicts,r.invalid]))
}
async function query(){
 const q=$('qid').value;result=null;$('classes').replaceChildren();$('msg').textContent='计算中…'
 try{const d=await get('/api/class-rates/'+q);if($('qid').value===q){result=d;draw()}}catch(e){$('msg').textContent=e.message}
}
$('qid').oninput=()=>{result=null;$('classes').replaceChildren();$('msg').textContent=''}
$('grade').onchange=$('samples').onchange=draw
document.querySelector('form').onsubmit=e=>{e.preventDefault();query()}
$('refresh').onclick=()=>{load();if(result)query()}
load()
const q=new URLSearchParams(location.search).get('q')
if(/^\d{6}$/.test(q)){$('qid').value=q;query()}
