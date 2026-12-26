function theme(colors){
 for(const k of ['background','primary','accent'])if(/^#[0-9a-f]{6}$/i.test(colors[k]))document.body.style.setProperty('--color-'+k,colors[k])
 localStorage.setItem('flameColors',JSON.stringify(colors))
}
theme(JSON.parse(localStorage.getItem('flameColors')||'{}'))
