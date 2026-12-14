"""次级窗入场：**已还原为瞬时显示（无入场动画）**。

历史/词汇/帮助/提醒管理/chat/设置 曾做 120ms 透明度+上移入场；在性能一般的
机器上 layered 窗每帧 alpha 合成出现闪烁/生硬，且无法远程验证优化效果，
按用户决定还原成以前的瞬时 show。保留函数签名与调用点（no-op），
单词卡/提醒气泡/划词工具栏/翻译图标各自的入场不受影响。
"""
from PyQt6.QtCore import QObject, QEvent, QTimer

try:
    from .anim_clock import animate_float
except ImportError:
    from src.ui.anim_clock import animate_float

ENTRANCE_MS = 120
ENTRANCE_DY = 2


def play_window_entrance(win, ms=ENTRANCE_MS, dy=ENTRANCE_DY):
    """no-op：瞬时显示。仅确保不透明度为 1（防旧版本残留半透明）。"""
    try:
        if win.windowOpacity() != 1.0:
            win.setWindowOpacity(1.0)
    except Exception:
        pass
    win._entrance_running = False


class _EntranceFilter(QObject):
    def eventFilter(self, obj, ev):
        return False


def install_entrance(win):
    """no-op：不再挂 Show 入场过滤器（还原瞬时显示）。保留签名兼容调用点。"""
    return None
