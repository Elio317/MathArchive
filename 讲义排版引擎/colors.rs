//! Optional x64 accelerator for the portable app. No I/O, allocation or OS calls.
//! Input RGB comes directly from a live 8-bit, packed MuPDF pixmap. Python owns
//! all buffers, including the zeroed 64^3 cell table and the page-sized output.
#![no_std]

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! { loop { core::hint::spin_loop() } }

// SAFETY: caller supplies disjoint buffers. rgb has 3*n bytes, palette has
// 3*len bytes, indices has n bytes, cells has 262144 initially zero bytes.
// The return value only determines whether to fall back to original RGB.
#[no_mangle]
pub unsafe extern "C" fn kj_map(rgb: *const u8, n: usize, palette: *const u8,
                               len: usize, indices: *mut u8, cells: *mut u8) -> i32 {
    if len<2 || len>254 || n==0 || n>100_000_000 { return 0; }
    let mut error = 0u64;
    let mut outliers = 0usize;
    let mut used = 0;
    for i in 0..n {
        let p = rgb.add(3*i);
        let r = *p as i32;
        let g = *p.add(1) as i32;
        let b = *p.add(2) as i32;
        // Entry zero is always paper white. Do not discard nearly white edges.
        if r & g & b == 255 {
            *indices.add(i) = 0;
            continue;
        }
        let key = ((r>>2)<<12) | ((g>>2)<<6) | (b>>2);
        let entry = cells.add(key as usize);
        if *entry == 0 {
            used+=1;
            if used>16384 {return 0;}
            let mut distance = i32::MAX;
            for j in 0..len {
                let ptr=palette.add(j*3);
                let x = (r&252) - (*ptr as i32 & 252);
                let y = (g&252) - (*ptr.add(1) as i32 & 252);
                let z = (b&252) - (*ptr.add(2) as i32 & 252);
                let d=x*x+y*y+z*z;
                if d<distance {
                    distance=d;
                    *entry=(j+1) as u8;
                    if d==0 {break;}
                }
            }
        }
        let idx=*entry-1;
        let ptr=palette.add(idx as usize*3);
        let x=(r-*ptr as i32).abs();
        let y=(g-*ptr.add(1) as i32).abs();
        let z=(b-*ptr.add(2) as i32).abs();
        if x.max(y).max(z)>32 {return 0;}
        error+=(x*x+y*y+z*z) as u64;
        outliers+=(x>15) as usize+(y>15) as usize+(z>15) as usize;
        *indices.add(i)=idx;
    }
    (error<=3*n as u64 && outliers*10000<=3*n) as i32
}

// Packed RGB, nearest-centre samples for the palette. The full-resolution
// pass above always tests actual pixels, including colours missed here.
#[no_mangle]
pub unsafe extern "C" fn kj_sample(rgb: *const u8, w: usize, h: usize, dest: *mut u8) {
    let dx = w as f64 / 500.0;
    let dy = h as f64 / 702.0;
    let mut y=dy*0.5;
    for j in 0..702 {
        let row=rgb.add(3*w*(y as usize));
        let mut x=dx*0.5;
        for i in 0..500 {
            let p=row.add(3*(x as usize));
            let q=dest.add(3*(j*500+i));
            *q=*p;
            *q.add(1)=*p.add(1);
            *q.add(2)=*p.add(2);
            x+=dx;
        }
        y+=dy;
    }
}
#[no_mangle]
pub static _fltused: i32 = 0;
