from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication

from launcher.manifest import ManifestError, read_manifest
from launcher.ui.main_window import MainWindow


class PluginCategoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        for plugin_id, category, keywords in (
            ("alpha", "蓝牙工具", ["BtBatchOtaTool", "固件升级"]),
            ("beta", "蓝牙工具", []),
            ("gamma", "文本工具", []),
            ("delta", "", []),
        ):
            folder = self.root / plugin_id
            folder.mkdir()
            (folder / "plugin.py").write_text(
                "from PySide6.QtWidgets import QLabel\n"
                "def create_widget(parent=None):\n"
                f"    return QLabel({plugin_id!r}, parent)\n", encoding="utf-8")
            (folder / "config.json").write_text(json.dumps({
                "id": plugin_id, "name": plugin_id, "entry": "plugin.py",
                "category": category, "keywords": keywords,
            }), encoding="utf-8")
        self.window = MainWindow(self.root)

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.temporary.cleanup()

    def select(self, plugin_id):
        for _, _, items in self.window._category_groups.values():
            for item in items:
                if item.data(Qt.UserRole) == plugin_id:
                    self.window._list.setCurrentItem(item)
                    return
        self.fail(plugin_id)

    def test_metadata_merges_groups_and_defaults_without_loading_plugins(self):
        groups = self.window._category_groups
        self.assertEqual(set(groups), {"蓝牙工具", "文本工具", "其他工具"})
        self.assertEqual(len(groups["蓝牙工具"][2]), 2)
        self.assertIn("2", groups["蓝牙工具"][1].text())
        self.assertFalse(self.window._manager._loaded)
        self.assertIsNone(self.window._current_id)

    def test_collapse_does_not_unload_or_change_selected_tool(self):
        self.select("alpha")
        widget = self.window._stack.currentWidget()
        _, header, items = self.window._category_groups["蓝牙工具"]
        header.click()
        self.assertTrue(all(item.isHidden() for item in items))
        self.assertIs(self.window._stack.currentWidget(), widget)
        self.assertEqual(self.window._current_id, "alpha")
        header.click()
        self.assertTrue(all(not item.isHidden() for item in items))
        self.assertIs(self.window._stack.currentWidget(), widget)

    def test_search_expands_matches_and_restores_collapsed_state(self):
        group_item, header, items = self.window._category_groups["蓝牙工具"]
        header.click()
        self.window._search.setText("btbatchotatool")
        self.assertFalse(group_item.isHidden())
        self.assertTrue(header.isChecked())
        self.assertFalse(items[0].isHidden())
        self.assertTrue(items[1].isHidden())
        self.assertIn("1/2", header.text())
        self.assertTrue(self.window._category_groups["文本工具"][0].isHidden())
        self.window._search.clear()
        self.assertFalse(header.isChecked())
        self.assertTrue(all(item.isHidden() for item in items))

    def test_default_group_is_searchable_and_empty_results_hide_headers(self):
        self.window._search.setText("其他工具")
        self.assertFalse(self.window._category_groups["其他工具"][0].isHidden())
        self.assertFalse(self.window._category_groups["其他工具"][2][0].isHidden())
        self.window._search.setText("no-such-tool")
        self.assertTrue(all(group[0].isHidden() for group in self.window._category_groups.values()))

    def test_refresh_keeps_collapsed_selection_and_reads_changed_category(self):
        self.select("alpha")
        self.window._category_groups["蓝牙工具"][1].click()
        self.window.refresh_plugins()
        self.assertEqual(self.window._current_id, "alpha")
        self.assertEqual(self.window._stack.currentWidget().text(), "alpha")
        self.assertTrue(all(item.isHidden() for item in self.window._category_groups["蓝牙工具"][2]))
        path = self.root / "alpha/config.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["category"] = "开发调试"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.window.refresh_plugins()
        self.assertEqual(self.window._current_id, "alpha")
        self.assertEqual(len(self.window._category_groups["开发调试"][2]), 1)
        self.assertEqual(len(self.window._category_groups["蓝牙工具"][2]), 1)

    def test_keywords_are_optional_trimmed_and_validated(self):
        path = self.root / "alpha/config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["keywords"] = [" OTA ", "", "OTA"]
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(read_manifest(path).keywords, ("OTA",))
        del data["keywords"]
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(read_manifest(path).keywords, ())
        data["keywords"] = "OTA"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ManifestError, "keywords"):
            read_manifest(path)


if __name__ == "__main__":
    unittest.main()
