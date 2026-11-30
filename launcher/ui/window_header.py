"""A compact menu row with window controls and native window dragging."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QMenuBar, QToolButton, QWidget


class CaptionButton(QToolButton):
    def __init__(self, action: str, parent=None):
        super().__init__(parent)
        self.action = action
        self.setProperty("windowMaximized", False)
        self.restored = False
        self.setObjectName("windowCloseButton" if action == "close" else "windowCaptionButton")
        self.setFixedSize(46, 34)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName({"minimize": "最小化", "maximize": "最大化", "close": "关闭"}[action])
        self.setToolTip(self.accessibleName())

    def set_restored(self, restored: bool):
        self.restored = restored
        self.setAccessibleName("还原" if restored else "最大化")
        self.setToolTip(self.accessibleName())
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        color = "#FFFFFF" if self.action == "close" and self.underMouse() else "#526176"
        painter.setPen(QPen(QColor(color), 1))
        x, y = self.width() // 2 - 5, self.height() // 2 - 5
        if self.action == "minimize":
            painter.drawLine(x, y + 5, x + 10, y + 5)
        elif self.action == "close":
            painter.drawLine(x, y, x + 9, y + 9)
            painter.drawLine(x + 9, y, x, y + 9)
        elif self.restored:
            painter.drawLine(x + 2, y, x + 10, y)
            painter.drawLine(x + 10, y, x + 10, y + 8)
            painter.drawLine(x + 2, y, x + 2, y + 2)
            painter.drawLine(x + 8, y + 8, x + 10, y + 8)
            painter.drawRect(x, y + 2, 8, 8)
        else:
            painter.drawRect(x, y, 9, 9)


class WindowHeader(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("windowHeader")
        self.setFixedHeight(34)
        self._drag_offset: QPoint | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0)
        layout.setSpacing(0)
        self.menu_bar = QMenuBar(self)
        self.menu_bar.setObjectName("windowMenu")
        self.menu_bar.setNativeMenuBar(False)
        self.menu_bar.setFixedHeight(34)
        layout.addWidget(self.menu_bar, 0, Qt.AlignLeft)
        layout.addStretch(1)
        self.minimize_button = CaptionButton("minimize", self)
        self.maximize_button = CaptionButton("maximize", self)
        self.close_button = CaptionButton("close", self)
        self.minimize_button.clicked.connect(window.showMinimized)
        self.maximize_button.clicked.connect(self.toggle_maximized)
        self.close_button.clicked.connect(window.close)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)

    def toggle_maximized(self):
        window = self.window()
        window.showNormal() if window.isMaximized() else window.showMaximized()

    def sync_window_state(self):
        self.maximize_button.set_restored(self.window().isMaximized())
        self.close_button.setProperty("windowMaximized", self.window().isMaximized())
        self.close_button.style().unpolish(self.close_button)
        self.close_button.style().polish(self.close_button)
        self.close_button.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            window = self.window()
            handle = window.windowHandle()
            if handle is None or not handle.startSystemMove():
                self._drag_offset = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = None
            self.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
