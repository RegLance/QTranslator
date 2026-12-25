# -*- coding: utf-8 -*-
"""Windows 原生标题栏拖拽（启用 Aero Snap / Win11 贴边布局）。

无框窗口若用 Qt 手动 move() 拖标题栏，Windows 不知道这是"标题栏拖拽"，
不会触发贴边 Snap / Snap Assist / Win11 顶部布局选择。把拖拽交给系统：
ReleaseCapture + SendMessage(WM_NCLBUTTONDOWN, HTCAPTION)，由 Windows
执行移动并在拖到屏幕边缘时显示 Snap 预览；松手后自动吸附/最大化。
窗口需含 WS_THICKFRAME（本项目无框窗已具备），最大化状态由 changeEvent 同步。
"""
import ctypes
import sys

_WM_NCLBUTTONDOWN = 0x00A1
_HT_CAPTION = 2


def title_double_click(widget, pos) -> bool:
    """识别标题栏双击的「第二次按下」，供 mousePressEvent 先于原生拖拽拦截。

    原生 caption 拖拽（SendMessage WM_NCLBUTTONDOWN）是模态移动循环，会吞掉
    Qt 的双击事件序列，导致 mouseDoubleClickEvent 收不到；故在按下时用时间戳
    手动判定：间隔 ≤ 系统双击间隔、落点接近、且窗口未移动过（移动过=拖拽而非
    双击）。命中返回 True 并清空记录，调用方据此切换最大化。"""
    import time
    from PyQt6.QtWidgets import QApplication
    now = time.monotonic()
    last_t = getattr(widget, '_title_last_press_t', 0.0)
    last_pos = getattr(widget, '_title_last_press_pos', None)
    last_win = getattr(widget, '_title_last_press_winpos', None)
    if (last_pos is not None
            and (now - last_t) * 1000 <= QApplication.doubleClickInterval()
            and (pos - last_pos).manhattanLength() <= 6
            and widget.pos() == last_win):
        widget._title_last_press_pos = None
        return True
    widget._title_last_press_t = now
    widget._title_last_press_pos = pos
    widget._title_last_press_winpos = widget.pos()
    return False


def start_caption_drag(widget) -> bool:
    """在标题栏非按钮区按下时调用：交给 Windows 原生拖拽（含 Snap）。

    SendMessage 为模态移动循环：拖拽期间 Qt 事件暂停（流式刷新自然暂停），
    松手后返回。非 win32 或失败返回 False，调用方可回退手动拖拽。
    """
    if sys.platform != 'win32':
        return False
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return False
        u = ctypes.windll.user32
        u.ReleaseCapture()
        u.SendMessageW(hwnd, _WM_NCLBUTTONDOWN, _HT_CAPTION, 0)
        return True
    except Exception:
        return False