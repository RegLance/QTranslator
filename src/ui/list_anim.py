# -*- coding: utf-8 -*-
"""列表级动画与空状态 helper（历史窗口 / 单词收藏窗口共用）。

- fade_remove_row：删除行时「淡出 + 高度塌陷」，结束后才真正移除条目，
  避免整列表瞬间重排的空洞感。只改 item 的前景色 alpha 与 sizeHint，
  不使用 QGraphicsOpacityEffect（分数 DPI 下滚动内容投影有亚像素伪影）。
- EmptyStateOverlay：列表为空时在视口中央显示提示文案（含搜索无结果变体），
  鼠标事件穿透，不影响列表交互。
"""
from PyQt6.QtCore import QObject, QSize, Qt, QEvent, QEasingCurve
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
from PyQt6.QtGui import QColor, QBrush
from PyQt6.QtWidgets import QLabel

try:
    from .anim_clock import animate_float
except ImportError:
    from src.ui.anim_clock import animate_float


def fade_remove_row(list_widget, row: int, on_done,
                    text_color=None, ms: int = 160):
    """淡出并塌陷指定行，动画结束后 takeItem 并调用 on_done()。

    返回 PreciseAnimDriver（调用方保留引用即可，parent 为列表）。
    行不存在时立即调用 on_done()。
    """
    item = list_widget.item(row)
    if item is None:
        on_done()
        return None

    h0 = list_widget.sizeHintForRow(row)
    if h0 <= 0:
        h0 = item.sizeHint().height() or 24
    w = max(list_widget.viewport().width(), 40)

    list_widget.clearSelection()
    base = QColor(text_color) if text_color else item.foreground().color()
    if not base.isValid():
        base = QColor(128, 128, 128)
    item.setBackground(QBrush(Qt.BrushStyle.NoBrush))

    def apply(p):
        p = max(0.0, min(1.0, float(p)))
        c = QColor(base)
        c.setAlphaF(p)
        item.setForeground(QBrush(c))
        item.setSizeHint(QSize(w, max(1, int(round(h0 * p)))))

    def done():
        try:
            it = list_widget.takeItem(row)
            del it  # takeItem 转移所有权，显式释放
        except RuntimeError:
            pass
        on_done()

    return animate_float(list_widget, 1.0, 0.0, ms, apply,
                         easing=QEasingCurve.Type.InQuad, on_finished=done)


class EmptyStateOverlay(QObject):
    """列表空状态提示（视口中央的穿透式 QLabel）。"""

    def __init__(self, list_widget, theme: dict, title: str, hint: str = ""):
        super().__init__(list_widget)
        self._list = list_widget
        self._title = title
        self._hint = hint
        self._label = QLabel(list_widget.viewport())
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setWordWrap(True)
        self._label.setTextFormat(Qt.TextFormat.RichText)
        self._label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._label.hide()
        self.set_theme(theme)
        list_widget.viewport().installEventFilter(self)

    def set_theme(self, theme: dict):
        self._theme = theme
        self._render_text()

    def set_text(self, title: str, hint: str = ""):
        self._title = title
        self._hint = hint
        self._render_text()

    def _render_text(self):
        muted = self._theme.get('text_muted', '#888888')
        primary = self._theme.get('text_secondary', muted)
        html = (f'<span style="color:{primary}; font-size: {_T.TYPE_TITLE}px;">{self._title}</span>')
        if self._hint:
            html += (f'<br/><span style="color:{muted}; font-size: {_T.TYPE_CAPTION}px;">'
                     f'{self._hint}</span>')
        self._label.setText(html)
        self._reposition()

    def sync(self, count: int):
        """按当前条目数显示/隐藏空状态。"""
        if count == 0:
            self._reposition()
            self._label.show()
            self._label.raise_()
        else:
            self._label.hide()

    def _reposition(self):
        try:
            vp = self._list.viewport()
            self._label.setFixedWidth(max(vp.width() - 48, 80))
            self._label.adjustSize()
            x = max(0, (vp.width() - self._label.width()) // 2)
            y = max(16, (vp.height() - self._label.height()) // 3)
            self._label.move(x, y)
        except RuntimeError:
            pass

    def eventFilter(self, obj, event):
        try:
            if obj is self._list.viewport() and event.type() in (
                    QEvent.Type.Resize, QEvent.Type.Show):
                if self._label.isVisible():
                    self._reposition()
        except RuntimeError:
            pass
        return False