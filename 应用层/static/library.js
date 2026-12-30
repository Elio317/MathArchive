'use strict'
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)]
const P=new URLSearchParams(location.search),tab=P.get('tab')||'browse',q=P.get('q')
const title=$('#title'),tools=$('#tools'),out=$('#result'),dlg=$('dialog'),article=$('article')
const h=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const url=d=>'/library?'+new URLSearchParams(d),link=(text,path,cls='')=>'<a class="'+cls+'" href="'+h(path)+'">'+h(text)+'</a>'
const qlink=id=>link(id,url({q:id}),'mono'),pct=x=>x==null?'无样本':(x*100).toFixed(1)+'%'
const rate=r=>r.n?r.hits+'/'+r.n+' · '+pct(r.pct):'无样本'
const opt=(a,v)=>a.map(x=>'<option '+(x===v?'selected':'')+'>'+h(x)+'</option>').join('')
const panel=(t,x)=>'<section class="panel"><h2>'+h(t)+'</h2>'+x+'</section>'
const metrics=items=>'<div class="metrics">'+items.map(([k,v])=>'<div class="stat"><small>'+h(k)+'</small><b>'+h(v)+'</b></div>').join('')+'</div>'
const table=(heads,rows)=>!rows.length?'<small>暂无记录</small>':'<div class="scroll"><table><thead><tr>'+heads.map(x=>'<th>'+h(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
const bars=rows=>'<div class="bars">'+rows.map(([s,n])=>'<span>'+h(s)+'</span><i class="bar" style="width:'+n*100/Math.max(1,...rows.map(x=>x[1]))+'%"></i><b>'+n+'</b>').join('')+'</div>'
const button=(label,cmd,arg='',cls='')=>'<button type="button" class="'+cls+'" data-act="'+cmd+'" data-v="'+h(arg)+'">'+h(label)+'</button>'
const acts={},key='wiki-cart-v1',basket=()=>JSON.parse(localStorage.getItem(key)||'[]')
const showCount=()=>$('#basket').textContent='组卷篮　'+basket().flatMap(p=>p.qids).length
let timer,personal,cat
function toast(s){$('#toast').textContent=s;clearTimeout(timer);timer=setTimeout(()=>$('#toast').textContent='',4200)}
function popup(t,body){article.innerHTML='<h2>'+h(t)+'</h2>'+body;if(!dlg.open)dlg.showModal();dlg.scrollTop=0}
$('#close').onclick=()=>dlg.close()
async function api(name,d){
 const r=await fetch(name.startsWith('/')?name:'/api/library/'+name,d==null?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'服务暂不可用，请重试')
 return r.json()
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-act]');if(!b)return
 b.disabled=true
 try{await acts[b.dataset.act](b.dataset.v,b)}catch(err){if(dlg.open)alert(err.message);else toast(err.message)}finally{b.disabled=false}
})
function add(parts){
 let list=basket(),n=parts.flatMap(p=>p.qids).length
 if(!n)throw Error('请先选题')
 if(n+list.flatMap(p=>p.qids).length>5000)throw Error('组卷篮最多 5000 题次')
 for(let p of parts)if(p.qids.length)list.push({...p,origins:p.origins||p.qids.map(()=>'')})
 localStorage.setItem(key,JSON.stringify(list));showCount();toast('已加入 '+n+' 题次')
}
acts.add=q=>add([{title:'选题',qids:[q]}])
const catalog=()=>cat??=api(tab==='browse'?'catalog':'catalog?formal=true').catch(error=>{cat=null;throw error})
function head(t,sub=''){document.title=t+' · 题库';title.innerHTML='<h1>'+h(t)+'</h1>'+(sub?'<p class="mut">'+h(sub)+'</p>':'')}
function photo(id){return '<a class="fig" target="_blank" href="/image/'+id+'"><img class="photo" loading="lazy" alt="题号 '+id+' · 正式题图不可用" src="/image/'+id+'"></a>'}
function download(blob,name){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)}
async function refresh(){
 personal=await api('mine')
}
function favorite(ids){
 if(!ids.length)return toast('请先勾选题目')
 popup('收藏 '+ids.length+' 道题','<div class="row"><input id="folderName" class="grow" placeholder="选择或输入收藏夹名" maxlength="60" list="dirs"><datalist id="dirs">'+opt(Object.keys(personal.folders))+'</datalist>'+button('收藏','commitFav','','solid')+'</div>')
 $('#folderName').value=Object.keys(personal.folders)[0]||'我的收藏'
 acts.commitFav=async()=>{await api('save',{action:'folder',folder:$('#folderName').value,ids});dlg.close();await refresh();toast('已保存收藏');if(q)drawFolders()}
}
acts.fav=id=>favorite([id])
function drawFolders(){
 $('#folders').innerHTML=Object.entries(personal.folders).filter(([f,ids])=>ids.includes(q)).map(([f])=>link(f,url({folder:f}),'tag')+button('移出','unfav',f)).join(' ')
}
acts.unfav=async f=>{await api('save',{action:'folder',folder:f,ids:[q],remove:true});await refresh();drawFolders()}
const suggestions=[['lectures','讲义',x=>x.lecture_no+' '+x.lecture_name],['papers','试卷',x=>x.试卷名称],['tags','标签',x=>x.name],['goals','目标',x=>x.code+' '+(x.content||'')],['series','系列',x=>x.系列]]
let hits=[]
async function related(text){
 const c=await catalog(),s=text.toLowerCase()
 if(!$('#hits'))return
 hits=[]
 $('#hits').innerHTML=suggestions.map(([k,t,label])=>{
  const matches=c[k].filter(x=>k==='lectures'&&/^[a-z]\d*$/.test(s)?x.lecture_no.toLowerCase().startsWith(s):label(x).toLowerCase().includes(s))
  return matches.length?'<details '+(matches.length<=6?'open':'')+'><summary>'+t+' · '+matches.length+'</summary><div class="parts">'+matches.map(x=>button(label(x),'related',hits.push([k,x])-1,'tag')).join('')+'</div></details>':''
 }).join('')
}
acts.related=async i=>{
 const [k,x]=hits[i]
 if(k==='tags'||k==='goals'||k==='series')return location.href=url({tab,...(k==='tags'?{tag:x.name}:k==='goals'?{goal:x.code}:{series:x.系列,category:x.浏览分类})})
 await sourceList(k,x)
}
async function sourceList(k,x){
 const d=await api('/api/wiki/questions/'+k,x),name=x.lecture_no?x.lecture_no+' '+x.lecture_name:x.试卷名称
 const parts=d.parts.map(([title,qids])=>({title,qids,origins:qids.map(()=>x.lecture_no?name:'')}))
 popup(name,'<div class="row">'+button('按原序浏览','seeSource')+button('整份加入组卷篮','cartSource','','solid')+'</div>'+h((d.notes||[]).join(' '))+parts.map(p=>'<h3>'+h(p.title)+' · '+p.qids.length+'</h3><p>'+p.qids.map(qlink).join('　')+'</p>').join(''))
 acts.cartSource=()=>{add(parts);dlg.close()}
 acts.seeSource=()=>goSet(name,parts.flatMap(p=>p.qids))
}
function goSet(name,ids){const k=crypto.randomUUID();sessionStorage.setItem(k,JSON.stringify({name,ids}));location.href=url({set:k})}
function showMaterial(r){
 return Object.entries(r.materials).map(([k,m])=>{
 const notes=(m.flags||[]).join(' · ')
 return '<details><summary>'+h(k)+'　<small>'+h(m.source||m.reason||'暂无资料')+'</small></summary>'+
 (m.status==='ok'?(m.source==='TeX'?'<div class="typeset" data-src="/api/library/tex/'+r.qid+'/'+encodeURIComponent(k)+'/'+m.render+'"></div><details class="raw"><summary>查看 TeX 原文'+(m.version!=null?' · 版本 '+h(m.version):'')+(m.lines?.length?' · '+h(m.lines.join('–'))+' 行':'')+'</summary>'+m.parts.map(x=>'<pre>'+h(x)+'</pre>').join('')+'</details>':
 '<a class="btn" target="_blank" href="/api/library/pdf/'+r.qid+'/'+encodeURIComponent(k)+'">打开已核验 PDF</a>　'+h((m.segments||[]).map(x=>x.lecture).filter(Boolean).join('、'))):h(m.reason||'暂无'+k))+
 (m.scope?'<p>'+h(m.scope)+'</p>':'')+(notes?'<p class="warn">'+h(notes)+'</p>':'')+'</details>'
 }).join('')
}
async function renderTex(box){
 if(!box||box.dataset.state)return
 const path=box.dataset.src
 box.dataset.state='busy'
 box.setAttribute('aria-busy','true')
 box.textContent='本机 XeLaTeX 正在排版…'
 try{
  const {pages}=await api(path)
  const images=await Promise.all(Array.from({length:pages},async (_,i)=>{
   const image=new Image()
   image.src=path+'/'+(i+1)
   image.alt='已放行资料，第 '+(i+1)+' / '+pages+' 页'
   await image.decode()
   image.style.width=Math.ceil(image.naturalWidth*.63)+'px'
   return image
  }))
  box.replaceChildren(...images)
  box.dataset.state='ready'
 }catch(e){
  delete box.dataset.state
  box.textContent=(e.message||'未能加载排版结果')+'　'
  box.insertAdjacentHTML('beforeend',button('重新渲染','retryTex'))
 }finally{box.setAttribute('aria-busy','false')}
}
acts.retryTex=(_,btn)=>renderTex(btn.parentElement)
document.addEventListener('toggle',e=>{
 if(e.target.tagName==='DETAILS'&&e.target.open)renderTex(e.target.querySelector(':scope > .typeset'))
},true)
async function detail(){
 const [r]=await Promise.all([api('question/'+encodeURIComponent(q)),refresh()])
 const s=r.statistics,m=r.personal
 const day=s.rates.find(x=>x.口径==='确定题日')
 head('题目 '+q,r.source_display||'未登记来源')
 out.innerHTML='<div class="row">'+button('加入组卷篮','add',q,'solid')+button('收藏','fav',q)+link('单题排版与下载','/single?id='+q,'btn')+link('逐班与推定年级','/monitor?q='+q,'btn')+button('预览完整教师版','preview',q)+'</div><div id="folders"></div>'+
 '<div class="panel">'+photo(q)+'</div><div id="rendered"></div>'+
 metrics([['确定题日正确率',pct(day?.比率)],['满分 / 确定题日',day?day.分子+' / '+day.分母:'—'],['观察人数',s.counts?.distinct_sid??'—'],['冲突题日',day?.冲突题日??'—'],['使用班级',r.classes.length]])+
 '<details id="attempts"><summary>学生答题情况　<small>按姓名、学号、班级或得分状态查看</small></summary><div id="answers"></div></details>'+
 panel('补充资料','<p class="mut">展开栏目即可看排版结果。首次渲染会用几秒钟，教师题图可能含答案。</p>'+showMaterial(r))+
 panel('来源与知识点','<p>'+h(r.source_display||'暂无来源')+'</p>'+r.sources.map((x,i)=>x.试卷名称?button(x.试卷名称,'paper',i,'tag'):x.系列?link(x.系列,url({series:x.系列,category:x.浏览分类}),'tag'):'').join('')+
 '<p>直接标签　'+(r.tags.map(x=>link(x.name,url({tag:x.name}),'tag')).join('')||'暂无')+'</p>'+
 (r.goals.map(x=>'<p>'+link(x.goal_code,url({goal:x.goal_code}),'tag')+' '+h(x.content||x.status)+' '+(x.parent_code?link('上级 '+x.parent_code,url({goal:x.parent_code}),'tag'):'')+'</p>').join('')||'暂无目标'))+
 panel('对应讲义 · '+r.lectures.length,table(['讲义','类别','板块','位置','关系'],r.lectures.map((x,i)=>[button(x.lecture_no+' '+x.lecture_name,'lecture',i,'tag'),h(x.lecture_cat),h(x.block),h(x.position),x.direct_count?'直接':'相关'])))+
 '<details><summary>正确率口径、小题和年级</summary>'+table(['口径','分子','分母','比率','排除或归并'],s.rates.map(x=>[h(x.口径),x.分子,x.分母,pct(x.比率),x.排除或归并数]))+
 '<h3>原始小题 · 按数组位置</h3>'+table(['位置','满分','有效数','平均分'],s.subitems.map(x=>[x.sub_idx+1,x.full_cnt,x.valid_cnt,x.avg_score?.toFixed(4)??'—']))+
 '<h3>班级观察年级</h3>'+table(['年级','满分题日','可确定题日'],s.grades.map(x=>[h(x.grade),x.full_days,x.known_days]))+'</details>'+
 '<details><summary>班级使用记录 · '+r.classes.length+'</summary>'+r.classes.map(x=>link(x.class_name,url({class_name:x.class_name}),'tag')).join('')+'</details>'+
 panel('我的笔记','<label>个人评分 <select id="stars">'+opt([0,1,2,3,4,5],m.stars)+'</select> / 5</label><p>批注</p><textarea id="body" maxlength="8000">'+h(m.body)+'</textarea><p>勘误意见 · 仅本人可见，保留原文</p><textarea maxlength="8000" id="correct">'+h(m.correct)+'</textarea>'+button('保存笔记','note','','solid'))
 setupAnswers()
 drawFolders()
 acts.paper=i=>sourceList('papers',r.sources[i]);acts.lecture=i=>sourceList('lectures',r.lectures[i])
 acts.note=async()=>{await api('save',{action:'note',q,body:$('#body').value,correct:$('#correct').value,stars:+$('#stars').value});toast('笔记已保存')}
 await api('save',{action:'visit',q})
}
acts.preview=async id=>{
 const k=await api('/build',{qid:id,edition:'teacher',png:true})
 location.href='/result?key='+k+'&q='+id
}
function summary(d){
 return metrics([['题次',d.total],['不同题目',d.distinct],['有样本',d.known],['逐题平均正确率',pct(d.mean)]])
}
function analyze(d){
 return summary(d)+'<small>不同题目可重复选入。平均按有样本题次等权，分布区间左闭右开，最后一档含满分。</small>'+
 '<div class="grid">'+panel('正确率分布',bars(d.bins.map((n,i)=>[i*20+'–'+(i+1)*20+'%',n]).concat([['无样本',d.total-d.known]])))+
 panel('直接标签 · 按不同题号',Object.entries(d.tags||{}).sort((a,b)=>b[1]-a[1]).slice(0,30).map(([name,n])=>link(name+' '+n,url({tab,tag:name}),'tag')).join('')||'暂无标签')+'</div>'+
 (Object.keys(d.repeated).length?panel('重复题号',Object.entries(d.repeated).map(([id,n])=>qlink(id)+' × '+n).join('　')):'')
}
let chosen=new Set(),offset=0,current,serial=0,mode=localStorage.getItem('libMode')||'题图',filter={},scopeName=''
function checkCount(){
 if($('#picked'))$('#picked').textContent='已选 '+chosen.size+' 题'
 for(const c of all('.choice'))c.checked=chosen.has(c.value)
}
function cards(){
 const rows=current.items
 const check=r=>'<input type="checkbox" class="choice" aria-label="选择 '+r.qid+'" value="'+r.qid+'">'
 if(mode==='列表')$('#cards').innerHTML=table(['选','题号','题目预览','出处','正确率','班级数'],rows.map(r=>[check(r),qlink(r.qid),h(r.content),h(r.source),rate(r),r.uses]))
 else $('#cards').innerHTML='<div class="'+(mode==='题图'?'cards':'stream')+'">'+rows.map(r=>'<div class="tile"><div class="row">'+check(r)+qlink(r.qid)+'<small class="grow">'+h(r.source)+'</small></div>'+photo(r.qid)+'<div class="row"><small class="grow">'+rate(r)+'　'+r.uses+' 班</small>'+button('资料','materials',r.qid)+button('收藏','fav',r.qid)+button('＋ 组卷','add',r.qid)+'</div></div>').join('')+'</div>'
 all('.choice').forEach(c=>c.onchange=()=>{if(c.checked)chosen.add(c.value);else chosen.delete(c.value);checkCount()})
 checkCount()
}
acts.materials=async id=>{
 const r=await api('question/'+id)
 popup('题目 '+id,photo(id)+showMaterial(r)+link('题目详情',url({q:id}),'btn')+' '+button('预览完整教师版','preview',id))
}
async function load(n=0){
 const k=++serial
 out.innerHTML='<p>正在读取题库…</p>'
 const data=await api('browse',{...filter,offset:n,analysis:tab==='study'})
 if(k!==serial)return
 current=data;offset=n
 const page=Math.floor(n/30)+1,stop=Math.ceil(data.total/30)
 const nav=()=>'<div class="row">'+(page>1?button('上一页','page',n-30):'')+'<small>第 '+page+' / '+stop+' 页</small>'+(page<stop?button('下一页','page',n+30):'')+'</div>'
 out.innerHTML=(tab==='study'?analyze(data):summary(data))+
 (data.relations?.length?panel('同题共现的直接标签',data.relations.map(x=>link(x.name+' · '+x.n,url({tab,tag:x.name}),'tag')).join('')+'<p class="mut">按全库共现题数排序，不代表先修关系。</p>'):'')+
 (data.total?'<div class="row between">'+nav()+'<div>'+['题图','列表','连续阅读'].map(x=>button(x,'mode',x,mode===x?'on':'')).join(' ')+'</div></div>'+
 '<div class="row stick"><strong id="picked"></strong>'+button('选本页','pageSelect')+button('全选结果','pickAll')+button('清空选择','clear')+button('收藏所选','favorites')+button('加入组卷篮','cart','','solid')+'</div><div id="cards"></div>'+nav():'<div class="empty">当前条件没有匹配题目。可查看上方目录或调整筛选。</div>')
 if(data.total)cards()
}
acts.mode=(v,b)=>{mode=v;localStorage.setItem('libMode',v);all('[data-act=mode]').forEach(x=>x.classList.toggle('on',x===b));cards()}
acts.page=n=>{out.scrollIntoView();return load(+n)}
acts.pageSelect=()=>{current.items.forEach(x=>chosen.add(x.qid));checkCount()}
acts.clear=()=>{chosen.clear();checkCount()}
acts.pickAll=async()=>{
 if(current.total>5000)throw Error('选题上限 5000，请缩小范围')
 const d=await api('browse',{...filter,all:true});chosen=new Set(d.ids);checkCount()
}
acts.cart=()=>{add([{title:scopeName||filter.tag||'选题',qids:[...chosen]}]);acts.clear()}
acts.favorites=()=>favorite([...chosen])
async function browser(){
 const params=Object.fromEntries(P)
 let extra={}
 if(P.has('set')){
  const obj=JSON.parse(sessionStorage.getItem(P.get('set'))||'null')
  if(!obj)throw Error('此临时题单已过期，请从原入口重新打开')
  extra={ids:obj.ids,keep:true};scopeName=obj.name
 }else if(P.get('from')==='filter'){
  const s=sessionStorage.getItem('libraryFilter')
  if(!s)throw Error('请先执行题库筛选')
  const ids=[]
  for(const part of s.split(',')){
   const [lo,hi=lo]=part.split(':').map(Number)
   if(!(lo>=0&&hi>=lo&&hi<1000000)||hi-lo+ids.length>99999)throw Error('筛选范围无效')
   for(let i=lo;i<=hi;i++)ids.push(String(i).padStart(6,'0'))
  }
  extra={ids};scopeName='筛选结果'
 }else if(P.has('folder')){scopeName=P.get('folder');extra={ids:personal.folders[scopeName]||[],keep:true}}
 else if(P.has('history')){scopeName='最近浏览';extra={ids:personal.history,keep:true}}
 for(const k of ['series','category','unit'])if(params[k]){extra[k]=params[k];scopeName=params[k]}
 if(params.preset)Object.assign(params,personal.presets.find(p=>p.title===params.preset)?.data||{})
 const restore=history.state?.lib
 if(restore)Object.assign(params,restore.form)
 const study=tab==='study'
 head(scopeName||(study?'统计研究':'题库浏览'),study?'选择同一口径比较题目。班级使用表示有使用关系，不代表每位学生均作答。':'点题号看详情，点题图看原图。教师题图可能含答案。')
 $('#query').value=params.text||''
 tools.innerHTML='<div id="hits"></div><form class="panel" id="filter"><div class="row">'+
 [['tag','直接标签'],['goal','目标编号'],['lecture','讲义编号'],['class_name','使用班级'],['exclude','排除使用班级']].map(([k,t])=>'<input style="width:168px" placeholder="'+t+'" aria-label="'+t+'" name="'+k+'" value="'+h(params[k])+'" list="d'+(k==='exclude'?'class_name':k)+'">').join('')+
 '</div><div class="row"><select name="metric">'+opt(['确定题日','首次确定','最近确定','成绩版本','原行整题'],params.metric)+'</select>正确率 % '+
 ['low','high','minimum'].map((k,i)=>(['','至','最少样本'][i])+' <input type="number" step="'+(i===2?'1':'any')+'" min="0" required name="'+k+'" class="short" value="'+h(params[k]??[0,100,0][i])+'">').join('')+
 '<select name="order">'+opt(['编号','倒序','正确率升序','正确率降序','使用班级','样本量'],params.order)+'</select><button class="solid">应用</button>'+link('重置',url({tab}))+button('保存筛选','preset')+'</div><small>数值筛选排除无样本题。题号搜索默认精确匹配。</small> <label><input type="checkbox" name="partial" '+(params.partial?'checked':'')+'>题号部分匹配</label></form><div id="lists"></div>'
 const form=$('#filter')
 function read(){return {...Object.fromEntries(new FormData(form)),text:$('#query').value.trim()}}
 function update(){filter={...extra,...read()};if(filter.order!=='编号')filter.keep=false;chosen.clear();if(filter.lecture)filter.lecture=filter.lecture.toUpperCase()}
 form.onsubmit=e=>{e.preventDefault();update();load().catch(e=>out.textContent=e.message)}
 acts.preset=async()=>{const name=prompt('保存当前条件为（仅保存表单和搜索文字）');if(!name)return;if(personal.presets.some(p=>p.title===name)&&!confirm('替换同名筛选条件？'))return;await api('save',{action:'preset',title:name,data:read()});toast('已存至我的收藏')}
 // Materialize only the list being used. Regular browsing needs no full catalog.
 const lists={dtag:['tags','name'],dgoal:['goals','code'],dlecture:['lectures','lecture_no'],dclass_name:['classes','class_name']}
 form.addEventListener('focusin',async event=>{
  const id=event.target.getAttribute('list')
  if(!id||!lists[id]||document.getElementById(id))return
  const c=await catalog(),[key,label]=lists[id]
  if(!document.getElementById(id)){
   const list=document.createElement('datalist')
   list.id=id;list.innerHTML=opt(c[key].map(x=>x[label]));$('#lists').append(list)
  }
 })
 update();if(filter.text)related(filter.text)
 if(restore)chosen=new Set(restore.ids)
 await load(restore?.offset||0)
 if(restore)scrollTo(0,restore.y)
 function remember(){
  const {ids,keep,...form}=filter
  history.replaceState({lib:{form,ids:[...chosen],offset,y:scrollY}},'')
 }
 document.addEventListener('click',e=>{if(e.target.closest('a'))remember()},true)
 window.addEventListener('pagehide',remember)
}
function toGroup(doc){
 sessionStorage.setItem('wikiExport',JSON.stringify(doc.sections.map(x=>({...x,origins:x.qids.map(()=>doc.title)}))))
 sessionStorage.setItem('libraryOptions',JSON.stringify(doc.options||{}))
 location.href='/group?wiki=1&saved=1'
}
function stored(i){
 const r=personal.drafts[+i];return api('draft/'+r.id+'/'+r.rev)
}
function savePaper(doc,id,rev){
 return api('save',{action:'draft',...doc,id,rev:rev||0})
}
async function mine(){
 head(tab==='favorites'?'我的收藏':'我的试卷',tab==='favorites'?'收藏、筛选和批注保存在本机。':'保存题单和排版设置，或对比不同版本。已生成的文件请在任务列表下载。')
 const ds=personal.drafts,seen=new Set()
 const versions=ds.map((v,i)=>{
  if(seen.has(v.id))return ''
  seen.add(v.id)
  return '<details><summary>'+h(v.title)+'　<small>第 '+v.rev+' 版 · '+v.at+'</small></summary>'+ds.map((r,j)=>r.id!==v.id?'':'<div class="row"><span class="grow">v'+r.rev+'　'+h(r.title)+' · '+r.at+'</span>'+button('查看','doc',j)+button('编辑与排版','edit',j)+button('复制','copy',j)+button('导出','export',j)+'</div>').join('')+'</details>'
 }).join('')
 const pick=ds.map((r,i)=>'<option value="'+i+'">'+h(r.title)+' · v'+r.rev+'</option>').join('')
 const parts=basket().filter(p=>p.qids.length)
 const papers=panel('当前组卷篮 · '+parts.flatMap(x=>x.qids).length+' 题次','<div class="row"><input class="grow" id="paperTitle" maxlength="120" placeholder="试卷名称">'+button('保存为新卷','saveCart','','solid')+link('调整板块与题序','/wiki#cart','btn')+'</div><div id="analysis"></div>')+
 panel('试卷与历史版本','<div class="row"><label>导入题单 <input type="file" id="upload" accept=".json"></label>'+button('备份个人数据库','backup')+'</div>'+(versions||'<p class="mut">还没有保存的试卷。可在这里存题单，也可以在组卷页保存排版选项。</p>')+(ds.length>1?'<div class="row"><select id="one">'+pick+'</select><select id="two">'+pick+'</select>'+button('对比两卷','compare')+'</div>':''))
 const favorites=panel('收藏夹',Object.entries(personal.folders).map(([f,ids])=>link(f+' · '+ids.length,url({folder:f}),'tag')).join('')||'浏览题目时点击收藏即可创建。')+
 panel('常用筛选',personal.presets.map((r,i)=>link(r.title,url({preset:r.title}),'tag')+button('移除','forget',i)).join(' ')||'在浏览器保存常用条件。')+
 panel('批注与勘误',table(['题号','评分','批注','勘误'],personal.notes.map(r=>[qlink(r.q),'★'.repeat(r.stars),h(r.body),h(r.correct)])))+
 panel('最近浏览',personal.history.slice(0,30).map(qlink).join('　')+'<div class="row">'+link('浏览记录',url({history:1}))+button('清除浏览记录','clean')+'</div>')
 if(tab==='favorites'){out.innerHTML=favorites;return}
 out.innerHTML=papers
 if($('#two'))$('#two').selectedIndex=1
 const origin=new Set(parts.flatMap(p=>p.qids.map((_,j)=>p.origins?.[j]||'')))
 if(origin.size===1)$('#paperTitle').value=[...origin][0]
 acts.saveCart=async()=>{
  if(JSON.stringify(parts)!==JSON.stringify(basket().filter(p=>p.qids.length)))throw Error('组卷篮已更新，请刷新后保存')
  await savePaper({title:$('#paperTitle').value,sections:parts});location.reload()
 }
 $('#upload').onchange=async e=>{
  try{
   const f=e.target.files[0];if(!f)return
   if(f.size>480000)throw Error('文件过大')
   const doc=JSON.parse(await f.text())
   if(!Array.isArray(doc.sections)||!doc.sections.every(x=>typeof x.title==='string'&&Array.isArray(x.qids)&&x.qids.every(id=>typeof id==='string'&&/^\d{6}$/.test(id))))throw Error('不是有效题单')
   if(!confirm('导入为独立新卷？只导入标题、板块和题号，排版使用本机默认设置。'))return
   const ids=doc.sections.flatMap(p=>p.qids)
   const result=await api('browse',{ids,keep:true})
   if(result.total!==ids.length)throw Error('题单含本地不存在的题号')
   await savePaper({title:doc.title,sections:doc.sections});location.reload()
  }catch(err){toast(err.message)}
 }
 if(parts.length)$('#analysis').innerHTML=analyze(await api('browse',{ids:parts.flatMap(p=>p.qids),keep:true,analysis:true}))
}
acts.backup=async()=>{
 const res=await fetch('/api/library/backup',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})
 if(!res.ok)throw Error('未能备份，请重试')
 download(await res.blob(),'个人数据_'+new Date().toISOString().slice(0,10)+'.sqlite')
}
acts.doc=async i=>{
 const d=await stored(i)
 const data=await api('browse',{ids:d.sections.flatMap(p=>p.qids),keep:true,analysis:true})
 popup(d.title,analyze(data)+button('按题序浏览','seeSource')+button('追加到组卷篮','cartSource')+d.sections.map(p=>'<p>'+h(p.title)+'　'+p.qids.map(qlink).join('　')+'</p>').join(''))
 acts.seeSource=()=>goSet(d.title,d.sections.flatMap(p=>p.qids))
 acts.cartSource=()=>{add(d.sections);dlg.close()}
}
acts.edit=async i=>{
 const d=await stored(i),v=personal.drafts[i]
 sessionStorage.setItem('paperRef',JSON.stringify({id:v.id,rev:personal.drafts.find(x=>x.id===v.id).rev}))
 toGroup(d)
}
acts.copy=async i=>{const d=await stored(i),t=prompt('新试卷名',d.title+' 副本');if(t){await savePaper({...d,title:t});location.reload()}}
acts.export=async i=>{
 const {title,sections}=await stored(i)
 download(new Blob([JSON.stringify({title,sections},null,2)],{type:'application/json'}),title+'.json')
}
acts.compare=async()=>{
 const [a,b]=await Promise.all([stored($('#one').value),stored($('#two').value)])
 const ids=d=>d.sections.flatMap(p=>p.qids),x=ids(a),y=ids(b)
 const counts=v=>{let m=new Map();for(const i of v)m.set(i,(m.get(i)||0)+1);return m}
 const l=counts(x),r=counts(y),set=[...new Set([...x,...y])]
 popup('试卷对比',metrics([['甲卷题次',x.length],['乙卷题次',y.length],['共有不同题',set.filter(id=>l.has(id)&&r.has(id)).length],['同位置相同',x.filter((v,i)=>v===y[i]).length]])+
 table(['题号',h(a.title),h(b.title),'题次增减'],set.map(id=>[qlink(id),l.get(id)||0,r.get(id)||0,(r.get(id)||0)-(l.get(id)||0)])))
}
acts.forget=async i=>{await api('save',{action:'preset',title:personal.presets[i].title,remove:true});location.reload()}
acts.clean=async()=>{if(confirm('清除本机最近浏览记录？')){await api('save',{action:'clearHistory'});location.reload()}}

async function student(){
 head('学生学习档案','内置学生和成绩均为虚构数据。仅本机查询。按订正记录中的题日与题号汇总，班级观察不代表实际学籍，未见记录不判为缺交。')
 tools.innerHTML='<form id="student" class="row"><input id="name" placeholder="姓名或学号，如安柏" required maxlength="32"><button class="solid">查询</button></form><div id="people"></div>'
 out.innerHTML=''
 let ticket=0,people=[],text=''
 $('#student').onsubmit=e=>{e.preventDefault();text=$('#name').value.trim();acts.people(0).catch(e=>toast(e.message))}
 $('#name').oninput=()=>{ticket++;$('#people').replaceChildren();out.replaceChildren()}
 acts.people=async n=>{
  const id=++ticket
  const r=await api('/students',{text,offset:+n})
  if(id!==ticket)return
  if(!+n){people=[];out.replaceChildren()}
  people.push(...r.items)
  $('#people').innerHTML=people.map((s,i)=>button(s.names.join('/')+' · '+s.sid+(s.duplicate?' · 同名，核对学号':''),'profile',i,'tag')).join('')+(r.next!==null?button('更多','people',r.next):'')||(people.length?'':'未找到记录')
 }
 acts.profile=async i=>{
  const id=++ticket,who=people[i];out.textContent='正在读取档案…'
  const {student:s,wrong:items,topics}=await api('profile',{sid:who.sid})
  if(id!==ticket)return
  const a=s.stat||{},d=s.days||{}
  out.innerHTML=panel(who.names.join(' / ')+' · '+who.sid,h(s.first_date)+' — '+h(s.last_date)+'　'+h(who.classes.join('、'))+
  metrics([['不同题目',s.distinct_qid],['做题日期',s.distinct_date],['学生题日',a.distinct_qid_date],['冲突题日',a.conflict_qid_date],['历史失分题',items.length],['最后失分后全对',items.filter(x=>x.after_last).length],['多日失分',items.filter(x=>x.wrong_date_count>1).length]])+
  bars([['全对题日',d.full_days],['全错题日',d.wrong_days],['部分题日',d.part_days],['中间状态',d.mid_days],['冲突',d.conflict_days],['不完整',d.incomplete_days]].filter(x=>x[1]!=null)))+
  '<details><summary>直接标签分析 · '+topics.length+'</summary><p>一道题可有多个标签，题数不能跨行相加。失分率按曾失分的不同题目计算。</p>'+table(['标签','做过','曾失分','曾失分占比','最后失分后全对'],topics.map(t=>[button(t.name,'topic',t.name,'tag'),t.n,t.losses,pct(t.losses/t.n),t.recovered]))+'</details>'+
  panel('错题复习','<div class="row"><select id="kind">'+opt(['全部历史错题','最后失分后未见全对','最后失分后已全对','多日失分','全库正确率 ≥ 80% 且至少 20 题日'])+'</select><label>最近失分起 <input id="since" type="date"></label><input id="topic" placeholder="直接标签（点击上表）" readonly>'+button('不限标签','topic')+'</div><div class="row"><b id="amount"></b>'+button('全选匹配','mark')+button('清空选择','unmark')+button('组卷 · 带日期','mistake','','solid')+'</div><div id="errors"></div>')
  let subset=items,tagset=null
  function render(){
   const k=$('#kind').selectedIndex
   subset=items.filter(x=>(!tagset||tagset.has(x.qid))&&(!$('#since').value||x.last_wrong_date>=$('#since').value)&&[true,!x.after_last,!!x.after_last,x.wrong_date_count>1,x.pct>=.8&&x.n>=20][k])
   $('#amount').textContent=subset.length+' 题'
   $('#errors').innerHTML=table(['选','题号','最近失分','失分天数','之后全对','确定题日正确率','预览'],subset.map((x,j)=>['<input type="checkbox" class="err" value="'+j+'">','<a class="mono" target="_blank" rel="noopener" href="'+url({q:x.qid})+'">'+h(x.qid)+'</a>',h(x.last_wrong_date),x.wrong_date_count,x.after_last?'是':'未见',pct(x.pct),h(x.content)]))
  }
  acts.topic=async name=>{tagset=name?new Set((await api('browse',{tag:name,all:true})).ids):null;$('#topic').value=name;render()}
  acts.mark=()=>all('.err').forEach(x=>x.checked=true);acts.unmark=()=>all('.err').forEach(x=>x.checked=false)
  acts.mistake=()=>{
   const mistakes=all('.err:checked').map(x=>subset[x.value]).map(x=>[x.qid,x.last_wrong_date])
   if(!mistakes.length)throw Error('请先勾选错题')
   sessionStorage.setItem('import',JSON.stringify({mistakes,sid:who.sid}));location.href='/group?from=student'
  }
  $('#kind').onchange=$('#since').onchange=render;render()
 }
 window.addEventListener('pagehide',()=>{ticket++;people=[];out.replaceChildren();$('#people').replaceChildren();$('#name').value=''})
}
async function smart(){
 head('智能组卷','每个板块独立设置题量、正确率和选题条件。板块之间不重复选题，排除无样本、缺图和组卷篮中的题。')
 const c=await catalog()
 const fields={
 tag:['直接标签',c.tags.map(x=>[x.name,x.level_path])],
 tree:['标签及下级',c.tags.map(x=>[x.name,x.level_path])],
 text:['题目预览',null,'输入预览中的文字'],
 source:['原始出处',null,'例如 闵行区二模'],
 series:['来源系列',c.series.map(x=>[x.系列])],
 category:['来源分类',[...new Set(c.series.map(x=>x.浏览分类))].map(v=>[v])],
 paper:['试卷',c.papers.map(x=>[x.pick])],
 lecture:['讲义',c.lectures.map(x=>[x.pick])],
 goal:['教学目标',c.goals.map(x=>[x.code,x.content])],
 goalTree:['目标及下级',c.goals.map(x=>[x.code,x.content])],
 unit:['单元',[...new Set(c.goals.map(x=>x.unit_no).filter(Boolean))].sort().map(v=>[v])],
 class_name:['使用班级',c.classes.map(x=>[x.class_name])],
 ids:['题号范围',null,'例如 1:50,68,150'],
 folder:['收藏夹',Object.keys(personal.folders).map(v=>[v])]
 }
 const kinds=Object.entries(fields).map(([k,[name]])=>'<option value="'+k+'">'+name+'</option>').join('')
 tools.innerHTML='<div id="ruleLists"></div><div class="row between"><h2>板块与配额</h2>'+button('＋ 添加板块','newGroup')+'</div><div id="groups"></div>'+
 panel('整卷要求','<div class="row"><label>最少题日 <input id="min" class="short" type="number" min="1" value="20"></label><label>目标平均 % <input id="target" type="number" class="short" min="0" max="100" placeholder="可选"></label><label>排除已用班级 <select id="omit"><option value="">不排除</option>'+opt(c.classes.map(x=>x.class_name))+'</select></label><input id="seed" placeholder="随机种子（可留空）" maxlength="50"></div>'+
 '<div class="row">须有资料 '+['备注','答案','解答','提示'].map((x,j)=>'<label><input class="kind" id="'+['remark','ans','sol','hint'][j]+'" type="checkbox" value="'+x+'">'+x+'</label>').join('')+'<label><input id="hash" type="checkbox" checked>排除相同题图文件</label></div>'+
 '<div class="row">'+button('开始选题','pick','','solid')+button('保留锁定题重抽','pick','again')+'<span id="pickmsg" class="mut">每次最多 100 题 · 多条件取交集，排除项从结果中扣除</span></div>')
 out.innerHTML=''
 let old=[],last='',resultInfo=null
 function addRule(box){
  box.insertAdjacentHTML('beforeend','<div class="row rule"><select aria-label="包含或排除" class="op"><option>包含</option><option>排除</option></select><select class="field" aria-label="条件类型"><option value="">不限范围</option>'+kinds+'</select><input class="value grow" aria-label="条件值" maxlength="240">'+button('移除条件','removeRule')+'</div>')
  const el=box.lastChild,f=el.querySelector('.field'),v=el.querySelector('.value')
  f.onchange=()=>{
   v.value='';v.hidden=!f.value;v.removeAttribute('list');el.querySelector('.op').hidden=!f.value
   if(!f.value)return
   const [name,rows,tip]=fields[f.value],id='suggest-'+f.value
   v.maxLength=f.value==='ids'?500:240
   v.placeholder=tip||(rows.length?'输入或选择'+name:'请先创建收藏夹')
   if(!rows)return
   if(!document.getElementById(id))$('#ruleLists').insertAdjacentHTML('beforeend','<datalist id="'+id+'">'+rows.map(([t,d])=>'<option value="'+h(t)+'">'+h(d||'')+'</option>').join('')+'</datalist>')
   v.setAttribute('list',id)
  }
  f.onchange()
 }
 function group(low,high,count){
  $('#groups').insertAdjacentHTML('beforeend','<section class="panel quota"><div class="row"><input class="grow label" placeholder="板块名（可选）" maxlength="80">正确率 % <input type="number" aria-label="最低正确率" class="short lo" value="'+low+'">至<input type="number" class="short hi" aria-label="最高正确率" value="'+high+'">题数<input type="number" class="short num" aria-label="题数" value="'+count+'">'+button('删除板块','removeGroup')+'</div><div class="rules"></div>'+button('＋ 添加条件','newRule')+'</section>')
  addRule($('#groups').lastChild.querySelector('.rules'))
 }
 acts.newRule=(_,b)=>{const box=b.closest('.quota').querySelector('.rules');if(box.childElementCount>=12)throw Error('每组最多 12 个条件');addRule(box)}
 acts.removeRule=(_,b)=>b.closest('.rule').remove()
 acts.newGroup=()=>{if(all('.quota').length>=20)throw Error('最多 20 个板块');group(0,100,5)}
 acts.removeGroup=(_,b)=>{if(all('.quota').length===1)throw Error('至少需要一个板块');b.closest('.quota').remove()}
 const saved=history.state?.smart
 if(saved){
  for(const g of saved.groups){
   group(g.low,g.high,g.count)
   const row=$('#groups').lastChild,box=row.querySelector('.rules')
   row.querySelector('.label').value=g.title
   box.replaceChildren()
   for(const x of g.rules){
    addRule(box)
    const el=box.lastChild,field=el.querySelector('.field')
    field.value=x.field;field.onchange()
    el.querySelector('.value').value=x.value
    el.querySelector('.op').selectedIndex=x.op
   }
  }
  for(const [k,v] of Object.entries(saved.controls)){
   const el=document.getElementById(k)
   if(el)el[el.type==='checkbox'?'checked':'value']=v
  }
  old=saved.old;last=saved.last;resultInfo=saved.info
  if(resultInfo)drawPicked(saved.locks)
  scrollTo(0,saved.y)
 }else{group(75,100,3);group(40,75,6);group(0,40,3)}
 function rememberSmart(){
  const groups=all('.quota').map(row=>{
   const val=s=>row.querySelector(s).value
   const rules=[...row.querySelectorAll('.rule')].map(el=>({field:el.querySelector('.field').value,value:el.querySelector('.value').value,op:el.querySelector('.op').selectedIndex}))
   return {title:val('.label'),low:val('.lo'),high:val('.hi'),count:val('.num'),rules}
  })
  const controls=Object.fromEntries(all('#tools input[id],#tools select[id]').map(el=>[el.id,el.type==='checkbox'?el.checked:el.value]))
  const locks=all('[id^=lock]:checked').map(el=>el.id.slice(4))
  history.replaceState({smart:{groups,controls,locks,old,last,info:resultInfo,y:scrollY}},'')
 }
 document.addEventListener('click',e=>{if(e.target.closest('a'))rememberSmart()},true)
 window.addEventListener('pagehide',rememberSmart)
 acts.pick=async again=>{
  const groups=all('.quota').map(row=>{
   const rules=[...row.querySelectorAll('.rule')].map(el=>({field:el.querySelector('.field').value,value:el.querySelector('.value').value.trim(),exclude:el.querySelector('.op').selectedIndex===1})).filter(x=>x.field)
   if(rules.some(x=>!x.value))throw Error('请填写选题条件，或将该行切回不限范围')
   return {title:row.querySelector('.label').value.trim(),rules,low:row.querySelector('.lo').value,high:row.querySelector('.hi').value,count:row.querySelector('.num').value}
  })
  const avoid=basket().flatMap(p=>p.qids)
  let data={groups,target:$('#target').value,exclude:$('#omit').value,minimum:$('#min').value,dedup:$('#hash').checked,...Object.fromEntries(all('.kind').map(c=>[c.value,c.checked]))}
  if(!/^\d+$/.test(data.minimum)||+data.minimum<1)throw Error('最少题日应为正整数')
  const sig=JSON.stringify([data,avoid])
  if(again&&!old.length)throw Error('请先点击开始选题')
  if(again&&last!==sig)throw Error('规则或组卷篮已改变，请重新开始选题')
  const kept=groups.map((g,i)=>again?old[i].items.filter(x=>$('#lock'+x.qid).checked):[])
  if(groups.some(g=>!Number.isInteger(+g.count)||+g.count<1||!g.low||!g.high))throw Error('请完整填写每组区间和正整数题数')
  const pending=groups.map((g,i)=>({...g,count:+g.count-kept[i].length})).filter(g=>g.count!==0)
  if(!pending.length)throw Error('请设置题量或取消部分锁定')
  data={...data,groups:pending,locked:kept.flat().map(x=>x.qid),avoid:avoid.concat(kept.flat().map(x=>x.qid)),seed:again?'':$('#seed').value}
  $('#pickmsg').textContent='正在核对配额、题图和资料…'
  const buttons=all('#tools button,#tools input,#tools select,#result input,#result button')
  buttons.forEach(x=>x.disabled=true)
  let res
  try{res=await api('pick',data)}finally{buttons.forEach(x=>x.disabled=false);$('#pickmsg').textContent=''}
  last=sig
  old=groups.map((g,i)=>{
   let p=+g.count===kept[i].length?{title:old[i].title,items:[],available:0}:res.parts.shift()
   return {...p,items:kept[i].concat(p.items),count:+g.count}
  })
  resultInfo={target:data.target,seed:res.seed,limited:res.limited}
  drawPicked(kept.flat().map(x=>x.qid))
 }
 function drawPicked(locks){
  const chosen=old.flatMap(p=>p.items),res=resultInfo,data=resultInfo
  out.innerHTML=metrics([['实际抽取',chosen.length],['目标题量',old.reduce((a,x)=>a+Number(x.count),0)],['平均正确率',pct(chosen.length?chosen.reduce((a,x)=>a+x.pct,0)/chosen.length:null)]])+
  (data.target!==''?'<p>目标平均 '+h(data.target)+'% · 在各组范围内尽量接近，按上方实际值验收。</p>':'')+'<p class="mut">本次种子 '+h(res.seed)+' · 先匹配候选少的板块，区间包含两端。勾选题号锁定，重抽时锁定题置于板块前部。</p>'+
  (res.limited?'<p class="notice">已达单次 1200 个候选校验上限，未检查余下候选。</p>':'')+
  old.map((p,i)=>panel(p.title+' · '+p.items.length+' / '+p.count,
   (p.items.length<p.count?'<p class="warn">差 '+(p.count-p.items.length)+' 题，初筛候选 '+p.available+'。请检查资料要求、图片、板块重叠或放宽条件。</p>':'')+
   p.items.map(x=>'<div class="row"><label><input type="checkbox" id="lock'+x.qid+'" '+(locks.includes(x.qid)?'checked':'')+'> 锁定</label>'+qlink(x.qid)+' <progress max="1" value="'+x.pct+'"></progress> '+pct(x.pct)+' · '+x.n+' 题日 '+button('查看','materials',x.qid)+'</div>').join(''))).join('')+button('按板块加入组卷篮','take','','solid')
 }
 acts.take=()=>{const now=new Set(basket().flatMap(p=>p.qids));if(old.some(p=>p.items.some(x=>now.has(x.qid))))throw Error('已有所选题目在篮内，请重新选题');add(old.map(p=>({title:p.title,qids:p.items.map(x=>x.qid)})))}
}
async function start(){
 $('#search').onsubmit=e=>{e.preventDefault();const s=$('#query').value.trim();location.href=url(tab==='study'?{tab,text:s}:/^[0-9]{1,6}$/.test(s)?{q:s.padStart(6,'0')}:{text:s})}
 showCount();window.addEventListener('storage',showCount)
 if(q)return detail()
 if(tab==='student')return student()
 await refresh()
 if(tab==='mine'||tab==='favorites')await mine()
 else if(tab==='smart')await smart()
 else await browser()
}
start().catch(e=>{out.textContent=e.message})
window.onunhandledrejection=e=>toast(e.reason.message)


function setupAnswers(){
 const panel=$('#attempts'),box=$('#answers')
 const types={full:'全对',part:'部分得分',wrong:'全错',conflict:'同日异分',other:'未判定'}
 let ticket=0
 function clear(){ticket++;box.replaceChildren()}
 async function loadAnswers(offset){
  const form=$('#answerFilter'),id=++ticket
  const msg=$('#answerSummary'),body=$('#answerRows')
  body.replaceChildren();msg.textContent='读取中…'
  try{
   const d=await api('answers',{q,...Object.fromEntries(new FormData(form)),offset})
   if(id!==ticket||!panel.open)return
   const classes=form.elements.class_name
   if(classes.options.length===1)for(const c of d.classes)classes.add(new Option(c,c))
   msg.textContent=d.total?d.total+' 人 · '+d.days+' 个学生题日 · '+Object.entries(types).map(([k,v])=>v+' '+(d.counts[k]||0)).join(' · '):'没有匹配的作答记录。未见记录不能据此判断缺交。'
   const rows=[]
   for(const student of d.items){
    let first=true
    for(const day of student.days){
     day.versions.forEach((v,i)=>{
      const who=first?'<b>'+h(student.names.join(' / ')||'姓名未记')+'</b><br>'+h(student.sid):''
      first=false
      const date=i?'':h(day.date||'日期未记')+'<br><b class="'+(day.state==='conflict'?'warn':'')+'">'+types[day.state]+'</b>'
      const scores=v.scores.map((x,j)=>'<span class="scoreCell"><small>('+(j+1)+')</small> '+h(x??'缺失')+'</span>').join(' ')
      rows.push([who,date,(day.versions.length>1?'<small>版本 '+(i+1)+'</small> ':'')+scores+(v.anomaly?' <b class="warn">原记录异常</b>':''),Object.entries(v.classes).map(([name,n])=>h(name)+(n>1?' × '+n:'')).join('、'),Object.values(v.classes).reduce((a,b)=>a+b,0)])
     })
    }
   }
   if(!rows.length)return
   body.innerHTML=table(['姓名与学号','记录日期与题日状态','小题得分（数组顺序）','观察班级','原始行数'],rows)+'<div class="row">'+(offset?button('上一页','answerPage',offset-20):'')+'<small>第 '+(offset+1)+'–'+(offset+d.items.length)+' 人，共 '+d.total+' 人</small>'+(d.next!=null?button('下一页','answerPage',d.next):'')+'</div>'
  }catch(err){if(id===ticket)msg.textContent=err.message}
 }
 acts.answerPage=n=>{panel.scrollIntoView();return loadAnswers(+n)}
 panel.addEventListener('toggle',()=>{
  clear()
  if(!panel.open)return
  box.innerHTML='<form class="row" id="answerFilter" autocomplete="off"><input name="text" aria-label="学生姓名或学号" placeholder="部分姓名或学号" maxlength="40"><select name="class_name" aria-label="观察班级"><option value="">全部班级</option></select><select name="state" aria-label="题日状态"><option value="">全部状态</option>'+Object.entries(types).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select><button class="solid">查询</button><button type="reset">重置</button></form><p class="mut">同一学生同日同分合并显示。班级筛选保留该题日所有版本，版本编号不代表作答先后。仅供本机查阅，不随组卷导出。</p><p id="answerSummary" role="status"></p><div id="answerRows"></div>'
  const form=$('#answerFilter')
  form.onsubmit=e=>{e.preventDefault();loadAnswers(0)}
  form.onreset=()=>setTimeout(()=>{if(panel.open)loadAnswers(0)},0)
  form.onchange=e=>{if(e.target.tagName==='SELECT')loadAnswers(0)}
  loadAnswers(0)
 })
 window.addEventListener('pagehide',()=>{clear();panel.open=false})
 if(location.hash==='#attempts'){panel.open=true;panel.scrollIntoView()}
}
