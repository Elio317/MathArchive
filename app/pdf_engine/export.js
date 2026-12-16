/* Shared by the question selector and the student record page. */
window.KJExport = (() => {
  let directory, files, bank;
  const answers = new Map();
  function ready() {
    if (!bank) bank = window.__KJBank || {};
    return bank;
  }
  function answer(qid) {
    const prefix = qid.slice(0,3);
    if (!answers.has(prefix)) {
      const node = document.getElementById("answer-" + prefix);
      answers.set(prefix, node ? JSON.parse(node.textContent) : {});
    }
    return answers.get(prefix)[qid] || {};
  }
  const fieldLabels = {difficulty:"年级正确率",source:"来源",tags:"标签",lecture:"讲义",objectives:"课时目标"};
  const defaults = {difficulty:true,source:true,tags:true,lecture:true,objectives:false};
  function settings(container, allowEventGrade=false) {
    const controls={};
    for(const [key,label] of Object.entries(fieldLabels)) {
      const wrap=document.createElement("label"),box=document.createElement("input");
      box.type="checkbox";box.name=key;box.checked=defaults[key];controls[key]=box;
      wrap.append(box," "+label);container.append(wrap);
    }
    const grades=document.createElement("span");
    grades.className="grade-options";grades.setAttribute("role","group");grades.setAttribute("aria-label","正确率参考年级");
    grades.append("参考年级");
    const choices=[];
    for(const grade of ["高一","高二","高三",...(allowEventGrade?["错题时年级"]:[])]){
      const label=document.createElement("label"),box=document.createElement("input");
      box.type="checkbox";box.name="grade";box.value=grade;box.checked=grade==="高三";
      label.append(box,grade);grades.append(label);choices.push(box);
    }
    container.append(grades);
    controls.difficulty.onchange=()=>choices.forEach(box=>box.disabled=!controls.difficulty.checked);
    const wm=document.createElement("fieldset");
    wm.className="watermark-fields";
    wm.innerHTML='<legend>水印</legend><label><input name="watermark" type="checkbox" checked> 添加水印</label><label>文字 <input name="watermarkText" type="text" value="MathArchive 演示版" maxlength="60"></label><label>深浅 <input name="watermarkOpacity" type="range" min="1" max="30" value="8"><output>8%</output></label>';
    container.after(wm);
    const toggle=wm.querySelector("[name=watermark]"),text=wm.querySelector("[name=watermarkText]"),opacity=wm.querySelector("input[type=range]");
    toggle.onchange=()=>{text.disabled=opacity.disabled=!toggle.checked;};
    opacity.oninput=()=>{wm.querySelector("output").textContent=opacity.value+"%";};
    const edition=container.ownerDocument.getElementById("edition"),filter=container.ownerDocument.getElementById("usageFilter");
    const includeUsage=container.ownerDocument.getElementById("includeUsage");
    function updateUsage(){
      includeUsage.disabled=!["teacher","teacher_simple"].includes(edition.value);
      filter.disabled=includeUsage.disabled || !includeUsage.checked;
    }
    edition.onchange=includeUsage.onchange=updateUsage;
    updateUsage();
    return ()=>{
      const selected=choices.filter(box=>box.checked).map(box=>box.value);
      if(controls.difficulty.checked&&!selected.length)throw Error("请至少选择一个参考年级，或取消勾选年级正确率。");
      return {aiSolution:container.ownerDocument.getElementById("aiSolution").checked,edition:edition.value,includeUsage:includeUsage.checked,usageFilter:filter.value,watermark:{enabled:toggle.checked,text:text.value.trim(),opacity:Number(opacity.value)},fields:Object.fromEntries(Object.entries(controls).map(([k,v])=>[k,v.checked])),grades:selected};
    };
  }
  async function choose(input) {
    if(window.showDirectoryPicker) {
      try {
        let d=await showDirectoryPicker({mode:"read"});
        try {d=await d.getDirectoryHandle("timu_images")} catch {}
        let found = false;
        for await (const entry of d.values()) {
          if (entry.kind === "file" && /^\d{6}\.png$/i.test(entry.name)) {found=true;break;}
        }
        if (!found) throw Error("所选目录中没有六位题号 PNG。");
        directory=d;files=null;return true;
      } catch(e) {
        if(e.name==="AbortError") return false;
        if(e.name==="NotFoundError") throw Error("请选择题库的 timu_images 文件夹。");
        if(!["SecurityError","NotAllowedError","TypeError"].includes(e.name)) throw e;
      }
    }
    input.click();return false;
  }
  function setFiles(list) {
    const m=new Map();
    const entries = Array.from(list);
    const nested = entries.some(f => f.webkitRelativePath?.split("/")[1] === "timu_images");
    for (const file of entries) {
      const parts = (file.webkitRelativePath || file.name).split("/");
      if (nested ? parts[1] !== "timu_images" || parts.length !== 3 : parts.length > 2) continue;
      if (/^\d{6}\.png$/i.test(file.name)) m.set(file.name.toLowerCase(), file);
    }
    if(!m.size) throw Error("所选目录中没有题号图片。");
    files=m;directory=null;
  }
  async function read(q) {
    const name=q+".png";
    if(directory){
      try {return await (await directory.getFileHandle(name)).getFile();}
      catch(e){if(e.name!=="NotFoundError")throw e;}
    }
    return files?.get(name) || null;
  }
  function fetchBank(value, ver) {
    return new Promise((resolve) => {
      const done = (err) => { window.__KJBANK_ERROR = err; resolve(); };
      try {
        const xhr=new XMLHttpRequest();
        xhr.open("GET","/pdf-bank?expression="+encodeURIComponent(value)+"&version="+encodeURIComponent(ver||window.KJ_VERSION||"current"),true);
        xhr.onload = () => {
          try {
            if(xhr.status===200){
              const data=JSON.parse(xhr.responseText);
              window.__KJBank=data.bank||{};
              window.KJFonts=data.fonts||{};
              window.__KJOriginals=data.originals||{stems:{},answers:{},aiSolutions:{}};
              window.__KJVersions=data.versions||{};
              window.__KJOldtexErrors=data.oldtexErrors||{};
              bank=window.__KJBank;
              window.__KJBANK_ERROR=null;
            } else {
              let msg="服务器错误 "+xhr.status;
              try{const err=JSON.parse(xhr.responseText);if(err&&err.error)msg=err.error;}catch(e){}
              window.__KJBANK_ERROR=msg;
            }
          } catch(e) { done("题库数据解析失败："+(e&&e.message||e)); return; }
          resolve();
        };
        xhr.onerror = () => { done("无法连接题库服务"); resolve(); };
        xhr.ontimeout = () => { done("题库服务响应超时"); resolve(); };
        xhr.timeout = 120000;
        xhr.send(null);
      } catch(e) { /* 离线 file:// 下 XHR 失败时降级到内嵌 __KJBank */ done("无法读取题库数据："+(e&&e.message||e)); }
    });
  }
  async function ensure(value, ver) {
    if(!bank.q||!bank.lec){await fetchBank(value,ver);return;}
    for(const raw of value.trim().toUpperCase().split(/[,，;；\n]+/)) {
      const s=raw.trim();
      if(!s) continue;
      if(/^[A-Z]\d{8}$/.test(s)) {
        if(!bank.lec[s]) {await fetchBank(value,ver);return;}
        continue;
      }
      const m=/^(\d{1,6})(?:\s*[:：~～–-]\s*(\d{1,6}))?$/.exec(s);
      if(!m) continue;
      const a=+m[1],b=m[2]?+m[2]:a;
      if(b<a) continue;
      for(let i=a;i<=b;i++) {
        if(!bank.q[String(i).padStart(6,"0")]) {await fetchBank(value,ver);return;}
      }
    }
  }
  async function select(value, ver) {
    ready();
    if(ver && ver !== (window.KJ_VERSION || "current")) {
      window.KJ_VERSION = ver;
      await fetchBank(value, ver);
    }
    await ensure(value,ver);
    if(!bank.q||!bank.lec){
      throw Error("题库数据加载失败："+(window.__KJBANK_ERROR||"请刷新页面后重试"));
    }
    const items=[],seen=new Set(), names=[];
    for(const raw of value.trim().toUpperCase().split(/[,，;；\n]+/)) {
      const s=raw.trim();
      if(bank.lec[s]) {
        if(seen.has(s)) continue;
        seen.add(s);names.push(s+" "+bank.lec[s][0]);
        for(const [qid,block] of (s.startsWith("G") ? [...bank.lec[s][1]].sort((a,b)=>Number(["课后作业","题目"].includes(a[1]))-Number(["课后作业","题目"].includes(b[1]))) : bank.lec[s][1])) items.push({qid,lecture:s,block});
        continue;
      }
      const m=/^(\d{1,6})(?:\s*[:：~～–-]\s*(\d{1,6}))?$/.exec(s);
      if(!m) throw Error("无法识别题号或讲义号："+(s||"空白"));
      const a=+m[1],b=m[2]?+m[2]:a;
      if(b<a) throw Error("题号区间起点大于终点："+s);
      let matched=false;
      for(let i=a;i<=b;i++) {
        const q=String(i).padStart(6,"0");
        if(bank.q[q]) {matched=true;if(!seen.has(q)){seen.add(q);items.push({qid:q})}}
      }
      if(!matched) throw Error("题库中没有 "+s);
    }
    return {items,title:names.length===1&&items.every(i=>i.lecture)?names[0]:"数学练习"};
  }
  async function selectGroups(groups,title,ver){
    const items=[],seen=new Set();
    for(const group of groups){
      if(!group.expression)continue;
      const job=await select(group.expression,ver);
      for(const item of job.items){
        // Distinct handouts retain their sequence, including intentional repeated questions.
        if(!item.lecture && seen.has(item.qid))continue;
        seen.add(item.qid);
        items.push({...item,section:group.title});
      }
    }
    if(!items.length)throw Error("该分组没有可导出的题目。");
    return {title,items};
  }
  async function picture(blob) {
    let bmp;
    if (window.createImageBitmap) bmp = await createImageBitmap(blob);
    else {
      bmp = new Image();
      const url = URL.createObjectURL(blob);
      try {await new Promise((resolve,reject)=>{bmp.onload=resolve;bmp.onerror=()=>reject(Error("题图解码失败"));bmp.src=url;});}
      finally {URL.revokeObjectURL(url);}
    }
    const c=document.createElement("canvas");c.width=bmp.width;c.height=bmp.height;
    const ctx=c.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,c.width,c.height);
    ctx.drawImage(bmp,0,0);bmp.close?.();
    return {w:c.width,h:c.height,canvas:c};
  }
  async function dpi(blob) {
    const data=new DataView(await blob.slice(0,2048).arrayBuffer());
    for(let p=8;p+17<=data.byteLength;p+=12+data.getUint32(p)) {
      if(data.getUint32(p+4)===0x70485973 && data.getUint8(p+16)===1) return Math.round(data.getUint32(p+8)*.0254);
    }
    return 300;
  }
  const day=d=>String(d).replace(/^(\d{4})(\d{2})(\d{2})$/,"$1-$2-$3");
  async function generate(job,progress=()=>{}) {
    ready();
    if(!job.items.length) throw Error("没有可导出的题目。");
    const fields={...defaults,...job.fields};
    const scale=Number(job.font||10)/10;
    const doc=new KJDocument(job.title,scale,bank.math,job.watermark??{enabled:true,text:"MathArchive 演示版",opacity:8});
    const body=doc.body;
    doc.drawTitle(job.title);
    if(job.summary) {
      doc.section("作业分析");
      for(const line of job.summary) doc.para(line,body,0,69.8,468);
      doc.y+=8;
    }
    let section="",lecture="",number=0,blockNumber=0,lectureNumber=0;
    const singleLecture=job.items[0].lecture && job.items.every(i=>i.lecture===job.items[0].lecture);
    function intro(id,items){
      const g=bank.goals[id]||[];
      const linked=[...new Set(items.flatMap(i=>bank.questionGoals[i.qid]||[]))].filter(k=>bank.objectiveText[k]);
      doc.section("一、课时目标");
      if(!g.length && linked.length)doc.para("本讲义题目关联的课时目标",body);
      const codes=g.length?g:linked;
      if(!codes.length)doc.para("暂无已收录的课时目标",body);
      codes.forEach((k,n)=>{
        doc.ensure(body*2.5);
        doc.objectiveRow((n+1)+".",k,bank.objectiveText[k]||"");
        doc.y+=6.8*scale;
      });
      const review=bank.reviews?.[id];
      if(review){
        doc.ensure(72*scale+review[1][0][1]*scale);
        doc.section("二、双基梳理");
        for(const [page,height] of review[1])doc.original(review[0],page,height,scale);
      }
    }
    const isHomework=block=>block==="课后作业" || block==="题目";
    for(let i=0;i<job.items.length;i++) {
      const item=job.items[i],q=String(item.qid).padStart(6,"0");
      const meta=bank.q[q]||["",[],[],{}];
      const ver=window.__KJVersions?.[q]||"current";
      const oldBroken=ver==="old_2022"&&!!window.__KJOldtexErrors?.[q];
      progress(i+1,job.items.length);
      let blob;
      const solutionsOnly=job.edition==="teacher_sols", student=job.edition==="student", withAnswer=job.edition==="withanswer";
      try {if(!solutionsOnly)blob=await read(q);} catch(e){throw Error(q+" 题图读取失败。"+e.message);}
      const vecOriginal=KJOriginals.find(q);
      if(blob && (student||withAnswer||job.aiSolution===false) && await dpi(blob)<150){
        if(!vecOriginal)throw Error(q+" 的题图含完整记录，缺少可分离的题干，无法导出所选版本。");
        blob=null;
      }
      // 矢量优先（2026-12-14，m04988 #5）：A 类题（排版 TeX，book 名如 000001-000986）优先矢量题干；
      // D 类裁片（book 名 p- 前缀）与 E 类仅题图保持原样。图形完整性已全量核验（tex-verify：1553/1553 可矢量优先）。
      if(blob && vecOriginal && !vecOriginal[0].startsWith("p-")) blob=null;
      const original=blob?null:vecOriginal;
      if(!solutionsOnly && !oldBroken && !blob && !original)throw Error("缺少题图 "+q+".png，也没有可用的内嵌题干。");
      let img,density=0,w,h;
      if(solutionsOnly){w=0;h=0;}else if(original){
        w=Math.min(455,455*scale);h=original[1][0][1]*w/457;
      }else{
        density=await dpi(blob);img=await picture(blob);
        const factor=Math.min(455/img.w,(density<150?.42:60/density)*scale,645/img.h);
        w=img.w*factor;h=img.h*factor;
      }
      const group=JSON.stringify([item.section||"",item.lecture||"",item.block||""]);
      const heading=(item.section||item.lecture)&&section!==group;
      if(job.separate&&i) doc.newPage();
      if(item.lecture && lecture!==item.lecture) {
        lecture=item.lecture;blockNumber=0;
        if(!singleLecture) doc.section(sectionNumber(++lectureNumber)+"、"+lecture+" "+bank.lec[lecture][0]);
        const goals=bank.goals[lecture]||[];
        if(lecture.startsWith("G"))intro(lecture,job.items.filter(t=>t.lecture===lecture));
        else if(fields.objectives && goals.length) {doc.section(sectionNumber(++blockNumber)+"、课时目标");goals.forEach((g,n)=>{
          doc.ensure(body*2.5);
          doc.objectiveRow((n+1)+".",g,bank.objectiveText[g]||"");
          doc.y+=6.8*scale;
        })}
      }
      doc.ensure(h+body*2+(heading?body*4:0));
      if(item.lecture?.startsWith("G") && heading){
        const hr=!!bank.reviews?.[item.lecture];
        if(isHomework(item.block))doc.section((hr?"五":"四")+"、课后作业",{pre:5});
        else if(item.block==="知识体验")doc.section((hr?"三":"二")+"、知识体验",{pre:hr?17:8});
        else if(item.block==="巩固新知")doc.section((hr?"四":"三")+"、巩固新知",{pre:5});
        else doc.para(item.block,body,0,69.8,455,true);
      } else if(heading) {doc.section(sectionNumber(++blockNumber)+"、"+(item.block||item.section||"题目"))}
      if(section!==group) number=0;
      section=group;number++;
      doc.bookmark("("+q+")"+(item.date?" "+day(item.date):""));
      doc.questionRow(number+".","("+q+")",item.date?"错题时间："+day(item.date):"");
      if(ver==="old_2022") {
        doc.field(oldBroken?("历史2022版本不可用："+window.__KJOldtexErrors[q]):"版本：历史(2022)·仅历史研究用","",[127,96,0]);
      }
      if(!solutionsOnly && !oldBroken){
        // G20260436 版式修复（TASK-001B）：原件题号与题干首行同行（题目/G20260435二项分布(1).pdf 第10页
        // "1. (019233) 如果一袋中…"），短题干整体放题号右侧、顶部对齐题号行；宽度不足按比例缩小，
        // 字号损失≤25% 才同行，否则题干独立成行。矢量题干仅单段且短小时同行（多段不可拆）。
        const idW=doc.width("("+q+")",body),valueX=82.5+idW+9.2;
        const rowY=doc.y-body*1.8,lineH=body*1.8;
        let inline=false;
        if(!item.date && h>0 && h<=body*3.2 && (!original || original[1].length===1)){
          const k=Math.min(1,(537.7-valueX)/w);
          if(k>=0.75){
            const ww=w*k,hh=h*k;
            if(original)doc.originalInline(original[0],original[1][0][0],original[1][0][1],valueX,rowY,ww,hh);
            else await doc.placeInline(img,ww,hh,valueX,rowY);
            doc.y=rowY+Math.max(lineH,hh);
            inline=true;
          }
        }
        if(!inline){
          if(original)for(const [page,height] of original[1])doc.original(original[0],page,height,scale);
          else await doc.place(img,w,h);
        }
        if(window.__KJ_TRACE)window.__KJ_TRACE.push({q,orig:!!original,parts:original?(original[1]||[]).length:null,w:Math.round(w*100)/100,h:Math.round(h*100)/100,k:Math.round(Math.min(1,(537.7-valueX)/w)*10000)/10000,inline,valueX:Math.round(valueX*100)/100,rowY:Math.round(rowY*100)/100,y:Math.round(doc.y*100)/100});
      }
      if(fields.tags && !student && !withAnswer && !solutionsOnly){
        doc.field("标签",(meta[1]&&meta[1].length)?meta[1].join("; "):"暂无标签",[127,153,204]);
      }
      if(!student && (solutionsOnly || original || density>=150)){
        const extra=KJOriginals.answers(q);
        const images=KJAnswerIds.has(q)?answer(q):{};
        for(const field of (withAnswer?["答案"]:["答案","解答或提示"])){
          if(field==="解答或提示" && job.aiSolution===false && KJOriginals.isAi(q)){
            doc.field("解答或提示","暂无非 AI 解答",[236,0,140]);
          }else if(extra[field]){
            const [book,parts]=extra[field];
            for(const [page,height] of parts)doc.original(book,page,height,scale);
          }else if(images[field]?.length){
            for(const chunk of images[field]){
              const bytes=Uint8Array.from(atob(chunk),c=>c.charCodeAt(0));
              const art=await picture(new Blob([bytes],{type:"image/webp"}));
              const f=Math.min(.5*scale,455/art.w,680/art.h);
              doc.ensure(art.h*f+4);await doc.place(art,art.w*f,art.h*f);
            }
          }else{
            const isAnswer=field==="答案";
            doc.field(isAnswer?"答案":"解答或提示",isAnswer?"暂无答案":"暂无解答或提示",isAnswer?[255,0,0]:[236,0,140]);
          }
        }
      }
      const teacher=["teacher","teacher_simple"].includes(job.edition);
      const isG=item.lecture?.startsWith("G");
      if(teacher && job.includeUsage!==false){
        const filters=(job.usageFilter||"").split(/[,，]/).map(s=>s.trim()).filter(Boolean);
        const classes=(bank.usage[q]||[]).filter(c=>!filters.length||filters.some(f=>c.includes(f)));
        if(classes.length){
          if(isG){
            doc.fieldLabel("使用记录");
            if(job.edition==="teacher_simple")doc.para(classes.length+" 个班级",body);
            else for(const c of classes)doc.para(c,body);
          }else{
            doc.para("使用记录："+(job.edition==="teacher_simple"?classes.length+" 个班级":classes.join("、")),body);
          }
        }
      }
      if(isG && teacher){
        doc.fieldLabel("目标");
        doc.para("暂无目标",body);
        if(fields.source)doc.field("来源",meta[0]||"无数据",0);
      }
      if(!student && !withAnswer && !solutionsOnly){
        if(fields.difficulty){
          const grades=new Set((job.grades || [job.grade||"高三"]).map(g=>g==="错题时年级"?(item.grade||"未知年级"):g));
          doc.para([...grades].map(grade=>{
            const rate=meta[3][grade];
            return grade+"正确率 "+(rate?(100*rate[0]/rate[1]).toFixed(1)+"%":"暂无数据");
          }).join("    "),body);
        }
        if(fields.source && !isG) doc.para("来源："+(meta[0]||"无数据"),body);
        if(fields.lecture) doc.para("讲义："+(meta[2].join(", ")||"无数据"),body);
        if(fields.objectives) {
          const codes=bank.questionGoals[q]||[];
          if(codes.length) codes.forEach((k,n)=>doc.para((n?"":"课时目标：")+k+" "+bank.objectiveText[k],body));
          else doc.para("课时目标：无数据",body);
        }
      }
      if(item.date) {
        if(item.scores?.length) doc.para("小题得分率："+item.scores.map(([n,s])=>"第"+n+"小题 "+Math.round(s*1000)/10+"%").join("，"),body);
      }
      doc.y+=10+(Number(job.space)||0)*28.346;
      if(item.lecture?.startsWith("G") && job.items[i+1]?.lecture!==item.lecture && !isHomework(item.block)){
        doc.section((!!bank.reviews?.[item.lecture]?"五":"四")+"、课后作业",{pre:5});doc.para("暂无已标记的课后作业",body);
      }
      if(!item.lecture)lecture="";
    }
    if(window.__KJBankMeta) window.__KJBankMeta.title = job.title || "数学练习";
    return doc.save();
  }
  function download(blob,name) {
    const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name.replace(/[\\/:*?"<>|\x00-\x1f]/g,"_").slice(0,160)+".pdf";
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000);
  }
  return {settings,ready,choose,setFiles,select,selectGroups,generate,download,needsImages:items=>(items||[]).some(i=>!KJOriginals.find(String(i.qid).padStart(6,"0"))),hasImages:()=>Boolean(directory||files)};
})();
