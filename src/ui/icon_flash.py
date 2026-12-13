"""图标微反馈：操作成功后图标短暂 morph（如 复制→✓），到时复原。

toast 之外的一层「手感」反馈：眼睛在手边就能看到确认，不用去屏幕底部找 toast。
计时器以按钮为父对象，按钮销毁即失效，不会回调到已删除的控件。
"""
from PyQt6.QtCore import QTimer, Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor


def make_check_icon(color: str, size: int = 64) -> QIcon:
    """自绘 ✓ 图标（随主题色），供复制/收藏成功的 morph 反馈共用。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(size * 0.09)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = size
    p.drawLine(int(s * 0.24), int(s * 0.52), int(s * 0.42), int(s * 0.70))
    p.drawLine(int(s * 0.42), int(s * 0.70), int(s * 0.76), int(s * 0.30))
    p.end()
    return QIcon(pm)


def crossfade_icon(btn, old_icon, new_icon, ms: int = 120):
    """图标交叉淡入（勾选框等瞬切图标的微动画）。

    每帧把 old/new 两张 pixmap 按 alpha 合成后 setIcon；
    动画以 btn 为父对象，连点时中断续接（从当前进度继续）。
    """
    try:
        from .anim_clock import animate_float, stop_driver
    except ImportError:
        from src.ui.anim_clock import animate_float, stop_driver
    old_drv = getattr(btn, '_icon_xfade_driver', None)
    if old_drv is not None:
        stop_driver(old_drv)
    size = btn.iconSize()
    if size.isEmpty():
        size = QSize(16, 16)
    w, h = size.width(), size.height()
    pm_old = old_icon.pixmap(w, h)
    pm_new = new_icon.pixmap(w, h)
    state = {'p': getattr(btn, '_icon_xfade_p', 0.0)}

    def apply(p):
        state['p'] = p
        btn._icon_xfade_p = p
        out = QPixmap(w, h)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setOpacity(1.0 - p)
        painter.drawPixmap(0, 0, pm_old)
        painter.setOpacity(p)
        painter.drawPixmap(0, 0, pm_new)
        painter.end()
        btn.setIcon(QIcon(out))

    def done():
        btn._icon_xfade_p = 0.0
        btn.setIcon(new_icon)

    if pm_old.isNull() or pm_new.isNull():
        btn.setIcon(new_icon)
        return None
    btn._icon_xfade_driver = animate_float(
        btn, state['p'], 1.0, ms, apply, on_finished=done)
    return btn._icon_xfade_driver


def flash_icon(btn, flash, restore=None, ms=900):
    """把 btn 图标换成 flash，ms 后复原（restore 缺省为换之前的图标）。

    连点时重置上一个复原计时，避免提前复原。
    """
    orig = restore if restore is not None else btn.icon()
    old = getattr(btn, '_icon_flash_timer', None)
    if old is not None:
        old.stop()
        old.deleteLater()
    btn.setIcon(flash)
    timer = QTimer(btn)
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: btn.setIcon(orig))
    timer.start(ms)
    btn._icon_flash_timer = timer
    return timer
