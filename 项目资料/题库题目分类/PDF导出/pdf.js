/* Measurements in PDF points. TeX 10pt is 9.96264 PDF points. */
window.KJDocument = class {
  constructor(title, scale, math, watermark) {
    this.title=title;
    this.originals=[];
    this.scale=scale;
    this.body=10*72/72.27*scale;
    this.math=math;
    this.fieldLeading=22.5*scale;
    this.pdf=new jspdf.jsPDF({unit:"pt",format:"a4",compress:true,putOnlyUsedFonts:true});
    for(const [face,bytes] of Object.entries(KJFonts)){
      this.pdf.addFileToVFS(face+".ttf",bytes);
      this.pdf.addFont(face+".ttf",face,"normal");
    }
    this.pdf.setProperties({title,creator:"MathArchive"});
    this.watermark=watermark;
    this.mark=this.makeWatermark(watermark);
    this.pageBackground();
    this.y=146;
  }
  makeWatermark(mark) {
    if(!mark?.enabled || !mark.text.trim() || !mark.opacity) return null;
    const canvas=document.createElement("canvas");
    canvas.width=1191;canvas.height=1684;
    const ctx=canvas.getContext("2d");
    ctx.scale(2,2);
    ctx.font='26px "Microsoft YaHei",sans-serif';
    ctx.fillStyle="rgba(0,0,0,"+(Math.max(0,Math.min(mark.opacity,30))/100)+")";
    ctx.textAlign="center";ctx.textBaseline="middle";
    for(let row=0;row<6;row++)for(let col=0;col<3;col++){
      ctx.save();ctx.translate(54+col*255+(row%2)*72,60+row*157);
      ctx.rotate(-Math.PI/6);ctx.fillText(mark.text,0,0,228);ctx.restore();
    }
    return canvas;
  }
  pageBackground(){
    if(!this.mark)return;
    this.markData??=this.mark.toDataURL("image/png");
    this.pdf.addImage(this.markData,"PNG",0,0,595.28,841.89,"page-watermark","FAST");
  }
  newPage(){this.pdf.addPage();this.pageBackground();this.y=72;}
  ensure(height){if(this.y+height>778 && this.y>72)this.newPage();}
  face(ch,bold=false) {
    return /^[\x20-\x7e–—]$/.test(ch)?(bold?"LMRoman12-Bold":"LMRoman10-Regular"):(bold?"NotoSansCJKsc":"NotoSerifCJKsc");
  }
  runs(text,bold){
    const runs=[];
    for(const ch of text){const face=this.face(ch,bold),last=runs.at(-1);
      if(last?.face===face)last.value+=ch;else runs.push({face,value:ch});}
    return runs;
  }
  measure(run,size){
    this.pdf.setFont(run.face).setFontSize(size);
    return this.pdf.getTextWidth(run.value);
  }
  titleRuns(text,size,bold){
    const parts=[];
    for(const run of this.runs(text,bold)){
      const font=this.pdf.getFont(run.face).metadata;
      let buffer="";
      const flush=()=>{if(buffer){const r={face:run.face,value:buffer};parts.push({...r,width:this.measure(r,size)});buffer="";}};
      for(const ch of run.value){
        if(font.characterToGlyph(ch.codePointAt(0))){buffer+=ch;continue;}
        flush();
        const canvas=document.createElement("canvas");
        canvas.width=canvas.height=128;
        const ctx=canvas.getContext("2d");ctx.font=(bold?"bold ":"")+'80px "Microsoft YaHei",sans-serif';
        ctx.fillText(ch,3,90);
        parts.push({canvas,width:ctx.measureText(ch).width*size/80});
      }
      flush();
    }
    return parts;
  }
  titleWidth(text,size,bold){return this.titleRuns(text,size,bold).reduce((n,p)=>n+p.width,0);}
  titleText(text,x,y,size,bold){
    for(const part of this.titleRuns(text,size,bold)){
      if(part.canvas)this.pdf.addImage(part.canvas.toDataURL(),"PNG",x-3*size/80,y-90*size/80,128*size/80,128*size/80);
      else this.text(part.value,x,y,size,0,bold);
      x+=part.width;
    }
  }
  width(text,size,bold=false){return this.runs(text,bold).reduce((n,r)=>n+this.measure(r,size),0);}
  text(text,x,y,size=this.body,gray=0,bold=false){
    this.pdf.setTextColor(...(Array.isArray(gray)?gray:[gray]));
    for(const run of this.runs(text,bold)){const width=this.measure(run,size);this.pdf.text(run.value,x,y);x+=width;}
  }
  /* Layout: one or more fixed-position prefix segments on the first line,
     then value text flowing from the last segment, continuation lines hung
     at indent. leading defaults to single spacing; pass opts.leading to fix. */
  paraSegments(segments,value,opts={}){
    const size=opts.size??this.body,gray=opts.gray??0,bold=opts.bold??false;
    const x=opts.x??82.5,width=opts.width??455,indent=opts.indent??82.5,firstPos=opts.firstPos??null;
    const fragments=value.match(/\$[^$]+\$|[A-Za-z0-9]+|[\s\S]/g)||[];
    const segs=[];let pos=x;
    for(const seg of segments){
      const w=this.width(seg.text,size,bold);
      segs.push({text:seg.text,px:seg.x,w});
      if(seg.x+w>pos)pos=seg.x+w;
    }
    let line=[],advance=0,ascent=size,descent=size*.25,onFirst=true;
    let start=firstPos??pos,avail=x+width-start;
    const flush=()=>{
      const leading=Math.max(opts.leading??size*1.8,ascent+descent+2);
      this.ensure(leading);
      let p=start,buffer="";
      const drawText=()=>{if(buffer){this.text(buffer,p,this.y+ascent,size,gray,bold);p+=this.width(buffer,size,bold);buffer="";}};
      for(const part of line){
        if(part.px!==undefined){drawText();this.text(part.text,part.px,this.y+ascent,size,0,bold);continue;}
        if(!part.art){buffer+=part.text;continue;}
        drawText();
        const [w,h,base,png]=part.art,f=part.factor;
        this.pdf.addImage("data:image/png;base64,"+png,"PNG",p,this.y+ascent-base*f,w*f,h*f,"math:"+part.text,"FAST");
        p+=w*f;
      }
      drawText();this.y+=leading;
      line=[];advance=0;ascent=size;descent=size*.25;onFirst=false;
      start=indent;avail=x+width-start;
    };
    if(segs.length)line.push(...segs);
    for(const text of fragments){
      if(text==="\n"){flush();continue;}
      const art=text.startsWith("$")?this.math[text.slice(1,-1)]:null;
      const factor=art?Math.min(size/(10*72/72.27),avail/art[0]):1;
      const w=art?art[0]*factor:this.width(text,size,bold);
      if(advance+w>avail && (!onFirst || line.length>segs.length))flush();
      line.push({text,art,factor});advance+=w;
      if(art){ascent=Math.max(ascent,art[2]*factor);descent=Math.max(descent,(art[1]-art[2])*factor);}
    }
    flush();
  }
  para(value,size=this.body,gray=0,x=82.5,width=455,bold=false,leading){
    return this.paraSegments([],value,{size,gray,x,width,bold,leading,indent:x});
  }
  /* Field row per original G handout: black label + half-width colon at x,
     value starting at label end + 7.2pt, continuation hung at valueX. */
  field(label,value,color,opts={}){
    const size=opts.size??this.body,x=opts.x??82.5;
    const valueX=opts.valueX??x+this.width(label,size)+7.2;
    this.paraSegments([{text:label+":",x}],value,{size,gray:color,x,width:opts.width??455,indent:valueX,firstPos:valueX,leading:opts.leading??this.fieldLeading});
  }
  /* Label-only row (usage record / objectives), value on the next line. */
  fieldLabel(label,opts={}){
    const size=opts.size??this.body,x=opts.x??82.5;
    this.paraSegments([{text:label+":",x}],"",{size,x,width:opts.width??455,leading:opts.leading??this.fieldLeading});
  }
  /* 课时目标 entry: "1." right-aligned at 77.5, K code at 82.5, text after. */
  objectiveRow(num,code,value,opts={}){
    const size=opts.size??this.body,x=opts.x??82.5;
    const numX=77.5-this.width(num,size);
    const valueX=x+this.width(code,size)+9.2;
    this.paraSegments([{text:num,x:numX},{text:code,x}],value,{size,gray:opts.gray??0,x,width:opts.width??455,indent:x,firstPos:valueX,leading:opts.leading??size*1.8});
  }
  /* Question row: "1." right-aligned at 77.5, "(019238)" at 82.5, stem after. */
  questionRow(num,id,value,opts={}){
    const size=opts.size??this.body,x=opts.x??82.5;
    const numX=77.5-this.width(num,size);
    const valueX=x+this.width(id,size)+9.2;
    this.paraSegments([{text:num,x:numX},{text:id,x}],value,{size,gray:opts.gray??0,x,width:opts.width??455,indent:x,firstPos:valueX,leading:opts.leading??size*1.8});
  }
  drawTitle(title){
    const size=12*72/72.27*this.scale,rows=[];
    let row="",width=0;
    for(const ch of title){
      const w=this.titleWidth(ch,size,true);
      if(row && width+w>475){rows.push(row);row="";width=0;}
      row+=ch;width+=w;
    }
    if(row)rows.push(row);
    this.y=81.96;
    for(const line of rows){
      this.ensure(size*1.5);
      this.titleText(line,(595.28-this.titleWidth(line,size,true))/2,this.y,size,true);
      this.y+=size*1.5;
    }
    this.y-=3*this.scale;
  }
  /* Section title: ordinal at x=57.6 and name at x=77.5 as separate spans
     (no 顿号), both SimHei. pre/post control spacing before/after. */
  section(title,{pre=8,post=10}={}){
    const size=this.body;
    this.ensure(48*this.scale);this.y+=pre*this.scale;
    const m=/^([一二三四五六七八九十]+)、(.+)$/.exec(title);
    if(m){
      this.text(m[1],57.6,this.y+size,size,0,true);
      this.text(m[2],77.5,this.y+size,size,0,true);
    }else{
      this.text(title,57.6,this.y+size,size,0,true);
    }
    this.y+=Math.max(size*1.8,size*1.25+2)+post*this.scale;
  }
  original(book,page,height,scale){
    // Keep the selected type size. Wider settings use the page's full safe print area.
    const factor=Math.min(scale, (595.28-2*20)/457,670/height),w=457*factor,h=height*factor;
    this.ensure(h+3);
    this.originals.push({book,page,height,x:Math.min(82.5,595.28-20-w),y:this.y,w,h,destination:this.pdf.getNumberOfPages()});
    this.y+=h+3;
  }
  async placeInline(img,w,h,x,rowY){
    // 题干与题号同行（原件版式）：图像顶部对齐题号行顶部，x 从题号 ID 之后开始；不推进 this.y。
    const jpg=await new Promise(r=>img.canvas.toBlob(r,"image/jpeg",.95));
    this.pdf.addImage(new Uint8Array(await jpg.arrayBuffer()),"JPEG",x,rowY,w,h);
    img.canvas.width=img.canvas.height=1;
  }
  originalInline(book,page,height,x,y,w,h){
    // 矢量题干（单段）与题号同行：记录放置参数，由 KJOriginals.merge 统一嵌入；不推进 this.y。
    this.originals.push({book,page,height,x,y,w,h,destination:this.pdf.getNumberOfPages()});
  }
  async place(img,w,h) {
    const x=82.5;
    if(this.mark){
      const ctx=img.canvas.getContext("2d");
      ctx.save();ctx.scale(img.canvas.width/w,img.canvas.height/h);
      // Bake a centered impression into even a short, one-line question.
      const rows=Math.max(1,Math.round(h/120)), cols=Math.max(1,Math.round(w/245));
      const cellWidth=w/cols,cellHeight=h/rows;
      const size=Math.min(24,cellHeight*.8,cellWidth*.66);
      ctx.font=size+'px "Microsoft YaHei",sans-serif';
      ctx.textAlign="center";ctx.textBaseline="middle";
      ctx.fillStyle="rgba(0,0,0,"+Math.min(30,this.watermark.opacity)/100+")";
      for(let row=0;row<rows;row++)for(let col=0;col<cols;col++){
        ctx.save();ctx.translate((col+.5)*cellWidth,(row+.5)*cellHeight);
        const length=Math.min(ctx.measureText(this.watermark.text).width,cellWidth*.88);
        ctx.rotate(-Math.min(Math.PI/6,Math.atan2(cellHeight*.65,Math.max(length,1))));
        ctx.fillText(this.watermark.text,0,0,cellWidth*.88);ctx.restore();
      }
      ctx.restore();
    }
    const jpg=await new Promise(r=>img.canvas.toBlob(r,"image/jpeg",.95));
    this.pdf.addImage(new Uint8Array(await jpg.arrayBuffer()),"JPEG",x,this.y,w,h);
    img.canvas.width=img.canvas.height=1;this.y+=h+3;
  }
  bookmark(label){this.pdf.outline.add(null,label,{pageNumber:this.pdf.getNumberOfPages()});}
  save(){
    const count=this.pdf.getNumberOfPages(),size=this.body;
    let heading=this.title;
    if(this.titleWidth(heading,size)>270){
      heading="";
      for(const ch of this.title){
        if(this.titleWidth(heading+ch+"…",size)>270)break;
        heading+=ch;
      }
      heading+="…";
    }
    for(let n=1;n<=count;n++){
      this.pdf.setPage(n);
      if(n%2===1)this.text("MathArchive 演示版",57.6,43.5,size);
      this.titleText(heading,(595.28-this.titleWidth(heading,size))/2,43.5,size,false);
      const label="– "+n+" of "+count+" –";this.text(label,537.7-this.width(label,size),43.5,size);
      this.pdf.setDrawColor(0).setLineWidth(.4).line(57.6,47.3,537.7,47.3);
    }
    return KJOriginals.merge(this.pdf.output("blob"),this.originals);
  }
};
