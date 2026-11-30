from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import launcher_entry


class LauncherEntryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="launcher 中文 ")
        self.root = Path(self.temporary.name)
        self.directory_patch = patch.object(launcher_entry, "install_directory", return_value=self.root)
        self.directory_patch.start()

    def tearDown(self):
        self.directory_patch.stop()
        self.temporary.cleanup()

    def prepare(self):
        (self.root / "bootstrap.py").write_text("print('external')", encoding="utf-8")
        interpreter = self.root / "runtime/python" / ("pythonw.exe" if os.name == "nt" else "python")
        interpreter.parent.mkdir(parents=True)
        interpreter.touch()
        return interpreter

    def test_external_script_uses_bundled_interpreter_and_preserves_arguments(self):
        interpreter = self.prepare()
        arguments = ["--headless", "--prepare-only", "--", "--plugins-dir", "D:/工具 路径"]
        with patch.object(launcher_entry, "_spawn", return_value=SimpleNamespace(wait=lambda: 0)) as spawn:
            self.assertEqual(launcher_entry.main(arguments), 0)
        command = spawn.call_args.args[0]
        self.assertEqual(command, [str(interpreter), "-I", "-X", "utf8", "-u", str(self.root / "bootstrap.py"),
                                   "--install-dir", str(self.root), *arguments])
        self.assertEqual(spawn.call_args.kwargs["cwd"], str(self.root))

    def test_missing_script_fails_without_starting_python(self):
        with patch.object(launcher_entry, "_spawn") as spawn, patch("sys.stderr", io.StringIO()):
            self.assertEqual(launcher_entry.main(["--headless"]), 1)
        spawn.assert_not_called()
        self.assertIn("缺少启动脚本", (self.root / "logs/entry.log").read_text(encoding="utf-8"))

    def test_missing_runtime_is_reported(self):
        (self.root / "bootstrap.py").write_text("pass", encoding="utf-8")
        with patch.object(launcher_entry, "_spawn") as spawn, patch("sys.stderr", io.StringIO()):
            self.assertEqual(launcher_entry.main(["--headless"]), 1)
        spawn.assert_not_called()
        self.assertIn("缺少便携 Python", (self.root / "logs/entry.log").read_text(encoding="utf-8"))

    def test_script_failure_reports_current_output_without_old_log_tail(self):
        self.prepare()
        (self.root / "logs").mkdir()
        (self.root / "logs/entry.log").write_text("OLD_SESSION\n", encoding="utf-8")
        def failed(command, **options):
            options["stdout"].write(b"SyntaxError: BROKEN_EXTERNAL_SCRIPT\n")
            return SimpleNamespace(wait=lambda: 7)
        output = io.StringIO()
        with patch.object(launcher_entry, "_spawn", side_effect=failed), patch("sys.stderr", output):
            self.assertEqual(launcher_entry.main(["--headless"]), 1)
        self.assertIn("BROKEN_EXTERNAL_SCRIPT", output.getvalue())
        self.assertNotIn("OLD_SESSION", output.getvalue())

    def test_frozen_environment_is_cleaned_only_for_child(self):
        with patch.dict(os.environ, {"PYTHONHOME": "wrong", "PYTHONPATH": "wrong",
                                     "_PYI_PARENT_PROCESS_LEVEL": "2", "TCL_LIBRARY": "wrong",
                                     "https_proxy": "http://proxy:8888"}):
            child = launcher_entry.child_environment(self.root)
            for name in ("PYTHONHOME", "PYTHONPATH", "_PYI_PARENT_PROCESS_LEVEL", "TCL_LIBRARY"):
                self.assertNotIn(name, child)
            self.assertEqual(child.get("https_proxy") or child.get("HTTPS_PROXY"), "http://proxy:8888")
            self.assertEqual(os.environ["PYTHONHOME"], "wrong")

    @unittest.skipUnless(os.name == "nt", "Windows error dialog")
    def test_interactive_entry_failure_displays_an_error_dialog(self):
        with patch.object(launcher_entry.ctypes.windll.user32, "MessageBoxW") as dialog:
            self.assertEqual(launcher_entry.main([]), 1)
        dialog.assert_called_once()
        self.assertIn("bootstrap.py", dialog.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
