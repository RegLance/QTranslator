# -*- coding: utf-8 -*-
"""列表级动画与空状态 helper（历史窗口 / 单词收藏窗口共用）。

- fade_remove_row：删除行时「淡出 + 高度塌陷」，结束后才真正移除条目，
  避免整列表瞬间重排的空洞感。只改 item 的前景色 alpha 与 sizeHint，
  不使用 QGraphicsOpacityEffect（分数 DPI 下滚动内容投影有亚像素伪影）。
- EmptyStateOverlay：列表为空时在视口中央显示提示文案（含搜索无结果变体），
  鼠标事件穿透，不影响列表交互。
"""
from PyQt6.QtCore import QObject, QSize, Qt, QEvent, QEasingCurve, QRect
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
from PyQt6.QtGui import QColor, QBrush
from PyQt6.QtWidgets import QLabel, QStyledItemDelegate, QApplication

try:
    from .anim_clock import animate_float
except ImportError:
    from src.ui.anim_clock import animate_float


def fade_remove_row(list_widget, row: int, on_done,
                    text_color=None, ms: int = 160, collapse: bool = True):
    """淡出并（可选）塌陷指定行，动画结束后 takeItem 并调用 on_done()。

    collapse=False 时只淡出文字、保持高度不变，结束才一次性移除，
    避免行高逐渐收缩带来的「缩一下」观感（会话删除用）。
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
        if collapse:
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

def _one_line(s: str) -> str:
    """换行/连续空白折成单空格：单行行高的 delegate 里多行文本会溢出
    行矩形被拦腰截断（实机报收藏列表译文含音标换行→残行）。"""
    return ' '.join((s or '').split())


class MetaRowDelegate(QStyledItemDelegate):
    """单行双色：前缀元信息（[时间]）小字号+更淡，正文正常字号。

    选中行两色都换对比色，保证可读。不改变行高与文本内容。
    """

    def __init__(self, parent=None, sep='] '):
        super().__init__(parent)
        self._sep = sep

    def paint(self, painter, option, index):
        from PyQt6.QtWidgets import QStyle
        from PyQt6.QtGui import QFont, QColor
        from ..utils.theme import get_theme, contrast_text_on
        th = get_theme()
        self.initStyleOption(option, index)
        text = _one_line(option.text)
        option.text = ''
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        # 清单 20：选中行左侧 2px 竖条（与 chat 会话选中条统一）
        if bool(option.state & QStyle.StateFlag.State_Selected):
            painter.fillRect(QRect(option.rect.left(), option.rect.top() + 2,
                                   2, option.rect.height() - 4),
                             QColor(contrast_text_on(th['accent_color'])))
        rect = option.rect.adjusted(8, 0, -8, 0)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            main_c = QColor(contrast_text_on(th['accent_color']))
            meta_c = QColor(main_c)
            meta_c.setAlphaF(0.75)
        else:
            main_c = QColor(th['text_primary'])
            meta_c = QColor(th['text_muted'])
        painter.save()
        painter.setPen(main_c)
        f = QFont(option.font)
        f.setPixelSize(_T.TYPE_BODY)
        painter.setFont(f)
        fm = painter.fontMetrics()
        if self._sep in text:
            meta, _, body = text.partition(self._sep)
            meta += self._sep.strip()
            mf = QFont(f)
            mf.setPixelSize(_T.TYPE_CAPTION)
            painter.setFont(mf)
            painter.setPen(meta_c)
            mw = painter.fontMetrics().horizontalAdvance(meta)
            painter.drawText(rect.left(), rect.top(), mw, rect.height(),
                             Qt.AlignmentFlag.AlignVCenter, meta)
            painter.setFont(f)
            painter.setPen(main_c)
            painter.drawText(rect.left() + mw + 6, rect.top(),
                             rect.width() - mw - 6, rect.height(),
                             Qt.AlignmentFlag.AlignVCenter,
                             fm.elidedText(body, Qt.TextElideMode.ElideRight,
                                           rect.width() - mw - 6))
        else:
            painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter,
                             fm.elidedText(text, Qt.TextElideMode.ElideRight, rect.width()))
        painter.restore()


class TwoLineRowDelegate(QStyledItemDelegate):
    """两行条目：主词正常字号，二级信息（译文）小字号+更淡。"""

    def __init__(self, parent=None, secondary=None):
        super().__init__(parent)
        self._secondary = secondary or (lambda key: '')

    def sizeHint(self, option, index):
        from PyQt6.QtGui import QFontMetrics, QFont
        f = QFont(option.font)
        f.setPixelSize(_T.TYPE_BODY)
        c = QFont(option.font)
        c.setPixelSize(_T.TYPE_CAPTION)
        return QSize(option.rect.width() or 100,
                     QFontMetrics(f).height() + QFontMetrics(c).height() + 12)

    def paint(self, painter, option, index):
        from PyQt6.QtWidgets import QStyle
        from PyQt6.QtGui import QFont, QColor
        from ..utils.theme import get_theme, contrast_text_on
        th = get_theme()
        self.initStyleOption(option, index)
        text = _one_line(option.text)
        option.text = ''
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        # 清单 20：选中行左侧 2px 竖条（与 chat 会话选中条统一）
        if bool(option.state & QStyle.StateFlag.State_Selected):
            painter.fillRect(QRect(option.rect.left(), option.rect.top() + 2,
                                   2, option.rect.height() - 4),
                             QColor(contrast_text_on(th['accent_color'])))
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        main_c = QColor(contrast_text_on(th['accent_color'])) if selected else QColor(th['text_primary'])
        sub_c = QColor(main_c) if selected else QColor(th['text_muted'])
        if selected:
            sub_c.setAlphaF(0.8)
        rect = option.rect.adjusted(8, 4, -8, -4)
        painter.save()
        f = QFont(option.font)
        f.setPixelSize(_T.TYPE_BODY)
        painter.setFont(f)
        painter.setPen(main_c)
        fm = painter.fontMetrics()
        painter.drawText(rect.left(), rect.top(), rect.width(), fm.height(),
                         Qt.AlignmentFlag.AlignVCenter,
                         fm.elidedText(text, Qt.TextElideMode.ElideRight, rect.width()))
        sec = _one_line(self._secondary(index.data(Qt.ItemDataRole.UserRole) or text) or '')
        if sec:
            c = QFont(option.font)
            c.setPixelSize(_T.TYPE_CAPTION)
            painter.setFont(c)
            painter.setPen(sub_c)
            cm = painter.fontMetrics()
            painter.drawText(rect.left(), rect.top() + fm.height() + 2,
                             rect.width(), cm.height(),
                             Qt.AlignmentFlag.AlignVCenter,
                             cm.elidedText(sec, Qt.TextElideMode.ElideRight, rect.width()))
        painter.restore()
