# -*- coding: utf-8 -*-
"""自绘圆角盒：原文/译文框的外框。

为什么不用 QSS border-radius：
1 QSS 给 QWidget 设 background-color 会连带方形 autoFill 打底，圆角画在其上，
  四角仍露出方形底色（隔离渲染验证过，连 QPushButton 都如此）；
2 历史上给滚动文本框/容器加 QSS 圆角会生成裁剪遮罩，高度调整后滚动产生截断行残影。

自绘方案只画一个圆角矩形底 + 1px 圆角描边，不设置任何遮罩、不裁剪子控件，
滚动与高度动画完全不经过它，残影风险为零。子控件（透明文本框、悬浮按钮）照常叠画。
"""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame

import math


class RoundedBoxFrame(QFrame):
    """圆角底色 + 圆角描边的容器框，焦点态描边换中性焦点色（调用方传入）。"""

    def __init__(self, parent=None, radius: float = 6.0):
        super().__init__(parent)
        self._radius = float(radius)
        self._bg = QColor("#ffffff")
        self._border = QColor("#e0e0e0")
        self._focus_border = QColor("#007AFF")
        self._focused = False
        # 不让 QSS/palette 方形打底盖住圆角
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def set_box_colors(self, bg: str, border: str, focus_border: str):
        self._bg = QColor(bg)
        self._border = QColor(border)
        self._focus_border = QColor(focus_border)
        self.update()

    def set_box_focused(self, focused: bool):
        if self._focused == focused:
            return
        self._focused = focused
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 描边恒为 1 个「物理」像素：paintEvent 的 painter 已带 dpr 基础变换
        # （逻辑→物理），再乘 1/dpr 即进入物理像素空间作图。
        # 中心线还必须补偿「窗口物理原点的小数部分」：deviceTransform 的
        # dx/dy 是 widget 左上角的全局物理坐标，窗口居中/布局常使其带小数
        # （如 y=123.4）。不补偿时该方向两条边的中心线落在 x.9 而非 x.5，
        # 1px 描边被抗锯齿拆成 0.95+0.39 两行 → 观感比另一方向细/淡。
        t = p.deviceTransform()
        fx = t.dx() - math.floor(t.dx())
        fy = t.dy() - math.floor(t.dy())
        dpr = self.devicePixelRatioF() or 1.0
        dw = round(self.width() * dpr)
        dh = round(self.height() * dpr)
        p.scale(1.0 / dpr, 1.0 / dpr)
        # 整盒再内缩 1 物理像素：paintEvent 被裁剪到 widget 矩形，而裁剪边界
        # 带小数（= 原点小数部分）。描边若贴边对齐物理半像素，frac>0 的那条边
        # 会被裁掉 frac（顶边几乎消失）。内缩 1px 后四边中心线都落在裁剪区内
        # 的物理半像素上 → 完整 1px、四边等宽，且与原点小数无关。
        inset = 1.0
        center = QRectF(0.5 - fx + inset, 0.5 - fy + inset,
                        dw - 1.0 - 2.0 * inset, dh - 1.0 - 2.0 * inset)
        radius = max(0.0, self._radius * dpr - 0.5)
        path = QPainterPath()
        path.addRoundedRect(center, radius, radius)
        p.fillPath(path, self._bg)
        p.setPen(QPen(self._focus_border if self._focused else self._border, 1.0))
        p.drawPath(path)
        p.end()
