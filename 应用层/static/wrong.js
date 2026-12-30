const chosen=new Set()
let offset=0,generation=0
function reset(){
 generation++;chosen.clear();offset=0
 $('#actions').hidden=true;$('#rows').replaceChildren();$('#count').textContent=warn.textContent=''
}
let active='',serial=0,nextPage=null
function clearStudents(){
 serial++;reset();active='';$('#selected').hidden=true
 $('#people').replaceChildren();$('#notice').textContent='';$('#more').hidden=true
}
$('#sid').oninput=clearStudents
async function search(offset=0){
 const ticket=++serial
 $('#more').hidden=true;$('#notice').textContent='查询中…'
 const result=await api('/students',{text:$('#sid').value.trim(),offset})
 if(ticket!==serial)return
 nextPage=result.next;$('#more').hidden=nextPage===null
 $('#notice').textContent=result.items.length?'请选择学生，重名时请核对学号。':'未找到匹配学生'
 for(const item of result.items){
 const option=el('div'),label=el('label'),radio=el('input')
 option.className='radio-option';radio.type='radio';radio.name='student'
 const title=item.names.join(' / ')+'　'+item.sid
 label.append(radio,' '+title+(item.duplicate?'（同名，请核对学号）':''),el('small','班级观察 · '+(item.classes.join('、')||'暂无记录')))
 radio.onchange=()=>{reset();active=item.sid;$('#selected').hidden=false;$('#identity').textContent=title;load(0)}
 option.append(label);$('#people').append(option)
 }
}
$('#more').onclick=()=>search(nextPage)
window.addEventListener('pagehide',()=>{clearStudents();$('#sid').value=''})
function count(){ $('#count').textContent='第 '+(offset/40+1)+' 页 · 已选 '+chosen.size+' 题'}
async function load(n){
 const token=++generation
 const r=await api('/mistakes',{sid:active,offset:n})
 if(token!==generation)return
 offset=n;$('#rows').replaceChildren()
 $('#actions').hidden=!r.items.length
 $('#prev').disabled=!n;$('#next').disabled=r.next===null
 for(const row of r.items){
 const l=el('label'),c=el('input')
 c.type='checkbox';c.value=row.qid;c.checked=chosen.has(row.qid)
 c.onchange=()=>{if(c.checked)chosen.add(row.qid);else chosen.delete(row.qid);count()}
 const ref=el('a',row.qid);ref.href='/library?q='+row.qid;ref.target='_blank';l.append(c,' ',ref,' · 最近失分 '+row.last_wrong_date+' · '+(row.content||''));$('#rows').append(l)
 }
 if(!r.items.length)$('#count').textContent='没有历史错题';else count()
}
form.onsubmit=e=>{e.preventDefault();clearStudents();search()}
$('#next').onclick=()=>load(offset+40)
$('#prev').onclick=()=>load(offset-40)
$('#all').onclick=async()=>{
 const token=generation,ids=await api('/mistakes',{sid:active,all:true})
 if(token!==generation)return
 chosen.clear();ids.forEach(q=>chosen.add(q));load(offset)}
$('#clear').onclick=()=>{chosen.clear();load(offset)}
$('#send').onclick=async()=>{
 if(!chosen.size||chosen.size>5000){warn.textContent='请选 1 至 5000 题';return}
 const token=generation,dates=await api('/mistakes',{sid:active,dated:true})
 if(token!==generation)return
 const ordered=dates.filter(([q])=>chosen.has(q))
 if(!ordered.length||ordered.length!==chosen.size){warn.textContent='错题列表已变动，请重新选择';return}
 sessionStorage.setItem('import',JSON.stringify({mistakes:ordered,sid:active}));location.href='/group?from=wrong'
}
