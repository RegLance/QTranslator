"""次级窗入场：120ms 透明度 0→1 + 上移 2px 落定（克制档）。

主窗不做（常驻工具窗，每次唤起都淡入会显得拖沓）；单词卡/提醒气泡/划词工具栏
已有各自入场。这里覆盖历史/词汇/帮助/提醒管理/chat 五个次级窗。

顶层窗用 windowOpacity（不碰滚动内容、不加 QGraphicsOpacityEffect，
规避分数 DPI 下 opacity effect 的亚像素残影教训）。
"""
from PyQt6.QtCore import QObject, QEvent, QTimer

try:
    from .anim_clock import animate_float
except ImportError:
    from src.ui.anim_clock import animate_float

ENTRANCE_MS = 120
ENTRANCE_DY = 2


def play_window_entrance(win, ms=ENTRANCE_MS, dy=ENTRANCE_DY):
    if getattr(win, '_entrance_running', False):
        return
    win._entrance_running = True

    def _start():
        # 延到下一个事件循环 turn 再取基准坐标：Show 事件时窗口几何可能尚未落定
        # 预渲染守卫：启动离屏预渲染（move(-9999)+show+hide）不播入场，
        # 否则动画落定会把预渲染恢复好的原位覆写回 -9999
        if not win.isVisible() or win.x() <= -5000 or win.y() <= -5000:
            win._entrance_running = False
            return
        base_y = win.y()
        base_x = win.x()
        win.setWindowOpacity(0.0)
        win.move(base_x, base_y + dy)

        def _upd(v):
            if not win.isVisible():
                return
            win.setWindowOpacity(v)
            win.move(base_x, base_y + int(round(dy * (1.0 - v))))

        def _done():
            win._entrance_running = False
            if not win.isVisible():
                return
            win.setWindowOpacity(1.0)
            win.move(base_x, base_y)

        animate_float(win, 0.0, 1.0, ms, on_update=_upd, on_finished=_done)

    QTimer.singleShot(0, _start)


class _EntranceFilter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show:
            play_window_entrance(obj)
        return False


def install_entrance(win):
    """给窗口挂 Show 事件入场过滤器（随窗口销毁）。"""
    f = _EntranceFilter(win)
    win.installEventFilter(f)
    win._entrance_filter = f
    return f
