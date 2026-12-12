"""滚动条「闲时淡出」共用件。

翻译窗最早实现了这套行为（_fade_scrollbar），其余表面（历史/词汇/帮助/设置/
chat）此前滚动条常显，观感不统一。这里抽成可复用控制器：

- 进入/滚轮/按键/滚动值变化 → 淡入（占位宽度恒定，不引起文本抖动）；
- 离开或停止活动 IDLE_MS 后 → 淡出到全透明（仍占位）；
- 样式由 builder(theme, alpha) 生成，默认走 get_scrollbar_style(theme, alpha)，
  chat 等自定义 QSS 表面传自己的 builder。

动画统一走 anim_clock.animate_float（高帧率手动 scrub），不用 Qt 内置 60fps。
"""
from PyQt6.QtCore import QObject, QEvent, QTimer

try:
    from ..utils.theme import get_theme, get_scrollbar_style, get_theme_manager
except ImportError:
    from src.utils.theme import get_theme, get_scrollbar_style, get_theme_manager

try:
    from .anim_clock import animate_float, stop_driver
except ImportError:
    from src.ui.anim_clock import animate_float, stop_driver

IDLE_MS = 1200     # 停止活动后多久开始淡出
FADE_MS = 160      # 淡入/淡出时长（克制档）


class ScrollbarFader(QObject):
    """给一组滚动条挂闲时淡显隐。owner 为父对象，随窗口销毁。"""

    def __init__(self, owner, bars, builder=None, idle_ms=IDLE_MS):
        super().__init__(owner)
        self._bars = [b for b in bars if b is not None]
        self._builder = builder or (lambda th, a: get_scrollbar_style(th, alpha=a))
        self._idle_ms = idle_ms
        self._alpha = 0.0
        self._driver = None
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.timeout.connect(lambda: self._fade_to(0.0))
        get_theme_manager().theme_changed.connect(self.refresh_theme)
        for bar in self._bars:
            bar.installEventFilter(self)
            host = bar.parentWidget()
            if host is not None:
                host.installEventFilter(self)
            bar.valueChanged.connect(self._on_value_changed)
            bar.rangeChanged.connect(self._on_range_changed)
        self._apply(0.0)

    # -- 事件 -------------------------------------------------------------
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.Enter, QEvent.Type.Wheel,
                 QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress):
            self.wake()
        elif t == QEvent.Type.Leave:
            self._idle.start(self._idle_ms)
        return False

    def _on_value_changed(self, _value):
        self.wake()

    def _on_range_changed(self, _min, _max):
        # 几何/内容变化后重贴当前 alpha 的样式，避免样式被重建冲掉
        self._apply(self._alpha)

    # -- 控制 -------------------------------------------------------------
    def wake(self):
        """有活动：重置闲时计时并淡入。"""
        self._idle.start(self._idle_ms)
        self._fade_to(1.0)

    def refresh_theme(self):
        """主题切换后按当前 alpha 重贴样式。"""
        self._apply(self._alpha)

    def _fade_to(self, target):
        if abs(self._alpha - target) < 0.01:
            return
        stop_driver(self._driver)
        self._driver = animate_float(self, self._alpha, target, FADE_MS,
                                     on_update=self._apply)

    def _apply(self, alpha):
        self._alpha = alpha
        th = get_theme()
        sheet = self._builder(th, alpha)
        for bar in self._bars:
            bar.setStyleSheet(sheet)


def attach_scroll_fade(widget, bars=None, builder=None, idle_ms=IDLE_MS):
    """便捷入口：把 fader 挂到 widget 上（属性 _scroll_fader），返回 fader。"""
    if bars is None:
        bars = []
        for name in ('verticalScrollBar', 'horizontalScrollBar'):
            fn = getattr(widget, name, None)
            if callable(fn):
                bars.append(fn())
    fader = ScrollbarFader(widget, bars, builder=builder, idle_ms=idle_ms)
    widget._scroll_fader = fader
    return fader
