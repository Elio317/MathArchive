// Six workspaces, with direct shortcuts to the original single and group forms.
(()=>{
 const sections=[
  ['找题','/library','搜索 · 筛选 · 我的收藏','M9 3a6 6 0 1 0 .01 0M14 14l7 7',
   [['题库浏览','/library'],['高级筛选','/filter'],['我的收藏','/library?tab=favorites'],['最近浏览','/library?history=1'],['单题查询','/single']]],
  ['题库 WIKI','/wiki','讲义 · 来源 · 标签 · 目标','M12 5Q7 2 2 4v15q5-2 10 1 5-3 10-1V4q-5-2-10 1v15',
   [['分类目录','/wiki'],['按题号查讲义','/lecture']]],
  ['组卷','/group','自由组卷 · 智能组卷 · 我的试卷','M6 3h11l4 4v14H6z M10 10h7M10 14h7M2 6v14',
   [['题库网页 · 自由组卷','/group'],['智能组卷','/library?tab=smart'],['组卷篮','/wiki#cart'],['我的试卷','/library?tab=mine']]],
  ['学生','/library?tab=student','学习档案 · 错题组卷','M3 5h18v15H3z M8 10a2 2 0 1 1 .1 0M5 16q3-6 6 0M14 10h4M14 14h4',
   [['学习档案','/library?tab=student'],['快速错题组卷','/wrong']]],
  ['统计','/library?tab=study','正确率 · 数据监控','M3 3v18h18M7 17v-5M12 17V5M17 17V9',
   [['统计研究','/library?tab=study'],['数据监控','/monitor'],['逐班正确率','/monitor#rates']]],
  ['任务列表','/tasks','后台进度 · 预览 · 下载','M8 5h13M8 12h13M8 19h13M2 5l1 1 2-2M2 12l1 1 2-2',[]]
 ]
 const home=document.querySelector('.AppGrid')
 if(home){
  const cards=[
   ['单题查询','/single','输入题号 · 预览与下载','M5 3h10l4 4v6M5 3v18h7M9 8h5M9 12h3M16 13a3.5 3.5 0 1 0 .01 0M19 19l3 3'],
   sections[0],sections[1],['题库网页','/group','讲义编号 · 自由组卷',sections[2][3]],
   ['智能组卷','/library?tab=smart','条件选题 · 按板块抽取','M3 6h9m4 0h5M3 12h3m4 0h11M3 18h11m4 0h3M12 4h4v4h-4zM6 10h4v4H6zM14 16h4v4h-4z'],
   ...sections.slice(3)
  ]
  home.innerHTML=cards.map(([name,path,sub,icon])=>'<a class="AppCard" href="'+path+'"><svg class="AppCardIcon" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none"><path d="'+icon+'"/></svg><div class="AppCardDetails"><h5>'+name+'</h5><span>'+sub+'</span></div></a>').join('')
  return
 }
 const p=new URLSearchParams(location.search),path=location.pathname,lib=path==='/library'
 const sectionFor={'/index':0,'/filter':0,'/single':0,'/lecture':1,'/wiki':1,'/group':2,'/wrong':3,'/monitor':4,'/tasks':5,'/result':5}
 const byTab=new Map([['mine',2],['smart',2],['student',3],['study',4]])
 const active=lib?(byTab.get(p.get('tab'))??0):sectionFor[path]
 const current=lib?(p.get('tab')?'/library?tab='+p.get('tab'):p.has('history')?'/library?history=1':'/library'):path+(path==='/monitor'&&location.hash==='#rates'?'#rates':'')
 const root=document.createElement('div')
 root.className='kj-shell';root.setAttribute('role','navigation');root.setAttribute('aria-label','题库主导航')
 const a=(name,path,on)=>'<a href="'+path+'"'+(on?' aria-current="page"':'')+'>'+name+'</a>'
 const children=sections[active][4]
 const sub=children.map(([name,url])=>a(name,url,url===current)).join('')
 root.innerHTML='<div class="kj-primary"><a href="/" class="kj-logo">题库首页</a>'+sections.map(([name,url],i)=>a(name,url,i===active)).join('')+'</div>'
 if(lib){
  document.querySelector('header').hidden=!!(p.has('q')||(active!==0&&active!==4)||p.get('tab')==='favorites')
 }
 if(sub)root.insertAdjacentHTML('beforeend','<div class="kj-secondary">'+sub+'</div>')
 document.body.prepend(root)
 if(path==='/monitor')window.addEventListener('hashchange',()=>{
  for(const x of root.querySelectorAll('.kj-secondary a')){
   if(x.getAttribute('href')==='/monitor'+(location.hash==='#rates'?'#rates':''))x.setAttribute('aria-current','page')
   else x.removeAttribute('aria-current')
  }
 })
 const ref=document.referrer?new URL(document.referrer):null
 const routes={'/group':'组卷编辑','/single':'单题查询','/wiki':p.has('wiki')?'组卷篮':'WIKI','/tasks':'任务列表','/filter':'筛选结果','/wrong':'错题查询','/monitor':'数据监控','/lecture':'讲义查询'}
 if(ref?.origin===location.origin && ref.pathname!=='/' && history.length>1 && (path==='/result'||p.has('q')||p.has('id')||p.has('wiki')||p.has('from')||p.has('set')||p.has('tag')||p.has('goal')||p.has('class_name')||p.has('series')||p.has('folder')||p.has('preset')||p.has('unit')||p.has('text'))){
  const origin=ref.pathname==='/library'?(ref.searchParams.has('q')?'题目详情':({smart:'智能组卷',study:'统计研究',mine:'我的试卷',student:'学生档案',favorites:'我的收藏'}[ref.searchParams.get('tab')]||'找题结果')):routes[ref.pathname]
  if(origin){
   const back=document.createElement('a')
   back.className='kj-return';back.href=ref.href;back.textContent='← 返回'+origin
   back.onclick=e=>{if(!e.ctrlKey&&!e.metaKey&&!e.shiftKey){e.preventDefault();history.back()}}
   const host=lib?document.querySelector('main'):root
   host.insertAdjacentElement(lib?'afterbegin':'beforeend',back)
   document.body.classList.add('kj-has-back')
  }
 }
})()
