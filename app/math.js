/* 本地公式渲染 + 【编译版】【TeX原文】切换与复制。 */
function renderMath(container) {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const value = node.textContent;
    const parts = [...value.matchAll(/\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$|\\\(([\s\S]+?)\\\)|\\\[([\s\S]+?)\\\]/g)];
    if (!parts.length) continue;
    const output = document.createDocumentFragment();
    let offset = 0;
    for (const part of parts) {
      output.append(value.slice(offset,part.index));
      const span = document.createElement('span');
      try {
        katex.render(part[1] ?? part[2] ?? part[3] ?? part[4],span,{
          output:'mathml',displayMode:!!(part[1] || part[4]),trust:false,throwOnError:true
        });
      } catch { span.textContent = part[0]; }
      output.append(span);
      offset = part.index + part[0].length;
    }
    output.append(value.slice(offset));
    node.replaceWith(output);
  }
}
for (const el of document.querySelectorAll('[data-math]')) renderMath(el);
document.addEventListener('click', function (ev) {
  const btn = ev.target.closest('.tex-toggle');
  if (!btn) return;
  const group = btn.dataset.group;
  document.querySelectorAll('[data-tv="'+group+'"]').forEach(function (el) {
    el.hidden = el.dataset.view !== btn.dataset.view;
    if (el.dataset.view === 'compiled' && !el.hidden) renderMath(el);
  });
  document.querySelectorAll('.tex-toggle[data-group="'+group+'"]').forEach(function (b) {
    b.disabled = b === btn;
  });
});
document.addEventListener('click', function (ev) {
  const btn = ev.target.closest('.tex-copy');
  if (!btn) return;
  const el = document.querySelector('[data-raw="'+btn.dataset.raw+'"]');
  const text = el ? el.textContent : '';
  const done = function (ok) {
    btn.textContent = ok ? '已复制' : '复制失败';
    setTimeout(function () { btn.textContent = '复制原文'; }, 1200);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
  } else {
    const ta = document.createElement('textarea');
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { done(document.execCommand('copy')); } catch { done(false); }
    ta.remove();
  }
});
