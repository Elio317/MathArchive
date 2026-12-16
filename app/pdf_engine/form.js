function mountExportForm(form) {
  const get = id => form.querySelector("#" + id);
  const qv = get("qversion");
  if (qv && window.KJ_VERSION) qv.value = window.KJ_VERSION;
  const options = KJExport.settings(get("exportFields"));
  let selection = null;
  const titleInput=get("pdfTitle"), pid=get("pid");
  let automatic="数学练习";
  let customized=false;
  titleInput.value=automatic;
  titleInput.addEventListener("input",()=>{customized=Boolean(titleInput.value.trim());});
  pid.addEventListener("input",()=>{
    const code=pid.value.trim().toUpperCase();
    const entry=/^[A-Z]\d{8}$/.test(code) && KJExport.ready().lec[code];
    const next=entry?code+" "+entry[0]:"数学练习";
    if(!customized) titleInput.value=next;
    automatic=next;
  });
  const message = (text, error = false) => {
    get("msg").textContent = text;
    get("msg").toggleAttribute("data-error", error);
  };
  const connected = () => {get("folderMsg").textContent = "已连接题图";};
  if (KJExport.hasImages()) connected();
  get("folder").onclick = async () => {
    try {if (await KJExport.choose(get("files"))) connected();}
    catch (e) {message(e.message, true);}
  };
  get("files").onchange = () => {
    try {KJExport.setFiles(get("files").files); connected();}
    catch (e) {message(e.message, true);}
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const submit = get("submit");
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      const expression=selection?.expression || get("pid").value;
      const qversion=get("qversion")?.value || window.KJ_VERSION || "current";
      const job = Array.isArray(expression) ? (await KJExport.selectGroups(expression,selection.title,qversion)) : (await KJExport.select(expression,qversion));
      if (get("edition").value!=="teacher_sols" && KJExport.needsImages(job.items||[]) && !KJExport.hasImages()) {get("folder").focus(); throw Error("请先选择题图文件夹。");}
      if(selection)job.title=selection.title;
      if(titleInput.value.trim() && (selection || customized || titleInput.value!==automatic)) job.title=titleInput.value.trim();
      Object.assign(job, options(), {font:get("font").value, space:get("space").value, separate:get("separate").checked});
      const pdf = await KJExport.generate(job, (i,n) => message("正在排版 " + i + " / " + n));
      KJExport.download(pdf, job.title);
      message("已导出 " + job.items.length + " 题。");
    } catch(e) {message(e.message, true);}
    finally {submit.disabled = false;}
  };
  return (expression, title) => {
    selection = {expression, title};
    automatic=title;titleInput.value=title;customized=false;
    get("pid").required = false;
    get("expressionRow").hidden = true;
    if (KJExport.hasImages()) connected();
    message("");
  };
}
