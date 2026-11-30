"""One worker serializes all BLE access; importing it never starts a thread."""

from __future__ import annotations

import queue
import threading

from ..btotatool import transport as tp
from .client import ShellSession


class Worker:
    def __init__(self, events, session=None, scanner=None):
        self.events = events
        self.cancel = threading.Event()
        self.session = session or ShellSession(
            log=lambda text: events.put(("log", text)), cancel=self.cancel)
        self.scanner = scanner or tp.scan_ble
        self.jobs = queue.Queue()
        self.thread = threading.Thread(target=self.run, name="plugin-shell-worker", daemon=False)
        self.thread.start()

    def run(self):
        try:
            while True:
                action, args = self.jobs.get()
                if action == "close":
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
                        self.events.put(("device_info", self.session.query_info(*args)))
                    elif action in ("execute", "resume"):
                        self.events.put(("result", getattr(self.session, action)(*args)))
                    else:
                        raise ValueError("未知 Shell 任务：" + action)
                except Exception as error:
                    self.events.put(("error", str(error)))
                finally:
                    self.events.put(("done", (action, self.session.connected, self.session.pending)))
        finally:
            try:
                self.session.close()
            except Exception as error:
                self.events.put(("error", "断开连接失败：" + str(error)))
            self.events.put(("closed", None))
