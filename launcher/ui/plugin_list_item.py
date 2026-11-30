from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton, QVBoxLayout, QWidget

from launcher.manifest import PluginManifest


class PluginListItemWidget(QWidget):
    """Preserve the original icon, title and description list layout."""

    def __init__(self, plugin: PluginManifest, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)
        icon = None
        if plugin.icon:
            pixmap = QPixmap(str(plugin.icon))
            if not pixmap.isNull():
                icon = QLabel()
                icon.setObjectName("pluginIcon")
                icon.setFixedSize(36, 36)
                icon.setPixmap(pixmap.scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        if icon is None:
            icon = QLabel(plugin.name[:1])
            icon.setObjectName("pluginFallbackIcon")
            icon.setFixedSize(36, 36)
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(5)
        title = QLabel(plugin.name)
        title.setTextFormat(Qt.PlainText)
        title.setObjectName("pluginTitle")
        description = QLabel(plugin.description)
        description.setTextFormat(Qt.PlainText)
        description.setObjectName("pluginSubtitle")
        description.setWordWrap(True)
        description.setMinimumWidth(0)
        text.addWidget(title)
        text.addWidget(description)
        layout.addLayout(text, 1)
        self.setToolTip("\n".join(value for value in (plugin.name, plugin.description, plugin.version) if value))

    def sizeHint(self) -> QSize:
        return QSize(244, max(92, super().sizeHint().height()))


class PluginSearchItemWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchEdit")
        self.search_edit.setPlaceholderText("搜索工具…")
        self.search_edit.setAccessibleName("搜索插件")
        self.search_edit.setClearButtonEnabled(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 10)
        layout.setSpacing(4)
        layout.addWidget(self.search_edit)

    def sizeHint(self) -> QSize:
        return QSize(244, 58)


class PluginCategoryWidget(QToolButton):
    """A category supplied by plugin metadata; never a loadable tool row."""

    def __init__(self, category: str, parent=None):
        super().__init__(parent)
        self.category = category
        self.setObjectName("pluginCategory")
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setAccessibleName(category + "分组")

    def update_group(self, matching: int, total: int, expanded: bool, searching: bool):
        count = f"{matching}/{total}" if searching else str(total)
        self.setText(f"{self.category}  ·  {count}")
        self.setChecked(expanded)
        self.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.setEnabled(not searching)
        hint = "搜索时自动展开匹配分组" if searching else "点击折叠或展开分组"
        self.setToolTip(self.category + "\n" + hint)

    def sizeHint(self) -> QSize:
        return QSize(244, 30)
