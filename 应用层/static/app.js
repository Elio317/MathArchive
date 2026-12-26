'use strict'
const $=s=>document.querySelector(s), el=(tag,text)=>{let n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
const params=new URLSearchParams(location.search)
async function api(url,data){
 const res=await fetch(url,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
 const a=await res.json().catch(()=>({detail:'接口运行异常，请查看服务窗口'}))
 if(!res.ok)throw Error(a.detail||'请求失败')
 return a
}
const form=$('form'),home=el('a','← 首页')
home.href='/';home.style='display:block;margin-top:16px;color:#1769aa;text-align:center'
$('.container').append(home)
const warn=el('p');warn.style='color:#ac2020;white-space:pre-wrap;overflow-wrap:anywhere'
$('.container').append(warn)
window.onunhandledrejection=e=>{warn.textContent=e.reason.message;warn.scrollIntoView()}
function link(text,url){const a=el('a',text);a.href=url;return a}
if($('#question_id')){
 $('.result').hidden=true
 form.onsubmit=async e=>{
 e.preventDefault();warn.textContent='';$('.result').hidden=true
 const q=$('#question_id').value,rows=await api('/relations/'+q),body=$('tbody')
 body.replaceChildren()
 for(const r of rows){
 const tr=el('tr')
 for(const v of [q,link(r.lecture_no,'/group?id='+encodeURIComponent(r.lecture_no)),r.lecture_cat,r.lecture_name,r.block,r.position]){
 let td=el('td');td.append(v??'');tr.append(td)}
 body.append(tr)}
 $('.result p').textContent=q+' · '+rows.length+' 条讲义关系'
 $('.result').hidden=false
 }
}
if($('#pid')){
 const group=!!$('#mainForm'),pid=$('#pid')
 let readExtras=()=>({})
 const style=el('style','.exportOptions{border:1px solid #ddd;border-radius:6px;padding:12px;margin:14px 0}.exportOptions label{display:inline-flex;align-items:center;margin:4px 12px 4px 0;gap:4px;font-size:14px;font-weight:400}.exportOptions input[type=checkbox]{width:auto;height:auto;margin:0}.exportOptions input[type=number]{width:65px}.exportOptions summary{cursor:pointer}.exportOptions div{margin:8px 0}');document.head.append(style)
 if(!group){
 const linkRates=link('查看逐班正确率','/monitor')
 linkRates.onclick=()=>{linkRates.href='/monitor?q='+encodeURIComponent(pid.value)}
 pid.after(linkRates)}
 const box=el("div")
 let mistakeDates=null,mistakeSid=null
 if(group){
 const editor=el('details'),load=el('button','读取并编辑板块')
 load.type='button';editor.append(el('summary','板块与题序'),load,box)
 pid.after(editor)
 function part(title,qs){
 const row=el('div'),name=el('input'),ids=el('textarea')
 name.type='text';name.placeholder='板块名';name.value=title;ids.value=qs.join(',');ids.style='width:100%;height:5em'
 row.append(name,ids)
 for(const t of ['上移','下移','删除']){
 let a=el('button',t);a.type='button';a.style='width:auto;padding:4px 10px;margin:4px'
 a.onclick=()=>{if(t==='删除')row.remove();else if(t==='上移'&&row.previousElementSibling)row.previousElementSibling.before(row);else if(t==='下移'&&row.nextElementSibling)row.nextElementSibling.after(row)}
 row.append(a)}
 box.append(row)
 }
 const add=el('button','新增板块');add.type='button';add.onclick=()=>part('',[]);editor.append(add)
 const note=el('p');load.after(note)
 load.onclick=async()=>{
 let expr=pid.value,r
 note.textContent='正在读取…';warn.textContent=''
 try{r=await api('/draft',{expr})}catch(e){note.textContent=e.message;return}
 if(pid.value!==expr)return
 lectureId=expr.trim().toUpperCase();lectureTitle=r.title;fillTitle()
 box.replaceChildren();note.textContent=r.title+' '+r.issues.map(i=>i.message).join(' ')
 for(const p of r.parts)part(...p)
 }
 pid.oninput=()=>{box.replaceChildren();note.textContent=''}
 pid.value=params.get('id')||sessionStorage.getItem('import')||'';sessionStorage.removeItem('import')
 if(!params.has('id')&&pid.value.startsWith('{"mistakes":')){
 const {mistakes:pairs,sid}=JSON.parse(pid.value)
 mistakeSid=sid
 pid.value=pairs.map(([q])=>q).join(',')
 mistakeDates=Object.fromEntries(pairs)
 note.textContent='错题按最近失分日期从新到旧排列，同日按题号升序。勾选题号可同时显示日期。'
 }
 if(params.has('id')){editor.open=true;load.click()}
 }else{
 form.querySelector('[value=teacher]').checked=true
 }
 const descriptions={
 qid:['题号','在题序旁标出六位题库编号。'],
 source:['题目来源','显示题库登记的原始出处。'],
 tags:['题目标签','列出正式标签，过滤噪声标签。'],
 lecture_links:['对应讲义','列出直接收录本题的讲义编号和名称。'],
 goals:['题目对应教学目标','逐题列出目标编码及现有正文。'],
 remark:['备注','原资料中的补充说明。'],
 answer:['答案','整题或各小题的答案。'],
 solution:['解答','详细解题过程，与提示同栏。'],
 hint:['提示','解题思路，排在解答前。'],
 usage:['班级使用记录','按届别和年级列出使用过本题的班号，精简版仅列班级数。'],
 rate:['总体及年级正确率','总体按学生题日去重并排除异分，年级按班级观察原行统计。'],
 class_rates:['逐班正确率','班内同一学生同一天只计一次，标出跨班题日。各班不可相加。'],
 sections:['板块标题','保留例题、练习、作业等分组名称。'],
 lesson_goals:['讲义课时目标','卷首显示本讲原件中的课时目标。'],
 unit_goals:['讲义单元目标','卷首显示已核对的单元目标正文。'],
 basics:['双基梳理','保留原讲义的基础知识与图示。']}
 const extra=el('fieldset');extra.className='exportOptions'
 extra.append(el('legend','输出设置'))
 style.textContent+='.exportOptions [hidden],.radio-group [hidden]{display:none!important}.exportOptions .optionSet{display:grid;grid-template-columns:repeat(auto-fit,minmax(188px,1fr));gap:10px 14px;margin:10px 0 16px}.exportOptions .optionSet label{margin:0;align-items:flex-start;cursor:pointer}.optionSet input{margin-top:4px!important}.optionSet small{display:block;line-height:1.45;color:#536579;font-weight:400;margin-top:2px}.exportOptions h4{margin:12px 0 4px;font-size:14px;color:#284560}.exportOptions legend{padding:0 6px}.exportOptions fieldset{min-width:0}'
 const selects={},edited=new Set(),groups=[]
 for(const [title,keys] of [['题目信息',['qid','source','tags','lecture_links','goals']],['补充内容',['remark','answer','solution','hint']],['使用与统计',['usage','rate','class_rates']],['讲义结构',['sections','lesson_goals','unit_goals','basics']]]){
 const section=el('section'),grid=el('div');grid.className='optionSet'
 section.append(el('h4',title),grid);extra.append(section);groups.push(section)
 for(const k of keys){
 if(!group&&title==='讲义结构')continue
 const [label,help]=descriptions[k],l=el('label'),s=el('input'),desc=el('span',label)
 s.type='checkbox';s.value=k;s.onchange=()=>edited.add(k)
 desc.append(el('small',help));l.append(s,desc);grid.append(l);selects[k]=s
 }}
 const info=el('small');extra.append(info)
 const available=group?api('/intro-options'):Promise.resolve({})
 let intros={}
 function adapt(){
 const id=pid.value.trim().toUpperCase(),lecture=group&&/^[A-Z][0-9]{8}$/.test(id)
 const titled=[...box.querySelectorAll('input')].some(i=>i.value.trim())
 for(const [k,c] of Object.entries(selects)){
 let show=!c.disabled
 if(['lesson_goals','unit_goals','basics'].includes(k))show=show&&!!intros[id]?.includes(k)
 if(k==='sections')show=show&&(box.children.length?titled:lecture)
 c.parentElement.hidden=!show
 }
 for(const g of groups)g.hidden=!g.querySelector('label:not([hidden])')
 info.textContent=lecture&&!intros[id]?'当前讲义未提供已核验的卷首材料，仍可按题显示对应教学目标。':''
 const on=k=>selects[k].checked&&!selects[k].parentElement.hidden
 grades.hidden=!(on('rate')||on('class_rates'))
 if(group){
 const wrap=form.grade.parentElement
 wrap.hidden=!(on('usage')||on('class_rates'))
 wrap.style.display=wrap.hidden?'none':'block'
 }
 }
 pid.addEventListener('input',adapt);box.addEventListener('input',adapt)
 new MutationObserver(adapt).observe(box,{childList:true})
 extra.addEventListener('change',adapt)
 const grades=el('div');grades.append('正确率参考年级　')
 for(const g of ['高一','高二','高三']){
 const l=el('label'),c=el('input');c.type='checkbox';c.value=g;c.checked=g==='高三'
 l.append(c,g);grades.append(l)}
 const estimate=el('input'),estimateLabel=el('label')
 estimate.type='checkbox'
 estimateLabel.append(estimate,' 另列推定年级正确率（按订正日期，排除暑期、届别不明及异常题日）')
 grades.append(el('br'),estimateLabel)
 extra.append(grades)
 function setGrades(){estimateLabel.hidden=!selects.rate.checked;grades.querySelectorAll('input').forEach(c=>c.disabled=!selects.rate.checked&&!selects.class_rates.checked)}
 selects.class_rates.addEventListener('change',setGrades)
 selects.rate.addEventListener('change',setGrades)
 selects.usage.addEventListener('change',()=>{if(selects.usage.checked&&!edited.has('rate'))selects.rate.checked=true;setGrades()})
 const submit=form.querySelector('[type=submit]')
 async function defaults(){
 const ed=form.version.value;submit.disabled=true
 const keys=await api('/defaults/'+ed);intros=await available
 if(ed!==form.version.value)return
 for(const [k,s] of Object.entries(selects)){
 const locked=ed==='student'&&['remark','answer','solution','hint','usage','rate','class_rates'].includes(k)
 if(locked&&!s.disabled)s.saved=s.checked
 if(!edited.has(k))s.checked=keys.includes(k)
 else if(s.disabled&&!locked)s.checked=s.saved
 s.disabled=locked;if(locked)s.checked=false
 }
 setGrades();adapt();submit.disabled=false
 }
 form.onchange=e=>{if(e.target.name==='version')defaults()};defaults()
 const titleInput=el('input'),titleLabel=el('label','导出标题')
 titleInput.id='exportTitle';titleInput.type='text';titleInput.maxLength=120
 titleLabel.htmlFor=titleInput.id
 titleInput.placeholder='清空后恢复默认标题'
 extra.prepend(titleLabel,titleInput)
 let manual=false,titleTimer,lectureId='',lectureTitle=''
 function fillTitle(){
 clearTimeout(titleTimer)
 if(manual)return
 const id=pid.value.trim().toUpperCase()
 if(!group){titleInput.value='烤鸡市mj中学 题目'+(id?' '+id:'');return}
 if(!/^[A-Z][0-9]{8}$/.test(id)){titleInput.value=mistakeDates?'烤鸡市mj中学 错题集':'烤鸡市mj中学';return}
 titleInput.value=lectureId===id?lectureTitle:id
 if(lectureId!==id)titleTimer=setTimeout(async()=>{
 try{
 const draft=await api('/draft',{expr:id})
 if(pid.value.trim().toUpperCase()===id&&!manual){
 lectureId=id;lectureTitle=draft.title;titleInput.value=lectureTitle
 }
 }catch{} // 由读取板块或提交操作报告无效编号
 },300)
 }
 titleInput.oninput=()=>{manual=!!titleInput.value.trim()}
 titleInput.onblur=()=>{if(!manual)fillTitle()}
 pid.addEventListener('input',fillTitle)
 pid.addEventListener('change',fillTitle)
 fillTitle()
 const wm=el('div')
 wm.innerHTML='<label><input type="checkbox" id="wm" checked> 添加水印</label>文字<input type="text" id="wt" value="烤鸡市mj中学">字号 <input type="number" id="ws" value="16"> 颜色 <input type="color" id="wc"><br>透明度 <input type="number" step=".01" value=".08" id="wo"> 角度 <input type="number" id="wa" value="30"><select id="wp"><option value="center">居中</option><option value="top">顶部</option><option value="bottom">底部</option></select><label><input type="checkbox" checked id="wr">重复水印</label>'
 const more=el('details');more.append(el('summary','水印设置'),wm);extra.append(more);submit.before(extra)
 const bg=el('p','提交后可返回首页或继续操作，结果保留至关闭题库服务。');bg.style='font-size:14px;color:#526579;margin:12px 0';bg.append(' ',link('查看任务列表','/tasks'));submit.before(bg)
 if(group){submit.textContent='生成组卷';form.append(submit);submit.style.margin='12px 0'}
 readExtras=()=>{
 const d={fields:{},font_size:group?+form.font_scale.value:10,question_space_cm:group?+$('#space').value:0,page_per_question:group&&$('#seperatepage').checked,usage_filter:(group&&!form.grade.parentElement.hidden?form.grade.value:"").split(/[,，]/).map(x=>x.trim()).filter(Boolean)}
 if(manual)d.title=titleInput.value.trim()
 else if(mistakeDates&&!/^[A-Z][0-9]{8}$/i.test(pid.value.trim()))d.title='烤鸡市mj中学 错题集'
 for(const [k,s] of Object.entries(selects))d.fields[k]=!s.parentElement.hidden&&s.checked
 d.infer_grade=d.fields.rate&&estimate.checked
 d.grades=[...grades.querySelectorAll('input:checked')].filter(c=>c!==estimate).map(c=>c.value)
 if(d.fields.class_rates&&!d.grades.length)throw Error('请为逐班正确率至少选择一个年级')
 if(box.children.length)d.sections=[...box.children].map(row=>({title:row.firstChild.value,qids:row.querySelector('textarea').value.split(/[,，]/).map(q=>q.trim().padStart(6,'0'))}))
 if($('#wm').checked)d.watermark={enabled:true,text:$('#wt').value,size:+$('#ws').value,color:$('#wc').value,opacity:+$('#wo').value,angle:+$('#wa').value,position:$('#wp').value,repeat:$('#wr').checked}
 return d
 }
 form.onsubmit=async e=>{
 e.preventDefault();warn.textContent='';$('#loadingOverlay').style.display='flex'
 try{
 const key=await api('/build',{...(group?{expr:pid.value}:{qid:pid.value}),edition:form.version.value,...(mistakeDates&&!/^[A-Z][0-9]{8}$/i.test(pid.value.trim())?{mistake_dates:mistakeDates,mistake_sid:mistakeSid}:{}),...readExtras()})
 location.href='/result?key='+key+(group?'&group=1':'&q='+pid.value)
 }finally{$('#loadingOverlay').style.display='none'}
 }
}
if($('.generated')){
 const key=params.get('key'),group=params.has('group'),label=group?'组卷':params.get('q')+' 题目',url='/job/'+key+'/',out=$('.generated')
 document.title=$('h1').textContent=label+'生成结果'
 if(group){$('.back').href='/group';$('.back').textContent='← 返回组卷'}
 const notice=el('p','任务已在后台提交，可离开此页。')
 notice.style='margin:12px 0;line-height:1.8'
 notice.append(link('任务列表','/tasks'),'　',link('继续组卷','/group'),'　',link('返回首页','/'))
 out.before(notice)
 async function poll(){
 let r
 try{r=await api(url+'status')}catch(e){out.textContent='无法获取任务状态 · '+e.message+'，请检查服务后刷新页面';return}
 if(['queued','running'].includes(r.status)){
 out.replaceChildren(el('h2',r.status==='queued'?'正在排队':(r.progress||'正在读取资料…')))
 if(r.status==='running'){
 const match=r.progress?.match(/(\d+)\/(\d+) 题|整理题目 (\d+)\/(\d+)/)
 if(match){const bar=el('progress');bar.max=+(match[2]||match[4]);bar.value=+(match[1]||match[3]);bar.style.width='86%';out.append(bar)}
 out.append(el('p',r.elapsed==null?'当前服务仍是旧版本，请重新启动题库以启用详细进度。':'已运行 '+r.elapsed+' 秒 · 距上次进度变化 '+r.quiet+' 秒'))
 if(r.preflight?.length)out.append(el('p','资料预检发现 '+r.preflight.length+' 项需核对，已保留其他可用内容。涉及 '+[...new Set(r.preflight.map(i=>i.qid||i.field||i.message))].join('、')))
 if(r.quiet>=20)out.append(el('p','服务仍有响应，当前步骤暂未报告新进度。无需重复提交。'))
 }
 setTimeout(poll,500);return}
 notice.firstChild.textContent='本次结果保留至题库服务关闭。'
 if(r.status==='failed'){
 const [reason,...more]=r.message.split('\n')
 out.replaceChildren(el('h2','未生成可下载文件'),el('p',reason))
 if(more.length){const log=el('details');log.append(el('summary','查看技术详情'),el('pre',more.join('\n')));out.append(log)}
 if(!r.can_retry){out.append(el('p','旧任务没有保存题单，请返回重新提交。'));return}
 const retry=el('button','按原设置重试');retry.onclick=async()=>{retry.disabled=true;try{
 const k=await api('/retry/'+key,{});params.set('key',k);location.search=params.toString()
 }catch(e){retry.replaceWith(el('p',e.message))}}
 out.append(el('br'),retry);return}
 out.replaceChildren(el('h2',label+' PDF 文件生成完毕, 共 '+r.pages+' 页'))
 if(r.seconds)out.append(el('p','生成耗时 '+r.seconds+' 秒'))
 const edges=r.issues.filter(i=>i.code==='EDGE')
 if(edges.length)out.append(el('h2','请先检查打印范围 · 第 '+edges.map(i=>i.message.match(/\d+/)[0]).join('、')+' 页可能有内容被截断'))
 const details=(items,label)=>{
 if(!items.length)return
 const list=el('details');list.append(el('summary',label))
 for(const i of items)list.append(el('p',[i.qid,i.field,i.message].filter(Boolean).join(' ')))
 out.append(list)}
 const layout=r.issues.filter(i=>i.code==='LAYOUT'),fit=r.issues.filter(i=>i.code==='FIT')
 const recovered=r.issues.filter(i=>i.code==='RECOVERED')
 const alerts=r.issues.filter(i=>!['LAYOUT','FIT','RECOVERED'].includes(i.code))
 const missing=alerts.filter(i=>i.code!=='EDGE')
 if(missing.length)out.append(el('strong','请核对 '+missing.length+' 项资料 · '+[...new Set(missing.map(i=>[i.qid,i.field].filter(Boolean).join(' ')||i.message))].join('、')))
 details(recovered,'自动恢复记录 · '+recovered.length+' 项')
 details(alerts,alerts.length+' 项资料或打印提示')
 details([...fit,...layout],'排版详情 · '+layout.length+' 处超出正文边距 · '+fit.length+' 页已自动适配')
 out.append(link('下载生成的PDF文件',url+'main.pdf'),' ',link('下载完整TeX资源包',url+'tex.zip'),el('br'))
 for(let i=1;i<=r.pages;i++){let pic=el('img');pic.loading='lazy';pic.src=url+i;pic.alt='第 '+i+' 页';pic.style.cssText='display:block;width:100%;max-width:100%;height:auto;aspect-ratio:595.28/841.89';out.append(pic)}
 }
 poll()
}
