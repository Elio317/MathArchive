const fields=['内容','目标编号','标签','使用记录','出处','讲义编号','正确率']
function closeImage(){$('#imageModal').classList.remove('active')}
function clearAll(){
 active=null;history.replaceState(null,'')
 $('#conditionsList').replaceChildren();$('#resultList').replaceChildren()
 $('#resultExpression').value=$('#resultCount').textContent=$('#basicIdExp').value=warn.textContent=''
 $('#next').disabled=$('#prev').disabled=true;addCondition()
}
let offset=0,active
async function executeSearch(n=0){
 warn.textContent=''
 const btn=$('[onclick="executeSearch()"]')
 btn.disabled=true
 try{
 if(!n)active={base:$('#basicIdExp').value.trim(),filters:[...document.querySelectorAll('.condition-row')].map(r=>[r.querySelector('select').value,r.querySelector('.regex-input').value,r.querySelector('input').checked])}
 let d=await api('/find',{...active,offset:n})
 offset=n;history.replaceState({active,offset},'')
 $('#resultExpression').value=d.expr;$('#resultCount').textContent='共 '+d.count+' 题 · 第 '+(1+n/50)+' 页'
 $('#totalCount').textContent='总题数: '+d.total
 $('#next').disabled=n+50>=d.count;$('#prev').disabled=!n
 $('#resultList').replaceChildren()
 for(const r of d.items){
 const row=el('li'),id=el('span',r.qid),source=el('div',r.source_display??r.source_name)
 row.className='result-item';id.className='result-id';source.className='result-origin'
 const more=link('题目详情','/library?q='+r.qid);more.onclick=e=>e.stopPropagation();row.append(id,el('span',r.content),source,more)
 row.onclick=()=>{
 let img=$('#previewImage')
 img.onerror=()=>{closeImage();warn.textContent=r.qid+' 题图不可用'}
 img.src='/image/'+r.qid;$('#imageModal').classList.add('active')}
 $('#resultList').append(row)
 }
 }finally{btn.disabled=false}
}
$('#resultCount').after(document.createRange().createContextualFragment('<button id="prev">上页</button><button id="next">下页</button>'))
$('#prev').onclick=()=>executeSearch(offset-50)
$('#next').onclick=()=>executeSearch(offset+50)
const copy=el('button','复制'),send=el('button','送入组卷')
copy.className=send.className='btn-primary'
$('#resultExpression').parentElement.previousElementSibling.append(copy,send)
copy.onclick=async()=>{await navigator.clipboard.writeText($('#resultExpression').value);copy.textContent='已复制';setTimeout(()=>copy.textContent='复制',1200)}
send.onclick=()=>{if($('#resultExpression').value){sessionStorage.setItem('import',$('#resultExpression').value);location.href='/group?from=filter'}}
const browseButton=el('button','浏览全部匹配题图')
browseButton.onclick=()=>{if($('#resultExpression').value){sessionStorage.setItem('libraryFilter',$('#resultExpression').value);location.href='/library?from=filter'}}
send.after(browseButton)
if(history.state?.active){
 ;({active,offset}=history.state)
 $('#basicIdExp').value=active.base
 for(const [name,value,include] of active.filters){
  addCondition()
  const row=$('#conditionsList').lastElementChild
  row.querySelector('select').value=name
  row.querySelector('.regex-input').value=value
  if(!include)row.querySelector('input').click()
 }
 executeSearch(offset)
}else clearAll()
api('/find',{count:true}).then(n=>$('#totalCount').textContent='总题数: '+n)
