"""图标微反馈：操作成功后图标短暂 morph（如 复制→✓），到时复原。

toast 之外的一层「手感」反馈：眼睛在手边就能看到确认，不用去屏幕底部找 toast。
计时器以按钮为父对象，按钮销毁即失效，不会回调到已删除的控件。
"""
from PyQt6.QtCore import QTimer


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
