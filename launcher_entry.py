"""Stable EXE entry point: delegate all startup work to external bootstrap.py."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path


def install_directory() -> Path:
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def child_environment(root: Path) -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "TCL_LIBRARY", "TK_LIBRARY",
                 "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "_MEIPASS2"):
        environment.pop(name, None)
    for name in tuple(environment):
        if name.startswith("_PYI_"):
            environment.pop(name, None)
    environment.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1")
    environment["PATH"] = str(root / "runtime/python") + os.pathsep + environment.get("PATH", "")
    return environment


def _spawn(command, **options):
    kernel = None
    previous = None
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
        if getattr(sys, "frozen", False):
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            buffer = ctypes.create_unicode_buffer(32768)
            kernel.GetDllDirectoryW(len(buffer), buffer)
            previous = buffer.value
            kernel.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(command, **options)
    finally:
        if kernel is not None:
            kernel.SetDllDirectoryW(previous or None)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    # Bootstrap owns CLI parsing; the EXE only uses this to suppress GUI errors
    # for explicitly non-interactive invocations.
    launcher_arguments = arguments[:arguments.index("--")] if "--" in arguments else arguments
    interactive = not any(value in launcher_arguments for value in
                          ("--headless", "--check-environment", "--help", "-h"))
    root = install_directory()
    log_path = root / "logs/entry.log"
    offset = 0
    try:
        script = root / "bootstrap.py"
        interpreter = root / "runtime/python" / ("pythonw.exe" if os.name == "nt" else "python")
        if not script.is_file():
            raise FileNotFoundError(f"缺少启动脚本：{script}，请恢复 bootstrap.py 或重新安装。")
        if not interpreter.is_file():
            raise FileNotFoundError(f"缺少便携 Python：{interpreter}，请重新安装完整程序。")
        log_path.parent.mkdir(exist_ok=True)
        offset = log_path.stat().st_size if log_path.exists() else 0
        with log_path.open("ab", buffering=0) as output:
            output.write(b"\n--- external bootstrap.py ---\n")
            child = _spawn(
                [str(interpreter), "-I", "-X", "utf8", "-u", str(script), "--install-dir", str(root), *arguments],
                cwd=str(root), env=child_environment(root), stdin=subprocess.DEVNULL,
                stdout=output, stderr=subprocess.STDOUT,
            )
            code = child.wait()
        if code:
            with log_path.open("rb") as log:
                log.seek(max(offset, log_path.stat().st_size - 2000))
                detail = log.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"启动脚本执行失败（{code}），日志：{log_path}\n{detail}")
        return 0
    except Exception as error:
        message = str(error)
        try:
            log_path.parent.mkdir(exist_ok=True)
            with log_path.open("a", encoding="utf-8") as log:
                log.write(message + "\n")
        except OSError:
            pass
        if interactive and os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, message, "PluginManager 启动失败", 0x10)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
