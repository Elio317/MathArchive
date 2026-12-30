"""Page verification for the regular compiler and independent XDV shards."""
import fitz
from PIL import Image

def check_edges(doc, progress=lambda x:None, *,skip=0, first=1):
    """Measure a disposable copy without the header and watermark. Preserve native PDF objects."""
    warnings=[]
    tag=b"/KJBody BMC q"
    def bounds(page):
        rects=[r for kind,r in page.get_bboxlog()
               if kind in ("fill-text","fill-image","fill-path","stroke-path") and r[0]<r[2] and r[1]<r[3]]
        if not rects:return fitz.Rect()
        x0,y0,x1,y1=zip(*rects)
        return fitz.Rect(min(x0),min(y0),max(x1),max(y1))
    with fitz.open(doc.name) as probe:
        for page in probe:
            if page.number<skip:continue
            n=page.number-skip+first
            if n%25==1 or n==len(doc):
                progress(f"检查与适配纸张 · 第 {n}/{len(doc)} 页")
            data=page.read_contents()
            body,sep,_=data.partition(b"/KJForeground BMC")
            if not sep or tag not in body or len(page.get_contents())!=1:
                warnings.append(dict(code="EDGE",qid="",field="纸张边界",message=f"第 {n} 页无法分离水印，请检查"))
                continue
            xref=page.get_contents()[0]
            probe.update_stream(xref,body+b" Q",compress=False)
            box=bounds(page)
            w,h=page.rect.width,page.rect.height
            if box.is_empty or min(box.x0,box.y0,w-box.x1,h-box.y1)>=35:
                continue
            # Clipped tiles and PDF paths can have invisible extents beyond the sheet.
            # Only rasterize suspect pages for measurement, never replace vector output.
            if max(abs(v) for v in box)<2200:
                expanded=fitz.Rect(min(0,box.x0)-4,min(0,h-box.y1)-4,max(w,box.x1)+4,max(h,h-box.y0)+4)
                page.set_mediabox(expanded)
                pix=page.get_pixmap(colorspace=fitz.csGRAY,alpha=False)
                ink=Image.frombytes("L",(pix.width,pix.height),pix.samples).point(lambda v:255-v).getbbox()
                page.set_mediabox(fitz.Rect(0,0,w,h))
                if not ink:
                    continue
                visible=fitz.Rect(ink)+(expanded.x0,h-expanded.y1,expanded.x0,h-expanded.y1)
                if min(visible.x0,visible.y0,w-visible.x1,h-visible.y1)>=35:
                    continue
            # A4 XeTeX origin is one inch in from top left. Leave the running head fixed.
            scale=min(1,(w-76)/box.width,(h-102)/box.height)
            x=max(38,min(box.x0,w-38-box.width*scale))
            y=max(64,min(box.y0,h-38-box.height*scale))
            tx=x-72-scale*(box.x0-72)
            ty=72-y+scale*(box.y0-72)
            matrix=f"{scale:.8f} 0 0 {scale:.8f} {tx:.5f} {ty:.5f} cm"
            new=tag+b" "+matrix.encode()+b" "
            probe.update_stream(xref,body.replace(tag,new,1)+b" Q",compress=False)
            if not page.rect.contains(bounds(page)):
                warnings.append(dict(code="EDGE",qid="",field="纸张边界",message=f"第 {n} 页适配后仍有越界，请核对"))
                continue
            doc.update_stream(xref,data.replace(tag,new,1))
            warnings.append(dict(code="FIT",qid="",field="自动适配",page=n,matrix=matrix,
                                 message=f"第 {n} 页正文已调整到纸内，比例 {scale:.1%}，水印与页眉不变"))
    if any(i["code"]=="FIT" for i in warnings):
        doc.saveIncr()
    return warnings




def check_resources(page,first):
    """Check the pgf state before using a converted segment, including image-only output."""
    import re
    stream=page.read_contents()
    if first and b" rg" in stream.partition(b"/KJBody BMC")[0]:
        raise ValueError("分段起始颜色异常")
    for name in set(re.findall(rb"/(pgf@(?:ca|CA)[0-9.]+)\s+gs",stream)):
        if page.parent.xref_get_key(page.xref,"Resources/ExtGState/"+name.decode())[0]=="null":
            raise ValueError(f"第 {page.number+1} 页透明度资源未继承")

if __name__=="__main__":
    # Every process owns one disjoint PDF. Never share MuPDF objects across threads.
    import json,sys
    from pathlib import Path
    first,skip,end=map(int,sys.argv[1:4])
    raster=sys.argv[4:]==["raster"]
    with fitz.open(f"p{first}.pdf") as doc:
        if len(doc)!=end-first+1+skip:raise ValueError("分段页数不符")
        warnings=check_edges(doc,skip=skip,first=first)
        with fitz.open("folios.pdf") as nums:
            if len(nums)<end:raise ValueError("总页码不符")
            for i in range(skip,len(doc)):
                page=doc[i]
                if raster:check_resources(page,first>1 and i==skip)
                page.show_pdf_page(page.rect,nums,first+i-skip-1)
            doc.saveIncr()
    if raster:
        from sharepdf import stripe
        stripe(f"p{first}.pdf",f"f{first}.bin",first-1,end,offset=first-1-skip,silent=True)
    Path(f"p{first}.json").write_text(json.dumps(warnings),"utf8")
