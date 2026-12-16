const exportDialog = document.getElementById("cardExportDialog");
const selectCard = mountExportForm(exportDialog.querySelector("form"));
function openCardExport(event, expression, title) {
  event.stopPropagation();
  if (!expression) return;
  selectCard(expression, title);
  exportDialog.querySelector("h2").textContent = title + " · 导出设置";
  exportDialog.showModal();
}
exportDialog.querySelector("header button").onclick = () => {if (!exportDialog.querySelector("#submit").disabled) exportDialog.close();};
exportDialog.addEventListener("cancel", e => {
  if (exportDialog.querySelector("#submit").disabled) e.preventDefault();
});
exportDialog.addEventListener("click", e => {
  if (e.target === exportDialog && !exportDialog.querySelector("#submit").disabled) {
    const r = exportDialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) exportDialog.close();
  }
});
