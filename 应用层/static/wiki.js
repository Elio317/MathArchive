'use strict'
const $=s=>document.querySelector(s),dlg=$('dialog'),body=$('article'),foot=$('footer'),basket=$('#basket')
const tabs={series:'来源系列',papers:'试卷',tags:'标签',lectures:'讲义',goals:'教学目标',archive:'使用手册'}
const key='wiki-cart-v1',search=$('#search')
let cart=JSON.parse(localStorage.getItem(key)||'[]'),kind='',catalog=[],page=0,serial=0,timer,scope=null
const h=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const btn=(t,fn,cls='')=>{let b=document.createElement('button');b.textContent=t;b.onclick=fn;b.className=cls;return b}
function say(s){clearTimeout(timer);$('#msg').textContent=s;timer=setTimeout(()=>$('#msg').textContent='',3000)}
async function api(path,data){
 let r=await fetch('/api/wiki/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})
 let v=await r.json().catch(()=>null)
 if(!r.ok)throw Error(v?.detail||'读取失败，请检查资料和本机服务')
 return v
}
function info(x){
 switch(kind){
 case 'tags':return [x.name,'第 '+x.depth+' 层',x.level_path,x.parent_name]
 case 'series':return [x.系列,x.浏览分类,x.试卷组数+' 组试卷 · '+x.收录题数+' 题']
 case 'papers':return [x.试卷名称,x.浏览分类,x.收录题数+' 题 · '+x.编号状态,x.系列]
 case 'lectures':return [x.lecture_name,x.lecture_cat,x.lecture_no]
 case 'goals':return [x.content||'暂无目标正文',x.unit_no?'单元 '+x.unit_no:'无单元信息',[x.code,x.status].filter(Boolean).join(' · '),x.parent_code]
 case 'archive':return [x.title,x.group,x.path.split('/').slice(1,-1).join(' / ')||'MathArchive']
 }
}
function modal(t){
 dlg.classList.remove('drawer')
 $('strong').textContent=t;body.textContent='正在读取…';foot.replaceChildren()
 if(!dlg.open)dlg.showModal()
 body.scrollTop=0
 return ++serial
}
$('#close').onclick=()=>dlg.close()
function count(){return cart.reduce((a,p)=>a+p.qids.length,0)}
function save(){
 localStorage.setItem(key,JSON.stringify(cart))
 basket.innerHTML='<svg width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.7" viewBox="0 0 24 24"><path d="M2 4h3l3 12h12l2-9H6"/><circle cx="10" cy="20" r="1"/><circle cx="19" cy="20" r="1"/></svg>组卷篮　'+count()
}
async function detail(x,children=false){
 let [name,g,sub]=info(x),id=modal(name)
 try{
 let data=await api('questions/'+kind,{...x,children})
 if(id!==serial)return
 let parts=data.parts,all=parts.flatMap(p=>p[1]),picked=new Set(),chips=[]
 body.innerHTML='<small>'+h([g,sub,...(data.notes||[])].join(' · '))+'</small><div class="actions"></div><div id="peek"></div>'
 let tools=body.querySelector('.actions')
 function drill(t,label,test){tools.append(btn(label,()=>{dlg.close();openTab(t,{title:label+' · '+(x.code||name),test})}))}
 if(kind==='series'&&x.试卷组数>0)drill('papers','查看本系列试卷',r=>r.系列===x.系列&&r.浏览分类===x.浏览分类)
 if(kind==='tags'||kind==='goals'){
 let tag=kind==='tags',test=r=>tag?r.parent_name===x.name:r.parent_code===x.code
 if(catalog.some(test)){
 tools.append(btn(children?'切回直接关联':tag?'含全部下级标签':'含直接下级目标',()=>detail(x,!children)))
 tools.append(btn('浏览下一级',()=>{dlg.close();chooseGroup(groupOf(x),tag?'':x.code)}))
 }
 tools.prepend((children?'已含下级':'直接关联')+' · '+all.length+' 题')
 }
 if(!all.length){body.append(tools.children.length?' 当前范围暂无题号，可切换上方范围查看。':' 暂无对应题号');return}
 let select=document.createElement('select')
 select.add(new Option(kind==='lectures'?'保留原板块':'新建同名板块','new'))
 cart.forEach((p,i)=>select.add(new Option('追加到 '+(i+1)+' · '+p.title,i)))
 let add=btn('',()=>{
 let chosen=all.filter((q,j)=>picked.has(j))
 if(!chosen.length||count()+chosen.length>5000){status.textContent='请选择题目，整卷最多 5000 题次';return}
 const origin=kind==='lectures'?x.lecture_no+' '+x.lecture_name:''
 if(select.value==='new'){
 let at=0
 for(let [block,qs] of parts){
 let qids=qs.filter(()=>picked.has(at++))
 if(qids.length)cart.push({title:(kind==='lectures'?block:(x.code||name)).slice(0,80),qids,origins:qids.map(()=>origin)})
 }
 }else{
 const part=cart[+select.value]
 part.origins??=part.qids.map(()=>'')
 for(const q of chosen){part.qids.push(q);part.origins.push(origin)}
 }
 save();dlg.close();say('已加入 '+chosen.length+' 题次 · 组卷篮共 '+count())
 },'go'),status=document.createElement('small')
 function update(){$('#peek').replaceChildren();add.textContent='加入组卷篮 · '+picked.size;status.textContent='共 '+all.length+' 题次'+(picked.size+count()>5000?' · 超出 5000 题次上限':'');add.disabled=!picked.size||picked.size+count()>5000}
 let inspectScores=false
 const mode=btn('查学生作答',()=>{
  inspectScores=!inspectScores
  mode.textContent=inspectScores?'返回选题':'查学生作答'
  mode.classList.toggle('go',inspectScores)
  mode.setAttribute('aria-pressed',String(inspectScores))
  status.textContent=inspectScores?'点击题号查看学生作答，已选题目保持不变':'共 '+all.length+' 题次'
  for(const b of chips)b.title=inspectScores?'新窗口查看学生作答':'选择或取消题目'
 })
 tools.append(mode)
 function toggle(i,on){on?picked.add(i):picked.delete(i);chips[i].classList.toggle('picked',on);chips[i].setAttribute('aria-pressed',on)}
 function range(a,b,on){for(let i=a;i<b;i++)toggle(i,on);update()}
 tools.append(btn('全选',()=>range(0,all.length,true)),btn('清空选择',()=>range(0,all.length,false)),btn('查看所选题图',()=>{
 let peek=$('#peek');peek.replaceChildren()
 let ids=[...picked].sort((a,b)=>a-b),n=0
 function show(){let q=all[ids[n]];peek.innerHTML='<small><a target="_blank" href="/library?q='+q+'">'+q+' · 查看详情</a>　<a target="_blank" rel="noopener" href="/library?q='+q+'#attempts">学生作答</a> · '+(n+1)+' / '+ids.length+'</small><div><img alt="题图不可用" src="/image/'+q+'"></div>'
 if(n)peek.append(btn('上一题',()=>{n--;show()}))
 if(n+1<ids.length)peek.append(btn('下一题',()=>{n++;show()}))
 peek.append(btn('收起',()=>peek.replaceChildren()))}
 if(ids.length)show();else peek.textContent='请先选择题号'
 }))
 for(let [block,qs] of parts){
 let a=chips.length,end=a+qs.length,line=document.createElement('div')
 line.className='actions';line.append((block||'题目')+' · '+qs.length)
 if(parts.length>1)line.append(btn('整板块加入',()=>{range(0,all.length,false);range(a,end,true);add.click()}),btn('选此板块',()=>range(a,end,true)),btn('取消此板块',()=>range(a,end,false)))
 let ids=document.createElement('div');ids.className='ids'
 for(let q of qs){let i=chips.length,b=btn(q,()=>{if(inspectScores){window.open('/library?q='+encodeURIComponent(q)+'#attempts','_blank','noopener');return}toggle(i,!picked.has(i));update()});chips.push(b);ids.append(b)}
 body.append(line,ids)
 }
 foot.append(status,select);if(all.length+count()<=5000)foot.append(btn('加入全部',()=>{range(0,all.length,true);add.click()}));foot.append(add)
 update()
 }catch(e){if(id===serial)body.textContent=e.message}
}
basket.onclick=edit
window.onstorage=e=>{if(e.key===key){cart=JSON.parse(e.newValue||'[]');dlg.close();showCount()}}
function showCount(){basket.lastChild.textContent='组卷篮　'+count()}
function autoCart(){
 if(location.hash==='#cart')edit()
}
dlg.addEventListener('close',()=>{
 if(location.hash!=='#cart')return
 if(document.referrer&&new URL(document.referrer).origin===location.origin&&history.length>1)history.back()
 else {
  history.replaceState(history.state,'',location.pathname+location.search)
  if(!kind)openTab('series')
 }
})
window.addEventListener('hashchange',()=>{
 if(dlg.open&&location.hash!=='#cart'){dlg.close();if(!kind)openTab('series')}
 else autoCart()
})
setupBrowse();save()
if(location.hash==='#cart')edit()
else openTab('series')
