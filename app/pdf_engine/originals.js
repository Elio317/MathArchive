/* Keep TeX glyphs, diagrams and text selectable in the downloaded PDF. */
window.KJOriginals=(()=>{
  let index;
  function database(){
    index??=window.__KJOriginals||{stems:{},answers:{},aiSolutions:{}};
    return index;
  }
  const find=qid=>database().stems[qid];
  const answers=qid=>database().answers[qid]||{};
  function bytes(id){
    const raw=atob(document.getElementById(id).textContent),out=new Uint8Array(raw.length);
    for(let i=0;i<raw.length;i++)out[i]=raw.charCodeAt(i);
    return out;
  }
  function loadBook(book){
    const xhr=new XMLHttpRequest();
    xhr.open("GET","/pdf-original?book="+encodeURIComponent(book),false);
    xhr.overrideMimeType("text/plain; charset=x-user-defined");
    xhr.send(null);
    if(xhr.status!==200) throw Error("原件读取失败："+book);
    const text=xhr.responseText,out=new Uint8Array(text.length);
    for(let i=0;i<text.length;i++)out[i]=text.charCodeAt(i)&255;
    return out;
  }
  async function merge(base,placements){
    const {PDFDocument}=PDFLib;
    const result=await PDFDocument.load(await base.arrayBuffer(),{updateMetadata:false});
    const meta=window.__KJBankMeta;
    if(meta){
      result.setTitle(meta.title||"数学练习");
      result.setSubject("题库数据版本:"+(meta.db_mtime||"未知")+" 表达式:"+(meta.expression||""));
      result.setCreator("MathArchive");
      result.setProducer("MathArchive PDF 引擎");
    }
    if(!placements.length)return new Blob([await result.save({objectsPerTick:150})],{type:"application/pdf"});
    const pages=result.getPages(),groups=new Map();
    for(const item of placements){
      if(!groups.has(item.book))groups.set(item.book,[]);
      groups.get(item.book).push(item);
    }
    for(const [book,items] of groups){
      const source=await PDFDocument.load(loadBook(book),{updateMetadata:false});
      const requested=[...new Map(items.map(i=>[i.page,i])).values()];
      const originalPages=requested.map(i=>source.getPage(i.page));
      const bounds=requested.map((i,n)=>({left:0,right:457,bottom:originalPages[n].getHeight()-i.height,top:originalPages[n].getHeight()}));
      const embeds=await result.embedPages(originalPages,bounds);
      const forms=new Map(requested.map((i,n)=>[i.page,embeds[n]]));
      for(const item of items){
        const p=pages[item.destination-1];
        p.drawPage(forms.get(item.page),{x:item.x,y:p.getHeight()-item.y-item.h,width:item.w,height:item.h});
      }
    }
    return new Blob([await result.save({objectsPerTick:150})],{type:"application/pdf"});
  }
  return {find,answers,merge,isAi:q=>Boolean(database().aiSolutions[q])};
})();
