# -*- coding: utf-8 -*-
"""按压缩放弹跳按钮（B1 方案）。

按下时以按钮中心为原点把绘制内容缩到 PRESS_SCALE（约 70ms），
松开时用 OutBack 缓动弹回 1.0（约 200ms，带轻微过冲）。

要点：
- 只缩放 paintEvent 里的绘制内容，控件几何不变 —— 布局、宽度自适应、
  QSS 颜色/hover/pressed/主题全部照常生效（仍走 style().drawControl）。
- 点击后立即被禁用的场景（如进入流式翻译）：changeEvent 里强制弹回，
  避免按钮保持缩小状态。
- pulse()：供键盘触发（Enter 执行默认功能）时调用，获得同样的按压反馈。
- 动画以按钮自身为 parent，随控件销毁；隐藏时立即复位，防止下次显示仍缩小。
"""

from PyQt6.QtCore import (
    Qt, QEvent, QTimer, QPropertyAnimation, QEasingCurve, pyqtProperty,
)
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QPushButton, QStyle, QStyleOptionButton

try:
    from .anim_clock import PreciseAnimDriver
except ImportError:
    from src.ui.anim_clock import PreciseAnimDriver


class AnimatedButton(QPushButton):
    """带按压缩放弹跳动画的 QPushButton，drop-in 替换普通 QPushButton。"""

    PRESS_SCALE = 0.94     # 按下缩小到 94%
    PRESS_MS = 70          # 按下收缩时长
    RELEASE_MS = 200       # 松开弹回时长（OutBack 过冲）

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._scale = 1.0
        self._anim = QPropertyAnimation(self, b"pressScale", self)
        self._anim.setDuration(self.RELEASE_MS)
        self._anim.setEndValue(1.0)
        # 高帧率驱动（Qt 默认动画时钟只有 ≈60fps）
        self._driver = PreciseAnimDriver(self._anim, self)

    # ---- 可动画属性 ----

    def _get_scale(self) -> float:
        return self._scale

    def _set_scale(self, value: float):
        self._scale = float(value)
        self.update()

    pressScale = pyqtProperty(float, fget=_get_scale, fset=_set_scale)

    # ---- 动画驱动 ----

    def _animate_to(self, target: float, duration: int, easing: QEasingCurve.Type):
        self._driver.stop()
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(easing)
        self._anim.setStartValue(self._scale)
        self._anim.setEndValue(target)
        self._driver.start()

    def _bounce_back(self, easing=QEasingCurve.Type.OutBack):
        self._animate_to(1.0, self.RELEASE_MS, easing)

    # ---- 鼠标事件 ----

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._animate_to(self.PRESS_SCALE, self.PRESS_MS,
                             QEasingCurve.Type.OutQuad)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._bounce_back()
        super().mouseReleaseEvent(event)

    # ---- 边界情况 ----

    def changeEvent(self, event):
        # 点击后立即禁用（流式翻译等）：禁用态收不到鼠标释放事件，强制弹回
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._bounce_back(easing=QEasingCurve.Type.OutQuad)
        super().changeEvent(event)

    def hideEvent(self, event):
        # 隐藏时复位，防止动画中断后下次显示仍是缩小状态
        self._driver.stop()
        self._scale = 1.0
        self.update()
        super().hideEvent(event)

    # ---- 键盘触发反馈 ----

    def pulse(self):
        """快速缩一下再弹回（Enter 执行默认功能等非鼠标触发场景）。"""
        if not self.isEnabled():
            return
        self._animate_to(self.PRESS_SCALE, self.PRESS_MS,
                         QEasingCurve.Type.OutQuad)
        QTimer.singleShot(self.PRESS_MS + 10, self._pulse_release)

    def _pulse_release(self):
        # 若期间用户真的按下了鼠标，交给鼠标事件处理，不重复弹回
        if not self.isDown():
            self._bounce_back()

    # ---- 绘制 ----

    def paintEvent(self, event):
        if abs(self._scale - 1.0) < 0.001:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        painter.translate(w / 2.0, h / 2.0)
        painter.scale(self._scale, self._scale)
        painter.translate(-w / 2.0, -h / 2.0)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        self.style().drawControl(
            QStyle.ControlElement.CE_PushButton, opt, painter, self)