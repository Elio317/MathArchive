const compareZH=new Intl.Collator('zh-CN',{numeric:true}).compare
const cmp=(a,b)=>compareZH(a??'',b??'')
let roots=new Map(),typing
const year=x=>(x.试卷名称||x.系列||'').match(/(?:19|20)\d\d(?:届|年)?/)?.[0]||'未标年份'
let branch='',leaf='',tree=[],fileId=null
function groupOf(x){
 if(kind==='tags')return x.depth===1?x.level_path:roots.get(x.parent_name)||'未登记父级'
 if(kind==='archive')return x.group
 return info(x)[1]||'未分类'
}
function subOf(x){
 if(kind==='tags')return x.depth===1?'':x.level_path.split('/').at(-1)
 if(kind==='goals')return x.parent_code||x.code
 if(kind==='lectures')return x.lecture_no.slice(0,1)+' 类编号'
 if(kind==='archive')return info(x)[2]
 return year(x)
}
function groupRows(rows,key){
 const map=new Map()
 for(let x of rows){let k=key(x);if(!map.has(k))map.set(k,[]);map.get(k).push(x)}
 return [...map]
}
function order(a,b){
 if(kind==='lectures')return cmp(a.lecture_no,b.lecture_no)
 if(kind==='tags')return a.tag_id-b.tag_id
 if(kind==='goals')return cmp(subOf(a),subOf(b))||cmp(a.code,b.code)
 if(kind==='archive')return cmp(a.path,b.path)
 return cmp(year(b),year(a))||cmp(a.系列,b.系列)||cmp(a.系列序号,b.系列序号)||cmp(a.试卷名称,b.试卷名称)
}
function chooseGroup(k='',s=''){
 clearTimeout(typing);branch=k;leaf=s;scope=null;search.value='';page=0;fileId=null;render()
 $('#layout').classList.remove('expanded');window.scrollTo(0,0)
}
async function openTab(t,limit=null){
 clearTimeout(typing);kind=t;branch=leaf='';scope=limit;catalog=[];page=0;search.value='';fileId=null
 $('nav').replaceChildren(...Object.entries(tabs).map(([k,v])=>btn(v,()=>openTab(k),k===kind?'on':'')))
 for(let s of ['#tree','#grid','#pages','#path'])$(s).replaceChildren()
 $('#meta').textContent='正在读取目录…'; search.disabled=true
 const id=++serial
 try{
 let data=await api('catalog/'+t)
 if(id!==serial)return
 catalog=data.sort(order)
 roots=t==='tags'?new Map(catalog.filter(x=>x.depth===1).map(x=>[x.name,x.level_path])):new Map()
 tree=groupRows(catalog,groupOf)
 if(t==='lectures')tree.sort(([a],[b])=>(b==='学案')-(a==='学案')||cmp(a,b))
 if(t==='series'||t==='papers')tree.sort(([a],[b])=>cmp(a,b))
 if(t==='tags')tree.sort(([a],[b])=>Number(a==='未登记父级')-Number(b==='未登记父级'))
 if(t==='archive')tree.sort(([a],[b])=>(b==='项目指南')-(a==='项目指南')||cmp(a,b))
 search.disabled=false
 search.placeholder='在全部'+tabs[t]+'中搜索名称、编号或关键词'
 render()
 }catch(e){if(id===serial)$('#meta').textContent=e.message}
}
function render(){
 viewButtons()
 let q=search.value.trim().toLowerCase(),grid=$('#grid'),side=$('#tree'),path=$('#path')
 grid.replaceChildren();path.replaceChildren(btn(tabs[kind],()=>chooseGroup()))
 grid.className='';$('#pages').replaceChildren()
 function link(label,num,fn,on){
 let b=btn(label,fn,on?'current':'');b.insertAdjacentHTML('beforeend','<small>'+num+'</small>');return b
 }
 side.replaceChildren(link('全部'+tabs[kind],catalog.length,()=>chooseGroup(),!branch&&!scope))
 for(let [k,g] of tree){
 side.append(link(k,g.length,()=>chooseGroup(k),branch===k&&!leaf))
 if(branch===k){
 if(kind==='archive'){
 for(let [folder,items] of groupRows(g,subOf)){
 let group=document.createElement('details')
 group.open=items.some(x=>x.idx===fileId)||(!fileId&&items.includes(g[0]))
 group.innerHTML='<summary>'+h(folder)+'</summary>'
 for(let x of items)group.append(btn(x.title,()=>{fileId=x.idx;render();$('#layout').classList.remove('expanded');window.scrollTo(0,0)},'sub '+((fileId??g[0].idx)===x.idx?'current':'')))
 side.append(group)
 }
 continue
 }
 let subs=groupRows(g,subOf).filter(([s])=>s)
 if(subs.length>1||kind==='goals')for(let [s,r] of subs){
 let name=kind==='goals'&&r[0].kind==='D'?s+' · '+(r[0].content||'').slice(0,14):s
 let b=link(name,r.length,()=>chooseGroup(k,s),leaf===s);b.classList.add('sub');side.append(b)
 }
 }
 }
 if(branch)path.append(' / ',btn(branch,()=>chooseGroup(branch)))
 if(leaf)path.append(' / '+leaf)
 if(scope)path.append(' / ',btn(scope.title+' ×',()=>chooseGroup()))
 const overview=!q&&!branch&&!scope
 const byId=kind==='lectures'&&/^[a-z][0-9]*$/.test(q)
 let rows=catalog.filter(x=>(!scope||scope.test(x))&&(!branch||groupOf(x)===branch)&&(!leaf||subOf(x)===leaf)&&(byId?x.lecture_no.toLowerCase().startsWith(q):(!q||info(x).join(' ').toLowerCase().includes(q))))
 $('#meta').textContent=overview?tree.length+' 个分类　·　'+catalog.length+' 项':rows.length+' 项'
 if(kind==='lectures'&&listMode){
 $('#meta').textContent=rows.length+' / '+catalog.length+' 份 · 点击行选题'
 explorer(rows);return
 }
 if(overview){
 grid.className='tiles'
 for(let [k,g] of tree){
 let b=btn('',()=>chooseGroup(k),'card')
 let label={tags:'标签',goals:'目标',series:'系列',papers:'试卷',archive:'文件',lectures:'讲义'}[kind]
 b.innerHTML='<span>'+g.length+' '+label+'</span><b>'+h(k)+'</b><small>'+h(g.slice(kind==='tags'&&g[0].depth===1?1:0,3).map(x=>kind==='goals'?x.code:info(x)[0]).join(' · '))+'</small>'
 grid.append(b)
 }
 return
 }
 if(!rows.length){grid.textContent='没有匹配项，试试其他关键词。';return}
 if(kind==='archive'){archiveView(rows);return}
 const groups=groupRows(rows,x=>[!branch?groupOf(x):'',subOf(x)].filter(Boolean).join(' / '))
 if(kind==='tags'&&branch){
 let parent=catalog.find(x=>x.depth===1&&x.level_path===branch)
 if(parent){
 let bar=document.createElement('div');bar.className='actions'
 for(let children of [false,true]){
 let label=children?'含下级题目':'直接关联题目'
 let control=btn(label,()=>detail(parent,children)),note=document.createElement('small')
 note.textContent='统计中…';bar.append(control,note)
 api('questions/tags',{...parent,children}).then(d=>{note.textContent=d.parts[0][1].length+' 题'}).catch(()=>note.textContent='暂无法统计')
 }
 grid.append(bar)
 }
 }
 for(let [label,list] of groups){
 let section=document.createElement('section');section.className='cluster '+kind
 if(label)section.innerHTML='<h3>'+h(label)+' <small>· '+list.length+' 项</small></h3>'
 for(let x of list){
 let [name,g,sub]=info(x)
 if(kind==='tags'&&branch&&x.depth===1)continue
 let row=document.createElement('div');row.className='entry'
 if(kind==='goals'&&x.kind==='D')row.classList.add('unit')
 let b=btn('',()=>detail(x),'read')
 let prefix=kind==='lectures'?x.lecture_no:kind==='goals'?x.code:kind==='tags'?'':null
 b.innerHTML=(prefix?'<code>'+h(prefix)+'</code>':'')+'<b>'+h(name)+'</b>'+(prefix===null?'<small>'+h(sub)+'</small>':'')
 row.append(b)
 if(kind==='series'&&x.试卷组数)row.append(btn('试卷 '+x.试卷组数,()=>openTab('papers',{title:x.系列,test:r=>r.系列===x.系列&&r.浏览分类===x.浏览分类}),'minor'))
 if(kind!=='tags')row.append(btn('选题 ↗',()=>detail(x),'minor'))
 section.append(row)
 }
 if(section.querySelector('.entry'))grid.append(section)
 }
}
function setupBrowse(){
search.oninput=e=>{
 clearTimeout(typing)
 if(e.isComposing)return
 branch=leaf='';scope=null;fileId=null
 typing=setTimeout(render,90)
}
$('#directory').onclick=()=>$('#layout').classList.toggle('expanded')
}
function archiveView(rows){
 let grid=$('#grid'),file=rows.find(x=>x.idx===fileId)||rows[0]
 let files=document.createElement('div');files.className='files'
 for(let x of rows)files.append(btn(x.title,()=>{fileId=x.idx;render()},x===file?'current':''))
 const area=document.createElement('section');area.className='reader'
 if(!branch)grid.append(files);grid.append(area);area.textContent='正在读取原件…'
 api('archive/'+file.idx).then(d=>{
 area.innerHTML='<small>'+h(d.path)+'</small><h2>'+h(file.title)+'</h2><small>公开版文档 · 只读</small>'
 if(file.title.endsWith('.docx')){
 for(let s of d.text.split('\n').filter(v=>v.trim())){
 let p=document.createElement('p');p.textContent=s;area.append(p)
 }
 }else if(file.title.endsWith('.md'))markdown(area,d.text)
 else for(let c of d.cells||[{type:'code',text:d.text}]){
 if(c.type==='markdown'){markdown(area,c.text);continue}
 let pre=document.createElement('pre')
 pre.innerHTML=c.text.split('\n').map(s=>h(s).replace(/#[^]*|&quot;.*?&quot;|'[^']*'|\b(?:from|import|print|def|class|return|if|else|elif|in|for|while|try|except|with|as|True|None|False|and|or|not)\b/g,t=>'<span class="'+(t.startsWith('#')?'comment':/^\w/.test(t)?'kw':'string')+'">'+t+'</span>')).join('\n')
 area.append(pre)
 }
 }).catch(e=>area.textContent=e.message)
}
function markdown(el,text){
 let code=false
 for(let s of text.split('\n')){
 if(s.startsWith(String.fromCharCode(96).repeat(3))){code=!code;continue}
 let p=document.createElement(code?'pre':s.startsWith('#')?'h3':'p')
 p.innerHTML=h(s.replace(/^#+\s*/,'').replace(/^[-*] /,'• ')).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')
 el.append(p)
 }
}
let listMode=localStorage.getItem('wikiLectureView')==='list', sortCol='lecture_no', direction=1
function viewButtons(){
 const v=$('#views')
 v.replaceChildren()
 if(kind!=='lectures')return
 for(let [mode,label] of [[false,'分类浏览'],[true,'详细列表']]){
  let b=btn(label,()=>{
   listMode=mode;localStorage.setItem('wikiLectureView',mode?'list':'tree')
   sortCol='lecture_no';direction=1;branch=leaf='';render()
  },mode===listMode?'go':'')
  b.setAttribute('aria-pressed',mode===listMode);v.append(b)
 }
}
function explorer(rows){
 const grid=$('#grid'),table=document.createElement('table'),pane=document.createElement('div')
 const byLetter=new Map(),rail=document.createElement('div')
 pane.className='explorer';rail.className='letters'
 const cols=[['lecture_no','讲义编号'],['lecture_name','讲义名称'],['lecture_cat','讲义类别']]
 const header=table.createTHead().insertRow()
 for(let [col,title] of cols){
  const th=document.createElement('th'),active=col===sortCol
  th.setAttribute('aria-sort',active?(direction===1?'ascending':'descending'):'none')
  th.append(btn(title+(active?direction===1?' ↑':' ↓':''),()=>{
   direction=active?-direction:1;sortCol=col;render()
  }))
  header.append(th)
 }
 const body=table.createTBody()
 rows.sort((a,b)=>direction*cmp(a[sortCol],b[sortCol])||cmp(a.lecture_no,b.lecture_no)||cmp(a.lecture_name,b.lecture_name))
 for(const x of rows){
  const tr=body.insertRow(),letter=x.lecture_no[0]
  if(!byLetter.has(letter))byLetter.set(letter,tr)
  for(const [col] of cols)tr.insertCell().textContent=x[col]
  tr.onclick=()=>{body.querySelector('.active')?.classList.remove('active');tr.classList.add('active');detail(x)}
 }
 body.addEventListener('keydown',e=>{
  if(e.key==='Enter')e.target.closest('tr')?.click()
  if(!['ArrowUp','ArrowDown'].includes(e.key))return
  e.preventDefault()
  const tr=e.target.closest('tr'),next=e.key==='ArrowDown'?tr.nextElementSibling:tr.previousElementSibling
  if(next){tr.tabIndex=-1;next.tabIndex=0;next.focus()}
 })
 if(body.rows.length)body.rows[0].tabIndex=0
 if(sortCol==='lecture_no')for(let [letter,row] of byLetter){
  rail.append(btn(letter,()=>{
   pane.scrollTop=row.offsetTop-body.rows[0].offsetTop
   body.querySelector('[tabindex="0"]').tabIndex=-1;row.tabIndex=0;row.focus({preventScroll:true})
  }))
 }
 if(!rows.length){grid.textContent='没有匹配的讲义';return}
 pane.append(table);grid.append(rail,pane)
}
