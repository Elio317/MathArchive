const key = 'kj-question-selection';
let selected = JSON.parse(sessionStorage.getItem(key) || '[]');
const save = () => sessionStorage.setItem(key, JSON.stringify(selected));
function button(label, action) {
  const item = document.createElement('button');
  item.type = 'button';
  item.textContent = label;
  item.onclick = action;
  return item;
}
function update() {
  for (const item of document.querySelectorAll('[data-select]')) {
    item.disabled = selected.includes(item.dataset.select);
    item.textContent = item.disabled ? '已选入' : '加入试卷';
  }
  const badges = document.querySelectorAll('#paper-count,#nav-paper-count');
  for (const count of badges) {
    count.textContent = count.dataset.fixed ? count.dataset.fixed : '已选 ' + selected.length + ' 题';
    count.hidden = count.id === 'nav-paper-count' ? selected.length === 0 : false;
  }
  const list = document.querySelector('#selection');
  if (!list) return;
  list.replaceChildren();
  selected.forEach((qid, index) => {
    const row = document.createElement('article');
    const heading = document.createElement('a');
    heading.href = '/?view=detail&qid=' + qid;
    heading.textContent = (index + 1) + '.　' + qid;
    row.append(heading);
    for (const [label, delta] of [['上移', -1], ['下移', 1]]) {
      const target = index + delta;
      const move = button(label, () => {
        [selected[index],selected[target]] = [selected[target],selected[index]];
        save(); update();
      });
      move.disabled = target < 0 || target >= selected.length;
      row.append(move);
    }
    row.append(button('移除', () => { selected.splice(index,1);save();update(); }));
    list.append(row);
  });
  if (!selected.length) list.textContent = '试卷为空，请从检索结果或题目详情加入题目。';
  document.querySelector('#prepare').disabled = !selected.length;
}
for (const item of document.querySelectorAll('[data-select]')) {
  item.onclick = () => { selected.push(item.dataset.select);save();update(); };
}
const clearBtn = document.querySelector('#clear-paper');
if (clearBtn) clearBtn.onclick = () => { selected = []; save(); update(); };
const loss = document.querySelector('#add-loss');
if (loss) loss.onclick = () => {
  selected = [...new Set([...selected, ...JSON.parse(loss.dataset.ids)])];
  save();
  location.assign('/?view=paper');
};
const prepare = document.querySelector('#prepare');
if (prepare) prepare.onclick = async () => {
  const status = document.querySelector('#paper-status');
  const lecture = prepare.dataset.lecture;
  const sequence = lecture ? JSON.parse(prepare.dataset.sequence) : null;
  const draft = sequence ? sequence.map(item => item[0]) : [...selected];
  const frame = document.createElement('iframe');
  frame.title = 'PDF 导出设置';
  const container = document.querySelector('#engine');
  container.replaceChildren();
  prepare.disabled = true;
  try {
    status.textContent = '正在加载本机 PDF 引擎与题图…';
    const expression = lecture || draft.join(',');
    const loaded = new Promise((resolve,reject) => {frame.onload = resolve; frame.onerror = reject;});
    frame.src = '/pdf-engine?expression=' + encodeURIComponent(expression);
    container.append(frame);
    await loaded;
    const win = frame.contentWindow;
    const items = (await win.KJExport.select(expression)).items;
    const ids = items.map(item => item.qid);
    if (sequence && JSON.stringify(items.map(item => [item.qid, item.block])) !== JSON.stringify(sequence)) {
      throw Error('离线引擎与数据库的讲义条目或板块顺序不一致');
    }
    if (ids.join(',') !== draft.join(',')) throw Error('导出引擎的题号与当前试卷不一致');
    const files = [];
    for (const qid of new Set(draft)) {
      const response = await fetch('/question-image?qid=' + qid);
      if (!response.ok) throw Error(qid+' 缺少题图');
      files.push(new win.File([await response.blob()],qid+'.png',{type:'image/png'}));
    }
    win.KJExport.setFiles(files);
    const field = win.document.querySelector('#pid');
    field.value = expression;
    field.dispatchEvent(new win.Event('input'));
    field.readOnly = true;
    status.textContent = '已载入 '+ids.length+' 题。请核对下方选项并导出。修改试卷后请重新载入。';
    frame.hidden = false;
  } catch (error) {
    container.replaceChildren();
    status.textContent = '导出准备失败：'+error.message;
  } finally { prepare.disabled = !lecture && !selected.length; }
};
update();
