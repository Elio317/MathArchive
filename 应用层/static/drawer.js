let drag=null
function edit(){
 drag=null
 modal('组卷篮 · '+count()+' 题次');dlg.classList.add('drawer')
 let freq=new Map()
 for(let q of cart.flatMap(p=>p.qids))freq.set(q,(freq.get(q)||0)+1)
 let dup=[...freq].filter(([q,n])=>n>1)
 body.innerHTML='<small>点击题号查看题图或移动。可拖动题号及板块调整顺序，修改自动保存。</small><div id="inspect"></div>'
 if(dup.length){
 let d=document.createElement('details')
 d.innerHTML='<summary>'+dup.length+' 个题号重复 · 保留所有题次</summary>'+dup.map(([q,n])=>h(q)+' × '+n).join('　')
 body.prepend(d)
 }
 function refresh(){let pos=body.scrollTop;save();edit();body.scrollTop=pos}
 function move(i,j,k,m){
 for(let p of [cart[i],cart[k]])p.origins??=p.qids.map(()=>'')
 const origin=cart[i].origins.splice(j,1)[0]
 cart[k].origins.splice(m,0,origin)
 const q=cart[i].qids.splice(j,1)[0]
 cart[k].qids.splice(m,0,q);refresh()
 }
 function drop(e,i,j){
 e.preventDefault();e.stopPropagation()
 if(!drag)return
 let [a,b]=drag;drag=null
 if(b===null){cart.splice(i,0,cart.splice(a,1)[0]);refresh()}
 else move(a,b,i,j)
 }
 function inspect(i,j){
 let q=cart[i].qids[j],panel=$('#inspect')
 panel.innerHTML='<b><a target="_blank" href="/library?q='+encodeURIComponent(q)+'">'+h(q)+' · 详情</a> · 第 '+(j+1)+' 题</b><br><img alt="题图不可用" src="/image/'+encodeURIComponent(q)+'"><div class="actions"></div>'
 let a=panel.querySelector('.actions'),select=document.createElement('select')
 select.add(new Option('移到板块末尾…',''))
 cart.forEach((p,k)=>select.add(new Option((k+1)+' · '+p.title,k)))
 select.onchange=()=>{if(select.value!=='')move(i,j,+select.value,cart[+select.value].qids.length)}
 if(j)a.append(btn('前移',()=>move(i,j,i,j-1)))
 if(j+1<cart[i].qids.length)a.append(btn('后移',()=>move(i,j,i,j+1)))
 a.append(select,btn('移除',()=>{cart[i].qids.splice(j,1);cart[i].origins?.splice(j,1);refresh()}),btn('收起',()=>panel.replaceChildren()))
 panel.scrollIntoView({block:'nearest'})
 }
 cart.forEach((p,i)=>{
 let block=document.createElement('section'),line=document.createElement('div'),title=document.createElement('input')
 block.className='block';line.className='actions'
 let grip=btn('⠿ '+(i+1),()=>{});grip.draggable=true;grip.title='拖动板块';grip.ondragstart=()=>drag=[i,null]
 title.value=p.title;title.maxLength=80;title.placeholder='板块标题';title.oninput=()=>{p.title=title.value;save()}
 line.append(grip,title,p.qids.length+' 题次')
 for(let k of [i-1,i+1])if(cart[k])line.append(btn(k<i?'↑':'↓',()=>{[cart[k],cart[i]]=[cart[i],cart[k]];refresh()}))
 line.append(btn('删除',()=>{if(!p.qids.length||confirm('删除此板块及其中的题号？')){cart.splice(i,1);refresh()}}))
 let ids=document.createElement('div');ids.className='ids'
 p.qids.forEach((q,j)=>{
 let b=btn(q,()=>inspect(i,j),freq.get(q)>1?'duplicate':'')
 b.draggable=true;b.ondragstart=()=>drag=[i,j]
 b.ondrop=e=>drop(e,i,j);ids.append(b)
 })
 if(!p.qids.length)ids.textContent='拖入题目或手动添加，空板块不会导出。'
 block.ondragover=e=>{if(drag)e.preventDefault()}
 block.ondrop=e=>drop(e,i,p.qids.length)
 let bulk=document.createElement('details')
 bulk.innerHTML='<summary>批量编辑题号</summary><textarea placeholder="用逗号或空格分隔"></textarea>'
 let area=bulk.querySelector('textarea');area.value=p.qids.join(', ')
 bulk.append(btn('应用修改',()=>{
 let qs=area.value.split(/[,，\s]+/).filter(Boolean)
 if(qs.some(x=>!/^\d{1,6}$/.test(x))){area.setCustomValidity('请输入一到六位数字题号');area.reportValidity();return}
 const sources=new Map()
 p.qids.forEach((q,n)=>{if(!sources.has(q))sources.set(q,[]);sources.get(q).push(p.origins?.[n]||'')})
 p.qids=qs.map(x=>x.padStart(6,'0'));p.origins=p.qids.map(q=>sources.get(q)?.shift()||'');refresh()
 }))
 area.oninput=()=>area.setCustomValidity('')
 block.append(line,ids,bulk);body.append(block)
 })
 let error=document.createElement('small')
 foot.append(btn('存卷与分析',()=>location.href='/library?tab=mine'),btn('+ 新建板块',()=>{cart.push({title:'',qids:[]});refresh();body.scrollTop=body.scrollHeight}),btn('清空',()=>{if(confirm('清空组卷篮？')){cart=[];refresh()}}),error,btn('前往组卷 →',()=>{
 let parts=cart.filter(p=>p.qids.length)
 if([...body.querySelectorAll('textarea')].some((e,i)=>e.value!==cart[i].qids.join(', '))){error.textContent='请先应用批量修改';return}
 if(!count()||count()>5000||parts.length>2000||parts.some(p=>p.qids.some(q=>!/^\d{6}$/.test(q)))){error.textContent='检查题号与 5000 题次上限';return}
 sessionStorage.setItem('wikiExport',JSON.stringify(parts));location.href='/group?wiki=1'
 },'go'))
}
