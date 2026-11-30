from __future__ import annotations

import ctypes
import os
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from launcher.ui.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]


class WindowHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyleSheet((ROOT / "launcher/ui/style.qss").read_text(encoding="utf-8"))

    def setUp(self):
        self.window = MainWindow(ROOT / "plugins")
        self.window.show()
        QTest.qWait(40)

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_menu_and_caption_buttons_share_the_top_row(self):
        window = self.window
        self.assertTrue(window.windowFlags() & Qt.FramelessWindowHint)
        header = window._window_bar
        self.assertEqual(header.mapTo(window, QPoint()).y(), 0)
        self.assertEqual(header.menu_bar.actions()[0].text(), "视图")
        self.assertEqual(header.menu_bar.mapTo(window, QPoint()).y(), 0)
        self.assertEqual(header.close_button.geometry().right(), window.width() - 1)
        self.assertEqual(header.minimize_button.accessibleName(), "最小化")
        actions = header.menu_bar.actions()[0].menu().actions()
        self.assertEqual([action.shortcut().toString() for action in actions], ["F5", "Ctrl+F"])

    def test_caption_buttons_maximize_restore_and_minimize(self):
        header = self.window._window_bar
        QTest.mouseClick(header.maximize_button, Qt.LeftButton)
        QTest.qWait(60)
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(header.maximize_button.accessibleName(), "还原")
        available = self.window.screen().availableGeometry()
        self.assertTrue(available.contains(self.window.frameGeometry()))
        QTest.mouseClick(header.maximize_button, Qt.LeftButton)
        QTest.qWait(60)
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(header.maximize_button.accessibleName(), "最大化")
        QTest.mouseClick(header.minimize_button, Qt.LeftButton)
        QTest.qWait(60)
        self.assertTrue(self.window.isMinimized())
        self.window.showNormal()

    def test_double_clicking_header_toggles_maximization(self):
        header = self.window._window_bar
        QTest.mouseDClick(header, Qt.LeftButton, pos=QPoint(300, 17))
        QTest.qWait(60)
        self.assertTrue(self.window.isMaximized())
        QTest.mouseDClick(header, Qt.LeftButton, pos=QPoint(300, 17))
        QTest.qWait(60)
        self.assertFalse(self.window.isMaximized())

    def test_dragging_blank_header_requests_native_window_move(self):
        header = self.window._window_bar
        with patch.object(self.window.windowHandle(), "startSystemMove", return_value=True) as move:
            QTest.mousePress(header, Qt.LeftButton, pos=QPoint(300, 17))
            move.assert_called_once_with()
            QTest.mouseRelease(header, Qt.LeftButton, pos=QPoint(300, 17))

    def test_close_button_uses_normal_window_close(self):
        QTest.mouseClick(self.window._window_bar.close_button, Qt.LeftButton)
        self.assertFalse(self.window.isVisible())

    @unittest.skipUnless(os.name == "nt", "Windows resize hit testing")
    def test_all_window_edges_and_corners_keep_native_resize_hits(self):
        if self.app.platformName() != "windows":
            self.skipTest("requires the Windows Qt platform plugin")
        api = ctypes.WinDLL("user32", use_last_error=True)
        api.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        api.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        api.SendMessageW.restype = wintypes.LPARAM
        handle = int(self.window.winId())
        rect = wintypes.RECT()
        self.assertTrue(api.GetWindowRect(handle, ctypes.byref(rect)))
        left, right, top, bottom = rect.left + 1, rect.right - 2, rect.top + 1, rect.bottom - 2
        cx, cy = (left + right) // 2, (top + bottom) // 2
        for x, y, expected in ((left, cy, 10), (right, cy, 11), (cx, top, 12),
                               (cx, bottom, 15), (left, top, 13), (right, top, 14),
                               (left, bottom, 16), (right, bottom, 17)):
            with self.subTest(x=x, y=y):
                position = (x & 0xFFFF) | ((y & 0xFFFF) << 16)
                self.assertEqual(api.SendMessageW(handle, 0x0084, 0, position), expected)


if __name__ == "__main__":
    unittest.main()
