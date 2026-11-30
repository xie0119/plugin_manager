"""Embedded Qt terminal for BtShellTool, with an independent protocol package."""

from __future__ import annotations

import datetime
import json
import queue
import re
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .btshelltool.client import validate_command
    from .btshelltool.device_info import INFO_TYPES
    from .btshelltool.worker import Worker
else:
    import importlib

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    package = importlib.import_module("plugins.bt_shell_tool.plugin")
    Worker = package.Worker
    INFO_TYPES = package.INFO_TYPES
    validate_command = package.validate_command

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class ShellToolWidget(QWidget):
    def __init__(self, parent=None, worker_factory=Worker, settings_path=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setObjectName("btShellTool")
        self.setProperty("uiRole", "toolSurface")
        style_path = Path(__file__).with_name("style.qss")
        if style_path.is_file():
            self.setStyleSheet(style_path.read_text(encoding="utf-8"))
        self.events = queue.Queue()
        self._worker_factory = worker_factory
        self.worker = None
        self._closed = False
        self._close_when_done = False
        self.settings_path = Path(settings_path) if settings_path else Path(__file__).with_name("settings.json")
        self.devices = []
        self.history = []
        self.history_index = -1
        self.busy = self.connected = self.pending = self.closing = False
        self.target = ""
        self._build_ui()
        self._load_settings()
        self._refresh_controls()
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self.poll)
        self._timer.start()
        self.log("就绪。支持 help、fs ls /NOR:/、dbg mdb 等 Shell 命令。")

    @staticmethod
    def _button(text, callback, secondary=False):
        button = QPushButton(text)
        button.setProperty("secondary", secondary)
        button.clicked.connect(callback)
        return button

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)
        title = QLabel("蓝牙 Shell 调试")
        title.setObjectName("shellTitle")
        title.setProperty("uiRole", "toolTitle")
        root.addWidget(title)
        splitter = QSplitter(Qt.Vertical)
        connection = QGroupBox("蓝牙连接")
        connection.setObjectName("shellConnection")
        connection_layout = QVBoxLayout(connection)
        connection_layout.setSpacing(8)
        actions = QHBoxLayout()
        self.scan_button = self._button("扫描 BLE", self.scan)
        self.connect_button = self._button("连接选中设备", self.connect)
        self.disconnect_button = self._button("断开", self.disconnect, True)
        for button in (self.scan_button, self.connect_button, self.disconnect_button):
            actions.addWidget(button)
        actions.addStretch()
        self.shine_check = QCheckBox("ShineFit UUID")
        actions.addWidget(self.shine_check)
        connection_layout.addLayout(actions)
        filtering = QHBoxLayout()
        filtering.addWidget(QLabel("名称 / 地址过滤"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("输入设备名称或蓝牙地址")
        self.filter_edit.textChanged.connect(self.render_devices)
        filtering.addWidget(self.filter_edit, 1)
        connection_layout.addLayout(filtering)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setHeaderLabels(["地址", "名称", "RSSI"])
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.setMinimumHeight(100)
        self.tree.setColumnWidth(0, 220)
        self.tree.setColumnWidth(2, 85)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.itemDoubleClicked.connect(lambda *_: self.connect())
        connection_layout.addWidget(self.tree, 1)
        self.status = QLabel("未连接，请扫描并选择设备")
        self.status.setObjectName("shellStatus")
        self.status.setProperty("uiRole", "status")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        connection_layout.addWidget(self.status)
        splitter.addWidget(connection)

        terminal = QWidget()
        terminal_layout = QVBoxLayout(terminal)
        terminal_layout.setContentsMargins(0, 0, 0, 0)
        terminal_layout.setSpacing(8)
        tools = QHBoxLayout()
        self.time_check = QCheckBox("时间戳")
        self.time_check.setChecked(True)
        self.follow_check = QCheckBox("自动滚动")
        self.follow_check.setChecked(True)
        tools.addWidget(self.time_check)
        tools.addWidget(self.follow_check)
        tools.addWidget(self._button("清空显示", self.clear, True))
        tools.addWidget(self._button("保存文本", self.save_log, True))
        tools.addStretch()
        tools.addWidget(QLabel("等待结果（秒）"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(1, 600)
        self.timeout_spin.setValue(30)
        tools.addWidget(self.timeout_spin)
        self.stop_button = self._button("停止等待", self.stop_waiting, True)
        tools.addWidget(self.stop_button)
        terminal_layout.addLayout(tools)
        self.output = QPlainTextEdit()
        self.output.setObjectName("shellTerminal")
        self.output.setProperty("uiRole", "log")
        self.output.setReadOnly(True)
        self.output.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.output.setMaximumBlockCount(20000)
        self.output.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.output.setMinimumHeight(150)
        terminal_layout.addWidget(self.output, 1)
        send = QHBoxLayout()
        send.addWidget(QLabel("Shell"))
        self.entry = QComboBox()
        self.entry.setEditable(True)
        self.entry.setInsertPolicy(QComboBox.NoInsert)
        self.entry.lineEdit().setPlaceholderText("输入单行 Shell 命令，Enter 发送")
        self.entry.lineEdit().returnPressed.connect(self.send)
        self.entry.lineEdit().installEventFilter(self)
        send.addWidget(self.entry, 1)
        self.send_button = self._button("发送（Enter）", self.send)
        self.resume_button = self._button("继续查询", self.resume, True)
        send.addWidget(self.send_button)
        send.addWidget(self.resume_button)
        terminal_layout.addLayout(send)
        quick = QHBoxLayout()
        for command in ("help", "fs ls /NOR:/", "fs ls /NAND:/"):
            button = self._button(command, lambda checked=False, value=command: self.fill_command(value), True)
            quick.addWidget(button)
        quick.addStretch()
        terminal_layout.addLayout(quick)
        info = QHBoxLayout()
        info.addWidget(QLabel("设备信息（0x7B）"))
        self.info_choice = QComboBox()
        for kind, label in INFO_TYPES.items():
            self.info_choice.addItem(f"0x{kind:02X} {label}", kind)
        info.addWidget(self.info_choice)
        self.info_button = self._button("查询返回值", self.query_info, True)
        info.addWidget(self.info_button)
        info_hint = QLabel("显示原始 HEX 和解析值，不执行 Shell 命令")
        info_hint.setObjectName("shellHint")
        info_hint.setProperty("uiRole", "hint")
        info_hint.setWordWrap(True)
        info.addWidget(info_hint, 1)
        terminal_layout.addLayout(info)
        hint = QLabel("保持连接，连续操作复用通道。停止等待不会取消手表上的命令；结果未确认时请使用“继续查询”。\n"
                      "需要配套固件；同步输出最多 512 字节，不包含后台 printk 或异步升级进度。")
        hint.setObjectName("shellHint")
        hint.setProperty("uiRole", "hint")
        hint.setWordWrap(True)
        terminal_layout.addWidget(hint)
        splitter.addWidget(terminal)
        splitter.setSizes([240, 500])
        root.addWidget(splitter, 1)

    def _load_settings(self):
        try:
            value = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                return
            history = value.get("history", [])
            self.history = [item for item in history if isinstance(item, str)][:100] if isinstance(history, list) else []
            self.filter_edit.setText(str(value.get("filter", "")))
            self.shine_check.setChecked(bool(value.get("shine", False)))
        except (OSError, ValueError):
            pass
        self._update_history()

    def _save_settings(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.settings_path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps({
                "history": self.history, "filter": self.filter_edit.text(),
                "shine": self.shine_check.isChecked(),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.settings_path)
        except OSError as error:
            self.log(f"无法保存历史记录：{error}", "ERROR")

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
            button.setEnabled(bool(enabled))
        self.entry.setEnabled(not self.closing)
        self.info_choice.setEnabled(available and self.connected and not self.pending)

    def request(self, action, args=()):
        if self.busy or self.closing or self._closed:
            return False
        try:
            if self.worker is None:
                self.worker = self._worker_factory(self.events)
        except Exception as error:
            self.log(f"无法启动蓝牙任务：{error}", "ERROR")
            return False
        self.busy = True
        self.worker.cancel.clear()
        self._refresh_controls()
        self.worker.jobs.put((action, args))
        return True

    def scan(self):
        if self.connected:
            return
        if self.request("scan"):
            self.status.setText("正在扫描 BLE（10 秒）…")

    def render_devices(self):
        selected = self.tree.currentItem()
        selected_address = selected.text(0).upper() if selected else ""
        self.tree.clear()
        key = self.filter_edit.text().strip().casefold()
        seen = set()
        for address, name, rssi in self.devices:
            identity = address.upper()
            if identity in seen or (key and key not in address.casefold() and key not in (name or "").casefold()):
                continue
            seen.add(identity)
            item = QTreeWidgetItem([address, name or "(未命名)", str(rssi)])
            self.tree.addTopLevelItem(item)
            if identity == selected_address:
                self.tree.setCurrentItem(item)

    def connect(self):
        if self.busy or self.closing or self.connected:
            return
        selected = self.tree.currentItem()
        if selected is None:
            self.log("请先扫描并选择一个设备", "ERROR")
            return
        self.target = selected.text(0)
        if self.request("connect", (self.target, self.shine_check.isChecked())):
            self.status.setText(f"正在连接 {self.target}…")

    def disconnect(self):
        if not self.target:
            return
        if self.request("disconnect"):
            if self.pending:
                self.log("断开后将清除本机待查询状态；手表正在执行的命令不会被取消")
            self.status.setText("正在断开…")

    def stop_waiting(self):
        if self.worker is not None and self.busy:
            self.worker.cancel.set()
            self.log("已请求停止等待；不会取消或重新执行手表上的命令")

    def _timeout(self):
        self.timeout_spin.interpretText()
        return self.timeout_spin.value()

    def send(self):
        if self.busy or self.closing or not self.connected or self.pending:
            return
        command = self.entry.currentText()
        try:
            validate_command(command)
        except ValueError as error:
            self.log(str(error), "ERROR")
            return
        if self.request("execute", (command, self._timeout())):
            self.log(command, "TX")
            self.history = ([command] + [item for item in self.history if item != command])[:100]
            self.history_index = -1
            self._update_history()
            self._save_settings()
            self.status.setText("命令已发起，正在等待蓝牙执行结果…")

    def resume(self):
        if self.connected and self.pending and self.request("resume", (self._timeout(),)):
            self.log("继续查询上一条指令，不重复发送")
            self.status.setText("正在继续查询…")

    def query_info(self):
        if self.busy or self.closing or not self.connected or self.pending:
            return
        kind = self.info_choice.currentData()
        if self.request("query_info", (kind, self._timeout())):
            self.log(f"7B {kind:02X}（{INFO_TYPES[kind]}）", "TX")
            self.status.setText("正在查询设备信息…")

    def _update_history(self):
        current = self.entry.currentText()
        with QSignalBlocker(self.entry):
            self.entry.clear()
            self.entry.addItems(self.history)
            self.entry.setCurrentText(current)

    def fill_command(self, command):
        self.entry.setCurrentText(command)
        self.entry.setFocus()

    def browse_history(self, direction):
        if self.history:
            self.history_index = max(-1, min(len(self.history) - 1, self.history_index + direction))
            self.entry.setCurrentText(self.history[self.history_index] if self.history_index >= 0 else "")

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and watched is self.entry.lineEdit():
            if event.key() in (Qt.Key_Up, Qt.Key_Down):
                self.browse_history(1 if event.key() == Qt.Key_Up else -1)
                return True
        return super().eventFilter(watched, event)

    def log(self, text, tag="INFO"):
        text = ANSI.sub("", str(text)).replace("\r\n", "\n").replace("\r", "\n")
        prefix = datetime.datetime.now().strftime("[%H:%M:%S.%f]")[:-4] + "] " if self.time_check.isChecked() else ""
        value = "".join(f"{prefix}[{tag}] {line}\n" for line in text.splitlines())
        if not value:
            return
        scroll = self.output.verticalScrollBar()
        position = scroll.value()
        cursor = QTextCursor(self.output.document())
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor({"TX": "#2463B3", "INFO": "#52637A", "ERROR": "#C73535", "RX": "#25734A"}.get(tag, "#25344B")))
        cursor.insertText(value, fmt)
        scroll.setValue(scroll.maximum() if self.follow_check.isChecked() else position)

    def clear(self):
        self.output.clear()

    def export_log(self, path):
        Path(path).write_text(self.output.toPlainText(), encoding="utf-8")

    def save_log(self):
        name = datetime.datetime.now().strftime("shell_%Y%m%d_%H%M%S.txt")
        path, _ = QFileDialog.getSaveFileName(self, "保存 Shell 输出", name, "文本文件 (*.txt);;所有文件 (*)")
        if path:
            try:
                self.export_log(path)
            except OSError as error:
                QMessageBox.warning(self, "保存失败", str(error))

    def poll(self):
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "closed":
                if self.worker is not None and self.worker.thread.is_alive():
                    self.events.put((kind, value))
                    break
                self._closed = True
                self.closing = True
                self.busy = self.connected = self.pending = False
                self._refresh_controls()
                self.status.setText("连接已关闭，可以刷新或关闭工具")
                if self._close_when_done:
                    self.close()
                    return
            elif kind == "devices":
                self.devices = value
                self.render_devices()
                self.log(f"扫描完成：{len(value)} 个设备")
            elif kind == "log":
                self.log(value)
            elif kind == "error":
                self.log(value, "ERROR")
            elif kind == "device_info":
                for item in value.values:
                    self.log(f"Type=0x{item.type:02X} Length={len(item.raw)}  {item.label}：{item.text}", "RX")
                if not value.values:
                    self.log("设备未返回该类型的数据")
                self.log(f"0x7B 查询完成：{len(value.values)} 项，TLV 共 {len(value.payload)} 字节")
            elif kind == "result":
                if value.output:
                    self.log(value.output, "RX")
                tail = "；输出超过 512 字节，已截断" if value.truncated else ""
                self.log(f"执行完成：返回码={value.code}，会话={value.session}{tail}",
                         "INFO" if value.code == 0 else "ERROR")
            elif kind == "done":
                action, self.connected, self.pending = value
                self.busy = False
                if not self.closing:
                    state = f"已连接 {self.target}" if self.connected else "未连接"
                    if self.pending:
                        state += "；上一条结果未确认，请继续查询，勿重复发送"
                    self.status.setText(state)
                    self._refresh_controls()

    def request_shutdown(self):
        if self.closing:
            return
        self._save_settings()
        self.closing = True
        self._refresh_controls()
        self.status.setText("正在结束等待并断开蓝牙连接…")
        if self.worker is None:
            self._closed = True
        else:
            self.worker.cancel.set()
            self.worker.jobs.put(("close", ()))

    def can_unload(self):
        if self.worker is None or not self.worker.thread.is_alive():
            return True
        self.request_shutdown()
        return not self.worker.thread.is_alive()

    def closeEvent(self, event):
        self._close_when_done = True
        self.request_shutdown()
        if self.worker is not None and self.worker.thread.is_alive():
            event.ignore()
            return
        self._timer.stop()
        event.accept()


def create_widget(parent=None):
    return ShellToolWidget(parent)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    # Optional host theme; the plugin also runs without the host directory.
    theme = Path(__file__).resolve().parents[2] / "launcher/ui/style.qss"
    if theme.is_file():
        app.setStyleSheet(theme.read_text(encoding="utf-8").replace(
            "__THEME_ASSETS__", theme.with_name("assets").as_posix()))
    window = create_widget()
    window.setAttribute(Qt.WA_QuitOnClose, True)
    window.setWindowTitle("蓝牙 Shell 调试")
    window.resize(1100, 850)
    window.show()
    sys.exit(app.exec())
