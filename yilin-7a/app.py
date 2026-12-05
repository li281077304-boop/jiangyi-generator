"""Offline desktop front end."""
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from merge import run


def app():
    win = tk.Tk()
    win.title("译林七上 · 讲义生成器")
    win.geometry("620x360")
    win.minsize(560, 340)
    default = Path.home() / "Downloads"
    if not default.is_dir():
        default = Path.home()
    events = Queue()
    paths, result = (), None
    selection = tk.StringVar(value="可多选原下载 ZIP，也可选解压后的文件夹。")
    status = tk.StringVar(value="等待选择资料。")
    output = tk.StringVar(value=os.environ.get("YILIN_OUTPUT_PARENT", str(default)))
    frame = ttk.Frame(win, padding=24)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="译林七上 · 三专题讲义", font=("TkDefaultFont", 21, "bold")).pack(anchor="w")
    ttk.Label(frame, text="重点词汇 → 语法知识 → 主题阅读｜学生版 + 教师解析版").pack(anchor="w", pady=(5, 18))
    row1 = ttk.Frame(frame)
    row1.pack(fill="x")

    def pick(is_folder):
        nonlocal paths
        if is_folder:
            picked = filedialog.askdirectory(parent=win, initialdir=str(default), title="选择解压后的资料文件夹")
            new_paths = (picked,) if picked else ()
        else:
            new_paths = filedialog.askopenfilenames(parent=win, initialdir=str(default), title="选择一个或多个资料 ZIP")
        if new_paths:
            paths = new_paths
            selection.set(f"已选：{Path(paths[0]).name}" if len(paths) == 1 else f"已选 {len(paths)} 个文件")
            go.configure(state="normal")

    def choose_output():
        picked = filedialog.askdirectory(parent=win, initialdir=output.get(), title="选择成品保存位置")
        if picked:
            output.set(picked)

    def launch():
        selected, dest = paths, output.get()
        for button in buttons:
            button.configure(state="disabled")
        status.set("正在核对原卷和解析是否配齐…")

        def work():
            try:
                events.put(("done", run(selected, dest, lambda x: events.put(("progress", x)))))
            except Exception as exc:
                events.put(("error", str(exc)))

        Thread(target=work, daemon=True).start()

    def reveal():
        if result is None:
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(result)])
        elif os.name == "nt":
            os.startfile(str(result))
        else:
            subprocess.Popen(["xdg-open", str(result)])

    file_button = ttk.Button(row1, text="选择 ZIP／Word", command=lambda: pick(False))
    file_button.pack(side="left")
    folder_button = ttk.Button(row1, text="选择资料文件夹", command=lambda: pick(True))
    folder_button.pack(side="left", padx=8)
    ttk.Label(frame, textvariable=selection, wraplength=520).pack(anchor="w", pady=(10, 15))
    row2 = ttk.Frame(frame)
    row2.pack(fill="x")
    ttk.Label(row2, text="成品位置：").pack(side="left")
    ttk.Entry(row2, textvariable=output, state="readonly").pack(side="left", fill="x", expand=True)
    out_button = ttk.Button(row2, text="更改", command=choose_output)
    out_button.pack(side="left", padx=(8, 0))
    row3 = ttk.Frame(frame)
    row3.pack(fill="x", pady=(17, 0))
    go = ttk.Button(row3, text="生成 Word", command=launch, state="disabled")
    go.pack(side="left")
    show = ttk.Button(row3, text="打开成品文件夹", command=reveal, state="disabled")
    show.pack(side="left", padx=8)
    buttons = (file_button, folder_button, out_button, go, show)
    ttk.Label(frame, textvariable=status, wraplength=520, justify="left").pack(anchor="w", pady=(13, 0))

    def poll():
        nonlocal result
        try:
            while True:
                event, data = events.get_nowait()
                if event == "progress":
                    status.set(f"正在合并：{data}")
                    continue
                for button in buttons[:-1]:
                    button.configure(state="normal")
                if event == "done":
                    result, count = data
                    status.set(f"已完成：{count} 个单元，共 {count*2} 份 Word。")
                else:
                    status.set("本次没有生成成品。")
                    messagebox.showerror("无法生成", data, parent=win)
                show.configure(state="normal" if result else "disabled")
        except Empty:
            pass
        win.after(100, poll)

    win.after(100, poll)
    win.mainloop()


if __name__ == "__main__":
    app()
