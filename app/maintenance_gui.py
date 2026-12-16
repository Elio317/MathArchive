# -*- coding: utf-8 -*-
"""Windows 桌面维护中心：14 项操作入口 + 状态展示 + 版本库恢复。写操作全部由本机对话框发起。"""
from pathlib import Path
import queue, subprocess, sys, threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from app import ROOT

# 高 DPI 适配：声明系统级 DPI 感知，避免 Windows 位图拉伸导致的文字模糊
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

MAINT = Path(__file__).resolve().parent / "maintenance.py"
PY = sys.executable

OPERATIONS = [
    ("health", "快速健康检查", "数秒完成：核心表/清单指纹/服务/磁盘/研究版本/索引"),
    ("verify", "完整核验", "正式完整门禁（全量 db_check），约数分钟"),
    ("rebuild-db", "重建数据库", "按当前资料仓库重建：重播导入归档，保留用户新增数据（约 1 小时）"),
    ("reset-demo", "重置演示数据", "确认后恢复初始三题（清除导入数据）"),
    ("import-json", "导入JSON题库", "本地资料导入：选择 JSON 文件，导入后重建可保留"),
    ("rebuild-index", "重建索引", "检索索引 relations.sqlite"),
    ("build-html", "生成独立HTML", "暂存构建目录，核验后发布（约 20 分钟）"),
    ("rebuild-research", "重建研究成果", "输出到新版本目录，不动现行版本"),
    ("check-online", "检查在线变化", "离线自检；可选 --online 仅连通性探测"),
    ("update", "增量更新", "选择范围 db/index/html/research/all"),
    ("quick-backup", "快速备份", "双库快照+产品文件（约数分钟）"),
    ("full-backup", "完整档案备份", "含原始素材与已登记外部来源（约数十分钟）"),
    ("rollback", "恢复上一有效版本", "最新快照恢复到独立目录"),
    ("restore", "恢复选中版本", "从版本库选中版本恢复到新目录"),
    ("migrate", "迁移自检", "异路径迁移自检报告"),
    ("status", "刷新状态", "重建维护状态"),
    ("release-db", "安全发布·数据库", "全链重建并经核验后登记为现行（失败自动回滚）"),
    ("release-index", "安全发布·索引", "重建索引并原子切换"),
    ("release-html", "安全发布·独立HTML", "暂存构建→核验→原子切换→失败回滚"),
    ("release-research", "安全发布·研究成果", "重建研究并切换现行版本指针"),
    ("release-program", "安全发布·程序", "程序归档→重启冒烟→失败自动恢复上一有效版本"),
    ("release-all", "安全发布·整体发布", "顶层事务：变更检测→受影响单元构建→一致性核验→激活→启动验证→失败全回滚"),
    ("rollback-release", "回滚上一有效版本", "将上次发布单元恢复为上一有效版本"),
]


def main():
    win = tk.Tk()
    win.title("数学题库（演示版） · 维护中心")
    win.geometry("980x680")
    pane = ttk.Frame(win, padding=16)
    pane.pack(fill="both", expand=True)
    ttk.Label(pane, text="数学题库（演示版） · 维护中心", font=("Microsoft YaHei UI", 15)).pack(anchor="w")
    ttk.Label(pane, text="所有操作由本机对话框发起；单写锁防止并发维护；磁盘剩余不足 10GB 自动停止；全程任务日志。",
              wraplength=920).pack(anchor="w", pady=6)
    body = ttk.Frame(pane)
    body.pack(fill="both", expand=True, pady=8)
    left = ttk.Frame(body)
    left.pack(side="left", fill="y")
    for cmd, name, tip in OPERATIONS:
        ttk.Button(left, text=name, command=lambda c=cmd, n=name: run_op(c, n)).pack(fill="x", pady=2)
    right = ttk.Frame(body)
    right.pack(side="left", fill="both", expand=True, padx=12)
    state = tk.StringVar(value="请选择操作。")
    ttk.Label(right, textvariable=state, wraplength=680, foreground="#0a4").pack(anchor="w", pady=4)
    out = tk.Text(right, height=26, wrap="none", font=("Consolas", 9))
    out.pack(fill="both", expand=True)
    ys = ttk.Scrollbar(out, command=out.yview)
    out.configure(yscrollcommand=ys.set)
    ys.pack(fill="y", side="right")
    msg = queue.Queue()
    busy = {"on": False}
    last = {"name": ""}

    def set_busy(active):
        busy["on"] = active
        for child in left.winfo_children():
            child.configure(state="disabled" if active else "normal")
        win.protocol("WM_DELETE_WINDOW", lambda: messagebox.showinfo("操作进行中", "请等待当前操作完成。") if busy["on"] else win.destroy())

    def consume():
        try:
            item = msg.get_nowait()
        except queue.Empty:
            win.after(300, consume)
            return
        if len(item) == 3 and item[0] == "progress":
            out.insert("end", item[1])
            if float(out.index("end-1c").split(".")[0]) > 1500:
                out.delete("1.0", "300.0")
            out.see("end")
            win.after(300, consume)
            return
        ok, text = item
        out.delete("1.0", "end")
        out.insert("end", text[-20000:])
        set_busy(False)
        state.set(("完成：" if ok else "失败：") + last["name"])
        win.after(300, consume)

    def run_op(cmd, name):
        if busy["on"]:
            return
        scope = None
        if cmd == "update":
            scope = ask_scope(win)
            if not scope:
                return
        if cmd == "restore":
            run_restore(win, msg, set_busy, last)
            return
        if cmd.startswith("release-"):
            unit = cmd.split("-", 1)[1]
            if unit == "all":
                if not messagebox.askyesno("整体发布", "将执行顶层发布事务：仅重建有变化的单元，全部核验后一致激活，失败自动全量回滚。继续吗？"):
                    return
            elif not messagebox.askyesno("安全发布", f"将构建并核验后切换 {unit} 单元为现行版本，失败自动回滚。继续吗？"):
                return
            args = ["release", "--unit", unit]
        elif cmd == "rollback-release":
            if not messagebox.askyesno("回滚", "将恢复上一有效版本（所有单元）。继续吗？"):
                return
            args = ["rollback-release", "--unit", "all"]
        else:
            if cmd == "rebuild-db" and not messagebox.askyesno("重建数据库", "将停止服务、按当前资料仓库重建数据库。失败会自动回滚并恢复服务。继续吗？"):
                return
            if cmd == "reset-demo" and not messagebox.askyesno("重置演示数据", "将删除用户导入的资料并恢复初始三题。此操作不可撤销，确定继续吗？"):
                return
            if cmd == "full-backup" and not messagebox.askyesno("完整档案备份", "将保存工程及已登记外部原件，含个人学习资料，耗时较长。继续吗？"):
                return
            if cmd == "rollback" and not messagebox.askyesno("恢复上一有效版本", "将把最新快照恢复到独立目录（不影响现行目录）。继续吗？"):
                return
            args = [cmd]
            if scope:
                args.append(scope)
        last["name"] = name
        set_busy(True)
        state.set("正在执行 " + name + "，进度实时显示在下方。")

        def work():
            try:
                p = subprocess.Popen([PY, "-X", "utf8", str(MAINT), *args],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf8", errors="replace")
                buf = []
                for line in p.stdout:
                    buf.append(line)
                    if len(buf) > 500:
                        buf.pop(0)
                    msg.put(("progress", line, None))
                p.wait()
                msg.put((p.returncode == 0, "".join(buf)))
            except Exception as err:
                msg.put((False, str(err)))

        threading.Thread(target=work, daemon=True).start()

    run_op("status", "刷新状态")
    win.after(300, consume)
    win.mainloop()


def ask_scope(win):
    top = tk.Toplevel(win)
    top.title("选择更新范围")
    var = tk.StringVar(value="all")
    for label in ["all 全部", "db 数据库", "index 索引", "html 独立HTML", "research 研究成果"]:
        ttk.Radiobutton(top, text=label, variable=var, value=label.split()[0]).pack(anchor="w", padx=20, pady=4)
    result = []

    def ok():
        result.append(var.get())
        top.destroy()

    ttk.Button(top, text="确定", command=ok).pack(pady=8)
    win.wait_window(top)
    return result[0] if result else None


def run_restore(win, msg, set_busy, last):
    from snapshots import restore
    repo = ROOT.with_name(ROOT.name + "_历史归档") / "版本库"
    files = sorted((repo / "versions").glob("*.json"), reverse=True) if repo.is_dir() else []
    if not files:
        messagebox.showinfo("恢复版本", "版本库为空，请先创建备份。")
        return
    top = tk.Toplevel(win)
    top.title("选择要恢复的版本")
    box = tk.Listbox(top, height=10, width=46, exportselection=False)
    for f in files:
        box.insert("end", f.stem)
    box.pack(padx=14, pady=8)
    result = []

    def ok():
        if box.curselection():
            result.append(box.get(box.curselection()[0]))
        top.destroy()

    ttk.Button(top, text="确定", command=ok).pack(pady=6)
    win.wait_window(top)
    if not result:
        return
    version = result[0]
    parent = filedialog.askdirectory(title="选择容纳恢复副本的目录")
    if not parent:
        return
        target = Path(parent) / ("MathArchive_恢复_" + version)
    if not messagebox.askyesno("恢复到新目录", "将校验并恢复到 " + str(target) + "。继续吗？"):
        return
    last["name"] = "恢复版本 " + version
    set_busy(True)

    def work():
        try:
            n = restore(repo, version, target)
            msg.put((True, f"已恢复 {n} 个文件至 {target}"))
        except Exception as err:
            msg.put((False, "恢复失败：" + str(err)))

    threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    main()
