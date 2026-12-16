/* TASK-001B：引擎数据由实时 /pdf-bank 提供，不再依赖冻结发布件的内嵌数据块。 */
window.KJ_EXPRESSION = window.KJ_EXPRESSION || "";
window.KJ_VERSION = window.KJ_VERSION || "current";
window.__KJBank = {};
window.__KJOriginals = {stems:{},answers:{},aiSolutions:{}};
window.KJFonts = {};
window.KJAnswerIds = new Set();
window.__KJ_TRACE = [];
(function () {
  const expr = window.KJ_EXPRESSION;
  const status = function (el, text, color) {
    if (!el) return;
    el.textContent = text;
    el.style.background = color || "#eef6ff";
    el.style.color = "#1f4e79";
  };
  const bar = document.getElementById("kj-status");
  if (!expr) { status(bar, "就绪（无预选题号）"); return; }
  status(bar, "正在从实时题库加载数据…", "#fff7e6");
  const xhr = new XMLHttpRequest();
  xhr.open("GET", "/pdf-bank?expression=" + encodeURIComponent(expr)
    + "&version=" + encodeURIComponent(window.KJ_VERSION), true);
  xhr.timeout = 120000;
  xhr.onload = function () {
    if (xhr.status === 200) {
      const data = JSON.parse(xhr.responseText);
      window.__KJBank = data.bank || {};
      window.KJFonts = data.fonts || {};
      window.__KJOriginals = data.originals || {stems:{},answers:{},aiSolutions:{}};
      window.__KJVersions = data.versions || {};
      window.__KJOldtexErrors = data.oldtexErrors || {};
      window.__KJBankMeta = data.meta || null;
      document.title = "PDF导出 · " + expr;
      status(bar, "数据就绪 · 版本 " + ((data.meta && data.meta.manifest_sha256) || "").slice(0, 8), "#eafaf1");
      window.dispatchEvent(new Event("kj-data-ready"));
    } else {
      let msg = "数据加载失败（" + xhr.status + "）";
      try { const err = JSON.parse(xhr.responseText); if (err && err.error) msg = "数据加载失败：" + err.error; } catch (e) {}
      window.__KJBANK_ERROR = msg;
      status(bar, msg + "，请刷新重试", "#fdecea");
      window.dispatchEvent(new Event("kj-data-error"));
    }
  };
  xhr.onerror = function () {
    window.__KJBANK_ERROR = "无法连接题库服务";
    status(bar, "无法连接题库服务，请刷新重试", "#fdecea");
  };
  xhr.ontimeout = function () {
    window.__KJBANK_ERROR = "题库服务响应超时";
    status(bar, "题库服务响应超时，请刷新重试", "#fdecea");
  };
  xhr.send(null);
})();
