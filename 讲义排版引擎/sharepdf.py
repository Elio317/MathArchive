"""300 DPI page images with bounded palette error and lossless RGB fallback. Never import any source objects or metadata."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import os
import zlib
import struct
FRAME = struct.Struct("<IddIIII")
import fitz
from PIL import Image

DPI = 300

def palette_for(image):
    # Pillow caches palette lookups in 6-bit/channel cells. Match their coordinates,
    # but publish the dominant original RGB values, including paper and solid inks.
    sample = image.resize((500, 702), Image.Resampling.NEAREST)
    sample_colors = sample.getcolors(8192)
    if sample_colors is None:
        return None  # Continuous tone pages retain the original RGB stream.
    popular = sorted(sample_colors, reverse=True)[:24]
    colors = {}
    def add(rgb):
        colors.setdefault(bytes(c & 252 for c in rgb), bytes(rgb))
    add((255,255,255))
    add((0,0,0))
    for _,rgb in popular:
        add(rgb)
    for v in range(4,252,8):
        add((v,v,v))
    raw = sample.quantize(184, method=Image.Quantize.MAXCOVERAGE).getpalette()
    for i in range(0,len(raw),3):
        add(raw[i:i+3])
    return colors

def indexed(image):
    colors=palette_for(image)
    if not colors:return None
    lookup = Image.new("P",(1,1))
    lookup.putpalette(b"".join(colors))
    # Compare every distinct source colour once and weight by its exact pixel
    # count. No dithering means the palette lookup is independent of position.
    counts = image.getcolors(16384)
    if not counts:
        return None
    probes = Image.new("RGB",(len(counts),1))
    probes.putdata([rgb for _,rgb in counts])
    mapped = probes.quantize(palette=lookup,dither=Image.Dither.NONE)
    table = list(colors.values())
    error = outliers = 0
    n = image.width*image.height*3
    for (weight,(r,g,b)),index in zip(counts,mapped.tobytes(),strict=True):
        rr,gg,bb = table[index]
        dr,dg,db = abs(r-rr),abs(g-gg),abs(b-bb)
        if max(dr,dg,db)>32:
            return None
        outliers += weight*((dr>15)+(dg>15)+(db>15))
        error += weight*(dr*dr+dg*dg+db*db)
    if error>n or outliers*10000>n:
        return None
    pic = image.quantize(palette=lookup,dither=Image.Dither.NONE)
    pic.putpalette(b"".join(table))
    return pic

def compress(samples, width, height):
    # Preserve every spatial sample. Reject any page with an excessive local
    # deviation, many outliers or an RMS error over one 8-bit level.
    image = Image.frombytes("RGB",(width,height),samples)
    pic = indexed(image)
    if pic is not None:
        palette = pic.getpalette()
        space = f"[/Indexed /DeviceRGB {len(palette)//3-1} <{bytes(palette).hex()}>]"
        return space,zlib.compress(pic.tobytes(),5)
    return "/DeviceRGB",zlib.compress(samples,3)

def flatten(source, target, lock, progress, *, frames=None):
    # The output is still inside generate()'s unpublished transaction directory.
    with lock:
        doc = fitz.open(source) if frames is None else None
        count = len(doc) if doc is not None else frames[-1][1]
    try:
        with target.open("xb") as out:
            offsets = [0]

            def write(text):
                out.write(text.encode("ascii"))

            def obj(data, stream=None):
                offsets.append(out.tell())
                write(f"{len(offsets)-1} 0 obj\n")
                if stream is None:
                    write(data)
                else:
                    write(f"<<{data} /Length {len(stream)}>>\nstream\n")
                    out.write(stream)
                    write("\nendstream")
                write("\nendobj\n")

            out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
            obj("<< /Type /Catalog /Pages 2 0 R >>")
            kids = " ".join(f"{3+3*i} 0 R" for i in range(count))
            obj(f"<< /Type /Pages /Count {count} /Kids [{kids}] >>")
            def emit(i,w,h,width,height,result):
                space,data=result
                num = 3 + i*3
                obj(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.6f} {h:.6f}] "
                    f"/Resources << /XObject << /P {num+1} 0 R >> >> /Contents {num+2} 0 R >>")
                obj(f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
                    f"/ColorSpace {space} /BitsPerComponent 8 /Filter /FlateDecode", data)
                del data
                obj("", f"q {w:.6f} 0 0 {h:.6f} 0 0 cm /P Do Q".encode("ascii"))
            workers=worker_count(count)
            if frames is not None:
                join_frames(frames,emit,progress)
            elif workers>1:
                parallel(source,count,workers,emit,progress)
            else:
                # Only independent image encoding runs concurrently. The renderer is locked; the output order is fixed.
                workers=min(3,max(1,(os.cpu_count() or 2)//3))
                pending=deque()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for i in range(count):
                        progress(f"整页像素化 · 第 {i+1}/{count} 页 · {DPI} DPI")
                        with lock:
                            page=doc[i]
                            w,h=page.rect.width,page.rect.height
                            pix=page.get_pixmap(dpi=DPI,colorspace=fitz.csRGB,alpha=False)
                            pending.append((i,w,h,pix.width,pix.height,pool.submit(encode_bytes,pix.samples,pix.width,pix.height)))
                            del pix,page
                        if len(pending)>=workers:
                            args=pending.popleft()
                            emit(*args[:-1],args[-1].result())
                    while pending:
                        args=pending.popleft()
                        emit(*args[:-1],args[-1].result())
            start = out.tell()
            if start >= 10**10:
                raise ValueError("像素版超过单份文件上限，请分卷生成")
            write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n")
            for offset in offsets[1:]:
                write(f"{offset:010d} 00000 n \n")
            write(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n")
    finally:
        with lock:
            if doc is not None:doc.close()
    progress("核验像素版页数与图层")
    with lock, fitz.open(target) as check:
        if check.is_repaired or len(check)!=count or any(
                len(page.get_images())!=1 or page.get_fonts() for page in check):
            raise RuntimeError("像素版校验失败，未发布文件")

# Separate processes keep MuPDF and Pillow state private. Send only compressed
# pixels through temporary files. Buffered writes avoid one file per page.

def accelerator():
    if os.name!="nt":return None
    from pathlib import Path
    import ctypes as ct
    try:
        dll=ct.CDLL(str(Path(__file__).with_name("kj_color.dll").resolve()))
        sample=dll.kj_sample
        sample.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_size_t,ct.c_void_p]
        sample.restype=None
        mapper=dll.kj_map
        mapper.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_char_p,ct.c_size_t,ct.c_void_p,ct.c_void_p]
        mapper.restype=ct.c_int
        return mapper,sample
    except (OSError,AttributeError):
        return None

_fast=accelerator()

def encode_pixmap(pix):
    if _fast is None:
        return compress(pix.samples_mv,pix.width,pix.height)
    if pix.n!=3 or pix.stride!=3*pix.width:raise ValueError("页面必须为连续 RGB")
    return encode_bytes(pix.samples_mv,pix.width,pix.height,pix.samples_ptr)

def encode_bytes(samples,width,height,ptr=None):
    if _fast is None:return compress(samples,width,height)
    import ctypes as ct
    if width<1 or height<1 or len(samples)!=3*width*height:raise ValueError("页面尺寸与像素不符")
    if ptr is None:ptr=ct.c_char_p(samples)
    size=width*height
    preview=ct.create_string_buffer(500*702*3)
    _fast[1](ptr,width,height,preview)
    colors=palette_for(Image.frombytes("RGB",(500,702),preview.raw))
    if colors:
        rgb=b"".join(colors.values())
        assert rgb[:3]==bytes([255]*3)
        pixels=bytearray(size)
        if _fast[0](ptr,size,rgb,len(colors),ct.addressof(ct.c_ubyte.from_buffer(pixels)),ct.create_string_buffer(64**3)):
            return f"[/Indexed /DeviceRGB {len(colors)-1} <{rgb.hex()}>]",zlib.compress(pixels,5)
    return "/DeviceRGB",zlib.compress(samples,3)

def stripe(source, target, first, last, *, offset=0, silent=False):
    with fitz.open(source) as doc, open(target,'xb') as out:
        for i in range(first,last):
            page=doc[i-offset]
            pix=page.get_pixmap(dpi=DPI,colorspace=fitz.csRGB,alpha=False)
            space,data=encode_pixmap(pix)
            desc=space.encode('ascii')
            out.write(FRAME.pack(i,page.rect.width,page.rect.height,pix.width,pix.height,len(desc),len(data)))
            out.write(desc)
            out.write(data)
            del pix,data,page
            if not silent and ((i-first)%5==4 or i+1==last):
                print(i+1-first,flush=True)
            if (i-first)%16==15:fitz.TOOLS.store_shrink(20)

def worker_count(count):
    if count < 36:return 1
    cpu=os.cpu_count() or 2
    limit=min(20,max(1,cpu-3),max(1,count//15))
    if os.name=="nt":
        import ctypes
        # Reserve 2 GiB for other applications and budget 450 MiB for each renderer.
        state=(ctypes.c_ulonglong*8)()
        state[0]=64
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
            limit=min(limit,max(1,(state[2]//1048576-2048)//450))
    return limit

def parallel(source, count, workers, emit, progress):
    import tempfile, subprocess, sys
    from pathlib import Path
    from threading import Lock,Timer
    with tempfile.TemporaryDirectory(dir=source.parent) as temp:
        completed={}
        gate=Lock()
        def encode(job):
            lo,hi,path=job
            args=[sys.executable,'-E','-s','-B','-X','utf8',__file__,str(source),str(path),str(lo),str(hi)]
            with subprocess.Popen(args,stdout=subprocess.PIPE,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                timeout=Timer(900,proc.kill)
                timeout.start()
                try:
                    for line in proc.stdout:
                        if not line.strip().isdigit():continue
                        with gate:
                            completed[lo]=int(line)
                            progress(f"压缩与颜色核验 · {sum(completed.values())}/{count} 页")
                    if proc.wait():raise RuntimeError(f"像素化第 {lo+1}–{hi} 页失败，未发布文件")
                finally:
                    timeout.cancel()
                    if proc.poll() is None:proc.kill()
        jobs=[(count*i//workers,count*(i+1)//workers,Path(temp)/str(i)) for i in range(workers)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            progress(f"并行像素化 · {count} 页 · {workers} 组 · {DPI} DPI")
            list(pool.map(encode,jobs))
        join_frames(jobs,emit,progress)


def join_frames(jobs,emit,progress):
    expected=0
    progress("按原页序写入成品")
    for lo,hi,path in jobs:
        if lo!=expected or hi<=lo:raise ValueError("分段页码不连续")
        expected=hi
        with path.open("rb") as src:
            for i in range(lo,hi):
                n,w,h,pw,ph,k,size=FRAME.unpack(src.read(FRAME.size))
                if n!=i or not (0<k<2000 and 0<size<4*pw*ph):
                    raise ValueError("压缩页序或长度异常")
                space=src.read(k).decode('ascii')
                data=src.read(size)
                if len(data)!=size:raise ValueError("压缩结果不完整")
                emit(i,w,h,pw,ph,(space,data))
            if src.read(1):raise ValueError("压缩页数异常")
        path.unlink()

if __name__=="__main__":
    import sys
    stripe(sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
