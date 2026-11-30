"""Verify a compiled EXE delegates to a replaceable external bootstrap.py."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="用于验收的已解出安装包或预览目录")
    args = parser.parse_args()
    root = args.directory.resolve()
    executable = root / "PluginManager.exe"
    script = root / "bootstrap.py"
    original = script.read_bytes()
    original_hash = hashlib.sha256(executable.read_bytes()).hexdigest()
    output = root / "logs/external-bootstrap-probe.json"
    environment = os.environ.copy()
    environment["PATH"] = os.pathsep.join([
        str(Path(os.environ["SystemRoot"]) / "System32"), os.environ["SystemRoot"]])
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        environment.pop(name, None)

    def run():
        return subprocess.run([str(executable), "--headless", "--prepare-only", "--", "参数 中文"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=environment, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)

    def probe(version):
        script.write_text(f'''import ctypes, json, sys
from pathlib import Path
root = Path(__file__).resolve().parent
(root / 'logs').mkdir(exist_ok=True)
(root / 'logs/external-bootstrap-probe.json').write_text(json.dumps({{
    'version': {version!r}, 'python': sys.executable, 'script': __file__,
    'arguments': sys.argv[1:], 'console': ctypes.windll.kernel32.GetConsoleWindow(),
    'utf8_mode': sys.flags.utf8_mode,
}}, ensure_ascii=False), encoding='utf-8')
''', encoding="utf-8")
        result = run()
        assert result.returncode == 0, result.stdout
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["version"] == version
        assert data["console"] == 0
        assert data["utf8_mode"] == 1
        assert Path(data["script"]).resolve() == script
        assert Path(data["python"]).resolve() == root / "runtime/python/pythonw.exe"
        assert data["arguments"] == ["--install-dir", str(root), "--headless", "--prepare-only", "--", "参数 中文"]

    try:
        probe("first")
        probe("replaced-without-recompile")
        assert hashlib.sha256(executable.read_bytes()).hexdigest() == original_hash
        script.write_text("invalid Python !!!", encoding="utf-8")
        offset = (root / "logs/entry.log").stat().st_size
        assert run().returncode != 0
        with (root / "logs/entry.log").open("rb") as log:
            log.seek(offset)
            assert "SyntaxError" in log.read().decode("utf-8")
        script.unlink()
        assert run().returncode != 0
        assert "缺少启动脚本" in (root / "logs/entry.log").read_text(encoding="utf-8", errors="replace")
    finally:
        script.write_bytes(original)
        output.unlink(missing_ok=True)
    report = {"external_bootstrap_execution": "passed", "script_replacement_without_recompile": "passed",
              "missing_script_error": "passed", "broken_script_error": "passed", "console_absent": "passed",
              "utf8_error_output": "passed", "system_python_git_removed_from_path": True,
              "executable_sha256": original_hash}
    (root / "entry-verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
