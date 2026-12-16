function exportButton(expression, title) {
  const attr = value => String(value).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;");
  return '<button type="button" class="card-export" data-expression="' + attr(expression || "") +
    '" data-title="' + attr(title) + '"' + (expression ? '' : ' disabled title="暂无对应题"') + '>导出 PDF</button>';
}
document.addEventListener("click", event => {
  const button = event.target.closest(".card-export");
  if (!button || !button.hasAttribute("data-expression")) return;
  let selection=button.dataset.expression;
  if(button.closest(".dhead")){
    const groups=sectionEntries(button.closest(".dblock"));
    groups.push({title:button.dataset.title,expression:selection});
    selection=groups;
  }
  openCardExport(event,selection,button.dataset.title);
}, true);
