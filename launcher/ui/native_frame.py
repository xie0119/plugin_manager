"""Keep Windows edge resizing and work-area maximization without a caption."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from functools import lru_cache


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class _MinMaxInfo(ctypes.Structure):
    _fields_ = [("ptReserved", wintypes.POINT), ("ptMaxSize", wintypes.POINT),
                ("ptMaxPosition", wintypes.POINT), ("ptMinTrackSize", wintypes.POINT),
                ("ptMaxTrackSize", wintypes.POINT)]


@lru_cache(maxsize=1)
def _user32():
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    api.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    api.MonitorFromWindow.restype = wintypes.HANDLE
    api.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
    return api


def handle_frame_message(window, message):
    if os.name != "nt":
        return None
    msg = wintypes.MSG.from_address(int(message))
    if msg.message not in (0x0084, 0x0024):  # WM_NCHITTEST, WM_GETMINMAXINFO
        return None
    api = _user32()
    if msg.message == 0x0084:
        if window.isMaximized() or window.isFullScreen():
            return None
        rect = wintypes.RECT()
        if not api.GetWindowRect(msg.hWnd, ctypes.byref(rect)):
            return None
        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        if not (rect.left <= x < rect.right and rect.top <= y < rect.bottom):
            return None
        border = max(4, round(5 * window.devicePixelRatioF()))
        left, right = x < rect.left + border, x >= rect.right - border
        top, bottom = y < rect.top + border, y >= rect.bottom - border
        if top and left:
            return True, 13  # HTTOPLEFT
        if top and right:
            return True, 14
        if bottom and left:
            return True, 16
        if bottom and right:
            return True, 17
        if left:
            return True, 10
        if right:
            return True, 11
        if top:
            return True, 12
        if bottom:
            return True, 15
        return None

    monitor = api.MonitorFromWindow(msg.hWnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    if not monitor or not api.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    sizing = _MinMaxInfo.from_address(msg.lParam)
    sizing.ptMaxPosition.x = info.rcWork.left - info.rcMonitor.left
    sizing.ptMaxPosition.y = info.rcWork.top - info.rcMonitor.top
    sizing.ptMaxSize.x = info.rcWork.right - info.rcWork.left
    sizing.ptMaxSize.y = info.rcWork.bottom - info.rcWork.top
    minimum = window.minimumSize().expandedTo(window.minimumSizeHint())
    scale = window.devicePixelRatioF()
    sizing.ptMinTrackSize.x = max(sizing.ptMinTrackSize.x, round(minimum.width() * scale))
    sizing.ptMinTrackSize.y = max(sizing.ptMinTrackSize.y, round(minimum.height() * scale))
    return True, 0
