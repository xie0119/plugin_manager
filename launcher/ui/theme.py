"""One application-wide theme, with file paths resolved for portable launches."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


def load_stylesheet(path: Path | None = None) -> str:
    source = (path or Path(__file__).with_name("style.qss")).resolve()
    return source.read_text(encoding="utf-8").replace(
        "__THEME_ASSETS__", source.with_name("assets").as_posix())


def apply_theme(app: QApplication) -> None:
    app.setStyleSheet(load_stylesheet())
