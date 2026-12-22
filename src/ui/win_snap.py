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