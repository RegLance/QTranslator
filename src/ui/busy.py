# -*- coding: utf-8 -*-
"""异步等待态与入场微动画共用件（清单 10）。

- start_busy_dots：按钮文字后挂「. / .. / ...」循环点，给出「仍在工作」的
  可见信号；返回 stop()，恢复原文字。计时器以按钮为父对象。
- grow_in：结果行/提示条从 0 高度长到自然高度（120ms OutCubic），
  只改 maximumHeight，不碰布局其它项，避免瞬间跳入。
"""
from PyQt6.QtCore import QTimer, QEasingCurve

try:
    from .anim_clock import animate_float, stop_driver
except ImportError:
    from src.ui.anim_clock import animate_float, stop_driver


def reserve_width(btn, labels):
    """把按钮最小宽度预留到给定文案集合的最大需求（含当前 padding）。

    只抬 minimumWidth、不压当前宽度：状态换文案时宽度不再跳变；
    累计调用单调不缩，未来更长文案（如英文界面）仍可自然撑大。
    """
    fm = btn.fontMetrics()
    cur = btn.text()
    # padding 只在首次（自然态）量一次并缓存：sizeHint 不保证随 setText 即时
    # 刷新，重复测量会把旧文案的 hint 当 padding 导致累计变宽
    pad = getattr(btn, '_reserve_pad', None)
    if pad is None:
        pad = max(btn.sizeHint().width() - fm.horizontalAdvance(cur), 0)
        btn._reserve_pad = pad
    texts = list(labels) + [cur]
    need = max(fm.horizontalAdvance(s) for s in texts) + pad + 2
    if need > btn.minimumWidth():
        btn.setMinimumWidth(need)
    return need


def start_busy_dots(btn, base=None, interval=320):
    """在按钮文字后循环追加呼吸点；返回 stop() 恢复原文字。

    宽度恒定：启动时按「原文案 / busy 文案 / 1~3 点」最大需求锁宽，
    呼吸点循环与起止换文案都不改宽度（实机报生成短文按钮宽度抖动）。
    """
    stop_prev = getattr(btn, '_busy_dots_stop', None)
    if stop_prev is not None:
        stop_prev()
    base = btn.text() if base is None else base
    reserve_width(btn, [base] + [base + '.' * k for k in (1, 2, 3)])
    locked = max(btn.minimumWidth(), btn.width())
    old_max = btn.maximumWidth()
    btn.setFixedWidth(locked)
    state = {'phase': 0}
    timer = QTimer(btn)
    timer.setInterval(interval)

    def tick():
        state['phase'] = (state['phase'] + 1) % 3
        btn.setText(base + '.' * (state['phase'] + 1))

    def stop():
        timer.stop()
        timer.deleteLater()
        btn.setText(base)
        btn.setMaximumWidth(old_max)
        btn.setMinimumWidth(locked)
        if getattr(btn, '_busy_dots_stop', None) is stop:
            btn._busy_dots_stop = None

    timer.timeout.connect(tick)
    tick()
    timer.start()
    btn._busy_dots_stop = stop
    return stop


def grow_in(widget, ms=120):
    """从 0 高度长到自然高度；结束后解除高度限制。"""
    h = widget.sizeHint().height()
    if h <= 0:
        h = widget.height() or 20
    old = getattr(widget, '_grow_in_drv', None)
    if old is not None:
        stop_driver(old)
    widget.setMaximumHeight(0)
    widget.show()

    def apply(v):
        widget.setMaximumHeight(int(round(v)))

    def done():
        widget.setMaximumHeight(16777215)

    widget._grow_in_drv = animate_float(
        widget, 0.0, float(h), ms, apply,
        easing=QEasingCurve.Type.OutCubic, on_finished=done)
    return widget._grow_in_drv