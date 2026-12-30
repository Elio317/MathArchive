const list=document.querySelector('#tasks'),summary=document.querySelector('#summary')
const labels={queued:'排队中',running:'生成中',ok:'已完成',partial:'已完成 · 有提示',failed:'失败'}
const rows=new Map()
const tools=document.querySelector('#taskTools'),search=document.querySelector('#taskSearch'),stateFilter=document.querySelector('#taskState')
let session,timer,reading=false
function filter(){
 const keyword=search.value.trim().toLowerCase(),mode=stateFilter.value
 let visible=0
 for(const row of rows.values()){
  const show=(!mode||mode===row.mode)&&row.keywords.includes(keyword)
  if(show)visible++
  row.article.hidden=!show
 }
 document.querySelector('#taskEmpty').hidden=visible>0||rows.size===0
}
search.oninput=stateFilter.onchange=filter
function node(tag,text){const el=document.createElement(tag);el.textContent=text;return el}
function link(txt,url){let a=node('a',txt);a.href=url;return a}
async function refresh(){
 if(reading||document.hidden)return
 clearTimeout(timer);reading=true
 let delay=3500
 try{
 const res=await fetch('/api/tasks',{cache:'no-store'})
 if(!res.ok)throw Error('任务服务尚未启用，请重启题库')
 const data=await res.json()
 if(session!==data.session){list.replaceChildren();rows.clear();session=data.session}
 let busy=0,done=0,failed=0
 for(const t of data.items){
 const ready=t.status==='ok'||t.status==='partial'
 if(ready)done++;else if(t.status==='failed')failed++;else busy++
 let row=rows.get(t.key)
 if(!row){
 const article=node('article',''),state=node('strong',''),title=node('b',t.name+' · '+t.edition),detail=node('small',''),links=node('div','')
 const dest='/result?key='+t.key+(t.qid?'&q='+t.qid:'&group=1')
 const open=link('查看进度',dest)
 links.append(open);article.append(state,title,detail,links)
 list.append(article);row={article,state,detail,links,open,keywords:[t.name,t.edition,t.qid,t.first].join(" ").toLowerCase()};rows.set(t.key,row)
 }
 if(row.article.className!==t.status){
 row.mode=ready?'ready':t.status==='failed'?'failed':'active'
 row.article.className=t.status;row.state.textContent=t.edge_pages?'已生成 · '+t.edge_pages+' 页可能截断，请先查看结果':labels[t.status]
 row.open.textContent=ready?'查看结果':t.status==='failed'?'查看原因与重试':'查看进度'
 if(ready&&t.pixel_only)row.links.append(link('下载图片 PDF','/job/'+t.key+'/main.pdf'))
 else if(ready)row.links.append(link('下载 PDF','/job/'+t.key+'/main.pdf'),link('下载 TeX 资源包','/job/'+t.key+'/tex.zip'))
 }
 const detailText=t.created+(t.first?' · 首题 '+t.first:'')+' · '+(ready?t.question_count+' 题次 · '+t.pages+' 页 · '+t.seconds+' 秒'+(t.warnings?' · '+t.warnings+' 项需核对':'')+(t.layout_count?' · 排版记录 '+t.layout_count+' 项':''):t.status==='failed'?t.message.split('\n')[0]:t.status==='queued'?'等待空闲编译位置':(t.progress||'准备资料')+' · '+t.elapsed+' 秒')
 if(row.detail.textContent!==detailText)row.detail.textContent=detailText
 }
 tools.hidden=!rows.size
 filter()
 if(busy)delay=800
 summary.textContent=data.items.length?'本次共 '+data.items.length+' 项 · 进行中及排队 '+busy+' · 已完成 '+done+' · 失败 '+failed:'本次还没有任务'
 for(let i=0;i<data.items.length;i++){const a=rows.get(data.items[i].key).article;if(list.children[i]!==a)list.insertBefore(a,list.children[i]||null)}
 }catch(e){summary.textContent='无法连接题库服务，请确认服务已启动并更新到当前版本。'}
 reading=false
 if(!document.hidden)timer=setTimeout(refresh,delay)
}
document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(!document.hidden)refresh()})
window.addEventListener('pageshow',e=>{if(e.persisted)refresh()})
refresh()
