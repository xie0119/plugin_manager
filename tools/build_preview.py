"""Build the stable EXE with external bootstrap.py and the current local UI."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-packages", type=Path, required=True,
                        help="已安装并验证的运行依赖目录")
    parser.add_argument("--name", default="PluginManager-UI-Preview")
    args = parser.parse_args()
    if Path(args.name).name != args.name or args.name in (".", ".."):
        raise ValueError("预览版名称必须是单个目录名")
    release_parent = (ROOT / "dist" / args.name).resolve()
    if release_parent.parent != (ROOT / "dist").resolve():
        raise ValueError("预览版必须输出到 dist 的直接子目录")
    if release_parent.exists():
        raise FileExistsError(f"预览目录已存在，请指定其他 --name：{release_parent}")
    dependencies = args.site_packages.resolve()
    if not (dependencies / "PySide6").is_dir() or not (dependencies / "bleak").is_dir():
        raise ValueError("依赖目录缺少 PySide6 或 bleak")
    runtime = ROOT / "build" / "portable-runtime"
    if not (runtime / "python/python.exe").is_file() or not (runtime / "git/cmd/git.exe").is_file():
        raise FileNotFoundError("缺少已准备的便携运行环境，请先构建正式启动器")

    environment = os.environ.copy()
    environment["PYINSTALLER_CONFIG_DIR"] = str(ROOT / "build/pyinstaller-cache")
    subprocess.run([
        sys.executable, "-B", "-m", "PyInstaller", "--noconfirm",
        "--workpath", str(ROOT / "build" / args.name),
        "--distpath", str(release_parent), str(ROOT / "main.spec"),
    ], cwd=ROOT, env=environment, check=True)
    release = release_parent / "PluginManager"
    print("Copying portable runtimes and the local UI snapshot", flush=True)
    ignored = shutil.ignore_patterns("__pycache__", "*.pyc", "settings.json", "settings.json.tmp")
    shutil.copytree(runtime, release / "runtime", ignore=ignored)
    repository = release / "repository"
    repository.mkdir()
    for directory in ("launcher", "plugins"):
        shutil.copytree(ROOT / directory, repository / directory, ignore=ignored)
    for name in ("main.py", "requirements.txt", "pyproject.toml", "README.md"):
        shutil.copy2(ROOT / name, repository / name)
    shutil.copy2(ROOT / "bootstrap.py", release)
    config = json.loads((ROOT / "launcher-config.json").read_text(encoding="utf-8"))
    config["update_on_launch"] = False
    config["entry_point"] = "preview.py"
    (release / "launcher-config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (repository / "preview.py").write_text('''"""Select the OTA tool, then run the real business entry point."""
from pathlib import Path
import runpy
from PySide6.QtCore import Qt
import launcher.app as application

class PreviewWindow(application.MainWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(Qt.UserRole) == 'bt_batch_ota_tool':
                self._list.setCurrentItem(item)
                break

application.MainWindow = PreviewWindow
runpy.run_path(str(Path(__file__).with_name('main.py')), run_name='__main__')
''', encoding="utf-8")

    git = release / "runtime/git/cmd/git.exe"
    subprocess.run([str(git), "init", str(repository)], check=True, env=environment)
    subprocess.run([str(git), "-c", "safe.directory=" + repository.as_posix(),
                    "-C", str(repository), "remote", "add", "origin",
                    config["repository_url"]], check=True, env=environment)
    python = release / "runtime/python/python.exe"
    venv = release / ".venv"
    print("Preparing the bundled dependencies for immediate launch", flush=True)
    subprocess.run([str(python), "-I", "-m", "venv", str(venv)], check=True, env=environment)
    shutil.copytree(dependencies, venv / "Lib/site-packages", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    version = subprocess.check_output(
        [str(python), "-I", "-c", "import sys; print(sys.version)"], text=True).strip()
    (venv / "launcher-owned.json").write_text(
        json.dumps({"python": str(python), "version": version}), encoding="utf-8")
    (release / "预览说明.txt").write_text(
        "双击 PluginManager.exe 查看最新 UI。\n"
        "本目录自带 Python、Git 和插件依赖，无需安装，启动后自动选择蓝牙批量 OTA。\n"
        "这是当前本地源码的预览副本，自动更新已关闭。未编译业务源码。\n",
        encoding="utf-8")
    (release / "build-info.json").write_text(json.dumps({
        "mode": "local-ui-preview", "compiled_entry": "launcher_entry.py",
        "bootstrap_entry": "bootstrap.py", "bootstrap_source_compiled": False,
        "business_source_compiled": False, "update_on_launch": False,
    }, indent=2), encoding="utf-8")
    print(f"Preview executable: {release / 'PluginManager.exe'}", flush=True)


if __name__ == "__main__":
    main()
