"""Tk terminal; one worker owns scanning, connection and Shell operations."""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import queue
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..btotatool import transport as tp
from .client import ShellSession, validate_command
from .device_info import INFO_TYPES

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class Worker:
    def __init__(self, events, session=None, scanner=None):
        self.events = events
        self.cancel = threading.Event()
        self.session = session or ShellSession(
            log=lambda text: events.put(("log", text)), cancel=self.cancel)
        self.scanner = scanner or tp.scan_ble
        self.jobs = queue.Queue()
        self.thread = threading.Thread(target=self.run, name="shell-worker", daemon=True)
        self.thread.start()

    def run(self):
        while True:
            action, args = self.jobs.get()
            if action == "close":
                self.session.close()
                self.events.put(("closed", None))
                return
            try:
                if action == "scan":
                    value = self.scanner(timeout=10, on_log=lambda text: self.events.put(("log", text)))
                    self.events.put(("devices", value))
                elif action == "connect":
                    self.session.connect(*args)
                elif action == "disconnect":
                    self.session.close()
                elif action == "query_info":
                    value = self.session.query_info(*args)
                    self.events.put(("device_info", value))
                else:
                    value = getattr(self.session, action)(*args)
                    self.events.put(("result", value))
            except Exception as error:
                self.events.put(("error", str(error)))
            finally:
                self.events.put(("done", (action, self.session.connected, self.session.pending)))


class ShellApp:
    def __init__(self, root, worker_factory=Worker, settings_path=None):
        self.root = root
        root.title("BtShellTool · 蓝牙 Shell 调试")
        root.geometry("1080x780")
        root.minsize(900, 640)
        self.events = queue.Queue()
        self.worker = worker_factory(self.events)
        self.settings_path = Path(settings_path) if settings_path else (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "BtShellTool" / "settings.json")
        self.devices = []
        self.history = []
        self.history_index = -1
        self.busy = self.connected = self.pending = self.closing = False
        self.target = ""
        self.filter_var = tk.StringVar()
        self.shine_var = tk.BooleanVar()
        self.command_var = tk.StringVar()
        self.info_choices = ["0x%02X %s" % item for item in INFO_TYPES.items()]
        self.info_var = tk.StringVar(value=self.info_choices[0])
        self.timeout_var = tk.StringVar(value="30")
        self.follow_var = tk.BooleanVar(value=True)
        self.time_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="未连接，请扫描并选择设备")
        self._load_settings()
        self._build()
        self._refresh_controls()
        self._timer = root.after(80, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.log("就绪。支持 help、fs ls /NOR:/、dbg mdb 等 Shell 命令。")

    def _build(self):
        connection = ttk.LabelFrame(self.root, text="蓝牙连接")
        connection.pack(fill="x", padx=10, pady=(10, 5))
        bar = ttk.Frame(connection)
        bar.pack(fill="x", padx=8, pady=6)
        self.scan_button = ttk.Button(bar, text="扫描 BLE", command=self.scan)
        self.scan_button.pack(side="left")
        self.connect_button = ttk.Button(bar, text="连接选中设备", command=self.connect)
        self.connect_button.pack(side="left", padx=6)
        self.disconnect_button = ttk.Button(bar, text="断开", command=self.disconnect)
        self.disconnect_button.pack(side="left")
        ttk.Label(bar, text="名称 / 地址过滤：").pack(side="left", padx=(18, 4))
        ttk.Entry(bar, textvariable=self.filter_var, width=22).pack(side="left")
        self.shine_check = ttk.Checkbutton(bar, text="ShineFit UUID", variable=self.shine_var)
        self.shine_check.pack(side="right")
        table = ttk.Frame(connection)
        table.pack(fill="x", padx=8, pady=(0, 5))
        self.tree = ttk.Treeview(table, columns=("address", "name", "rssi"), show="headings", height=5)
        for key, title, width in (("address", "地址", 230), ("name", "名称", 530), ("rssi", "RSSI", 90)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.pack(side="left", fill="x", expand=True)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<Double-1>", lambda event: self.connect())
        self.filter_var.trace_add("write", lambda *args: self.render_devices())
        ttk.Label(connection, textvariable=self.status_var, foreground="#175a91").pack(
            fill="x", padx=8, pady=(0, 7))

        tools = ttk.Frame(self.root)
        tools.pack(fill="x", padx=10, pady=4)
        ttk.Checkbutton(tools, text="时间戳", variable=self.time_var).pack(side="left")
        ttk.Checkbutton(tools, text="自动滚动", variable=self.follow_var).pack(side="left", padx=10)
        ttk.Button(tools, text="清空显示", command=self.clear).pack(side="left")
        ttk.Button(tools, text="保存文本", command=self.save_log).pack(side="left", padx=6)
        ttk.Label(tools, text="等待结果（秒）：").pack(side="left", padx=(18, 3))
        ttk.Spinbox(tools, from_=1, to=600, textvariable=self.timeout_var, width=6).pack(side="left")
        self.stop_button = ttk.Button(tools, text="停止等待", command=self.worker.cancel.set)
        self.stop_button.pack(side="right")

        terminal = ttk.Frame(self.root)
        terminal.pack(fill="both", expand=True, padx=10, pady=5)
        self.output = tk.Text(terminal, wrap="none", state="disabled", font=("Consolas", 10),
                              background="#151b23", foreground="#e5eaf0", insertbackground="white")
        vertical = ttk.Scrollbar(terminal, orient="vertical", command=self.output.yview)
        horizontal = ttk.Scrollbar(terminal, orient="horizontal", command=self.output.xview)
        self.output.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.output.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        terminal.rowconfigure(0, weight=1)
        terminal.columnconfigure(0, weight=1)
        self.output.tag_configure("TX", foreground="#71c5ff")
        self.output.tag_configure("INFO", foreground="#a9b8c7")
        self.output.tag_configure("ERROR", foreground="#ff9696")
        self.output.tag_configure("RX", foreground="#b9edc9")

        send = ttk.Frame(self.root)
        send.pack(fill="x", padx=10, pady=5)
        ttk.Label(send, text="Shell：").pack(side="left")
        self.entry = ttk.Combobox(send, textvariable=self.command_var, values=self.history)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda event: self.send())
        self.entry.bind("<Up>", lambda event: self.browse_history(1))
        self.entry.bind("<Down>", lambda event: self.browse_history(-1))
        self.send_button = ttk.Button(send, text="发送（Enter）", command=self.send)
        self.send_button.pack(side="left", padx=6)
        self.resume_button = ttk.Button(send, text="继续查询", command=self.resume)
        self.resume_button.pack(side="left")
        quick = ttk.Frame(self.root)
        quick.pack(fill="x", padx=10, pady=(0, 4))
        for value in ("help", "fs ls /NOR:/", "fs ls /NAND:/"):
            ttk.Button(quick, text=value, command=lambda command=value: self.command_var.set(command)).pack(
                side="left", padx=(0, 5))
        info = ttk.Frame(self.root)
        info.pack(fill="x", padx=10, pady=(0, 5))
        ttk.Label(info, text="设备信息（0x7B）：").pack(side="left")
        self.info_choice = ttk.Combobox(info, textvariable=self.info_var,
                                       values=self.info_choices, state="readonly", width=20)
        self.info_choice.pack(side="left", padx=5)
        self.info_button = ttk.Button(info, text="查询返回值", command=self.query_info)
        self.info_button.pack(side="left")
        ttk.Label(info, text="显示原始 HEX 和解析值；不执行 Shell 命令").pack(side="left", padx=10)
        ttk.Label(self.root, wraplength=1030, text=(
            "保持连接，连续操作复用通道。返回同步 Shell 输出（最多 512 字节）；不包含后台 printk 或异步升级进度。"
            "需要配套固件；此工具发送 Shell 命令，不支持直接输入 C 函数表达式。"
        )).pack(fill="x", padx=10, pady=(0, 10))

    def _load_settings(self):
        try:
            value = json.loads(self.settings_path.read_text(encoding="utf-8"))
            self.history = [x for x in value.get("history", []) if isinstance(x, str)][:100]
            self.filter_var.set(str(value.get("filter", "")))
            self.shine_var.set(bool(value.get("shine", False)))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save_settings(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps({"history": self.history,
                "filter": self.filter_var.get(), "shine": self.shine_var.get()}, ensure_ascii=False, indent=2),
                encoding="utf-8")
        except OSError as error:
            self.log("无法保存历史记录：%s" % error, "ERROR")

    def _refresh_controls(self):
        available = not self.busy and not self.closing
        for button, enabled in (
            (self.scan_button, available and not self.connected),
            (self.connect_button, available and not self.connected),
            (self.disconnect_button, available and bool(self.target)),
            (self.shine_check, available and not self.connected),
            (self.send_button, available and self.connected and not self.pending),
            (self.resume_button, available and self.connected and self.pending),
            (self.info_button, available and self.connected and not self.pending),
            (self.stop_button, self.busy and self.connected and not self.closing),
        ):
            button.configure(state="normal" if enabled else "disabled")

    def request(self, action, args=()):
        if self.busy or self.closing:
            return False
        self.busy = True
        self.worker.cancel.clear()
        self._refresh_controls()
        self.worker.jobs.put((action, args))
        return True

    def scan(self):
        if self.request("scan"):
            self.status_var.set("正在扫描 BLE（10 秒）…")

    def render_devices(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        key = self.filter_var.get().strip().lower()
        seen = set()
        for address, name, rssi in self.devices:
            identity = address.upper()
            if identity in seen or (key and key not in address.lower() and key not in (name or "").lower()):
                continue
            seen.add(identity)
            self.tree.insert("", "end", iid=identity, values=(address, name or "(未命名)", rssi))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

    def connect(self):
        if self.busy or self.closing or self.connected:
            return
        selected = self.tree.selection()
        if not selected:
            self.log("请先扫描并选择一个设备", "ERROR")
            return
        self.target = str(self.tree.item(selected[0], "values")[0])
        if self.request("connect", (self.target, self.shine_var.get())):
            self.status_var.set("正在连接 %s…" % self.target)

    def disconnect(self):
        if self.request("disconnect"):
            if self.pending:
                self.log("断开后将清除本机待查询状态；手表正在执行的命令不会被取消", "INFO")
            self.status_var.set("正在断开…")

    def _timeout(self):
        try:
            value = int(self.timeout_var.get())
            if not 1 <= value <= 600:
                raise ValueError()
            return value
        except ValueError:
            self.log("等待时间请输入 1～600 的整数", "ERROR")
            return None

    def send(self):
        if self.busy or self.closing or not self.connected or self.pending:
            return
        command = self.command_var.get()
        try:
            validate_command(command)
        except ValueError as error:
            self.log(str(error), "ERROR")
            return
        timeout = self._timeout()
        if timeout is None:
            return
        if self.request("execute", (command, timeout)):
            self.log(command, "TX")
            self.history = [command] + [item for item in self.history if item != command]
            self.history = self.history[:100]
            self.history_index = -1
            self.entry.configure(values=self.history)
            self._save_settings()
            self.status_var.set("命令已发起，正在等待蓝牙执行结果…")

    def resume(self):
        timeout = self._timeout()
        if timeout is not None and self.connected and self.pending and self.request("resume", (timeout,)):
            self.log("继续查询上一条指令，不重复发送", "INFO")
            self.status_var.set("正在继续查询…")

    def query_info(self):
        if self.busy or self.closing or not self.connected or self.pending:
            return
        timeout = self._timeout()
        if timeout is None:
            return
        query_type = self.info_choices.index(self.info_var.get())
        if self.request("query_info", (query_type, timeout)):
            self.log("7B %02X（%s）" % (query_type, INFO_TYPES[query_type]), "TX")
            self.status_var.set("正在查询设备信息…")

    def browse_history(self, direction):
        if self.history:
            self.history_index = max(-1, min(len(self.history) - 1, self.history_index + direction))
            self.command_var.set(self.history[self.history_index] if self.history_index >= 0 else "")
        return "break"

    def log(self, text, tag="INFO"):
        text = ANSI.sub("", str(text)).replace("\r\n", "\n").replace("\r", "\n")
        prefix = datetime.datetime.now().strftime("[%H:%M:%S.%f]")[:-4] + "] " if self.time_var.get() else ""
        value = "".join(prefix + "[%s] " % tag + line + "\n" for line in text.splitlines())
        if not value:
            return
        self.output.configure(state="normal")
        self.output.insert("end", value, tag)
        # Bound long-running terminal memory while retaining the latest lines.
        lines = int(self.output.index("end-1c").split(".")[0])
        if lines > 20000:
            self.output.delete("1.0", "%d.0" % (lines - 18000))
        self.output.configure(state="disabled")
        if self.follow_var.get():
            self.output.see("end")

    def clear(self):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")

    def save_log(self):
        filename = filedialog.asksaveasfilename(parent=self.root, title="保存 Shell 输出",
            defaultextension=".txt", filetypes=(("文本文件", "*.txt"), ("所有文件", "*.*")),
            initialfile="shell_%s.txt" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        if filename:
            try:
                Path(filename).write_text(self.output.get("1.0", "end-1c"), encoding="utf-8")
            except OSError as error:
                messagebox.showerror("保存失败", str(error), parent=self.root)

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "closed":
                    self.root.destroy()
                    return
                if kind == "devices":
                    self.devices = value
                    self.render_devices()
                    self.log("扫描完成：%d 个设备" % len(value))
                elif kind == "log":
                    self.log(value)
                elif kind == "error":
                    self.log(value, "ERROR")
                elif kind == "device_info":
                    for item in value.values:
                        self.log("Type=0x%02X Length=%d  %s：%s" %
                                 (item.type, len(item.raw), item.label, item.text), "RX")
                    if not value.values:
                        self.log("设备未返回该类型的数据", "INFO")
                    self.log("0x7B 查询完成：%d 项，TLV 共 %d 字节" %
                             (len(value.values), len(value.payload)))
                elif kind == "result":
                    if value.output:
                        self.log(value.output, "RX")
                    self.log("执行完成：返回码=%d，会话=%d%s" % (value.code, value.session,
                        "；输出超过 512 字节，已截断" if value.truncated else ""),
                        "INFO" if value.code == 0 else "ERROR")
                elif kind == "done":
                    action, self.connected, self.pending = value
                    self.busy = False
                    if not self.closing:
                        state = "已连接 %s" % self.target if self.connected else "未连接"
                        if self.pending:
                            state += "；上一条结果未确认，请继续查询，勿重复发送"
                        self.status_var.set(state)
                        self._refresh_controls()
        except queue.Empty:
            pass
        self._timer = self.root.after(80, self.poll)

    def close(self):
        if self.closing:
            return
        self._save_settings()
        self.closing = True
        self.worker.cancel.set()
        self._refresh_controls()
        self.status_var.set("正在结束等待并断开蓝牙连接…")
        self.worker.jobs.put(("close", ()))


def main():
    root = tk.Tk()
    ttk.Style(root).theme_use("clam")
    ShellApp(root)
    root.mainloop()
    return 0
