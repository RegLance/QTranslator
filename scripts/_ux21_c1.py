# -*- coding: utf-8 -*-
"""美化批次 C（清单 16-21）：空状态 chips / 行内重命名 / 分组卡片化 / 主题色卡 /
列表二级信息 / 换主题交叉淡入。"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]


def edit(path, old, new, count=1):
    p = ROOT / path
    t = p.read_text(encoding='utf-8')
    assert t.count(old) == count, (path, old[:70], t.count(old))
    p.write_text(t.replace(old, new), encoding='utf-8')
    print('OK', path, old[:44].replace('\n', ' '))


def append(path, text):
    p = ROOT / path
    t = p.read_text(encoding='utf-8')
    p.write_text(t + text, encoding='utf-8')
    print('APPEND', path)


# ---- 共用：交叉淡入重绘 + 两种列表委托 ----
append('src/ui/anim_clock.py', '''

def crossfade_repaint(widget, apply_fn, ms=160):
    """换主题等整窗重样式：抓旧帧→应用新样式→旧帧覆盖层淡出（交叉淡入）。

    覆盖层是静态 pixmap 的顶层子 QLabel，不挂在滚动内容上，
    分数 DPI 下无亚像素伪影；窗口不可见时直接应用不做动画。
    """
    if not widget.isVisible():
        apply_fn()
        return
    from PyQt6.QtWidgets import QLabel, QGraphicsOpacityEffect
    old = widget.grab()
    apply_fn()
    ov = QLabel(widget)
    ov.setPixmap(old)
    ov.setScaledContents(True)
    ov.setGeometry(widget.rect())
    ov.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    ov.show()
    ov.raise_()
    eff = QGraphicsOpacityEffect(ov)
    ov.setGraphicsEffect(eff)
    animate_float(ov, 1.0, 0.0, ms, eff.setOpacity,
                  on_finished=ov.deleteLater)
''')

append('src/ui/list_anim.py', '''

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
        text = option.text
        option.text = ''
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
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
        text = option.text
        option.text = ''
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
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
        sec = self._secondary(index.data(Qt.ItemDataRole.UserRole) or text) or ''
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
''')
# list_anim 需要 QStyledItemDelegate / QApplication / QSize 导入
edit('src/ui/list_anim.py',
     "from PyQt6.QtWidgets import QLabel\n",
     "from PyQt6.QtWidgets import QLabel, QStyledItemDelegate, QApplication\n")

# ---- 20 历史/词汇列表二级信息 ----
edit('src/ui/history_window.py', """        self._history_list = QListWidget()
""", """        self._history_list = QListWidget()
        try:
            from .list_anim import MetaRowDelegate
        except ImportError:
            from src.ui.list_anim import MetaRowDelegate
        self._history_list.setItemDelegate(MetaRowDelegate(self._history_list))
""")
edit('src/ui/vocabulary_window.py', """        self._list = QListWidget()
""", """        self._list = QListWidget()
        try:
            from .list_anim import TwoLineRowDelegate
        except ImportError:
            from src.ui.list_anim import TwoLineRowDelegate

        def _trans_of(word):
            it = self._vocabulary.get_item(word)
            return getattr(it, 'translation', '') or '' if it is not None else ''

        self._list.setItemDelegate(TwoLineRowDelegate(self._list, secondary=_trans_of))
""")

# ---- 18 设置分组卡片化 ----
edit('src/main.py', """            QGroupBox {{
                color: {t['group_title']};
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                border: 1px solid {t['border_color']};
                border-radius: {_T.R_CTRL}px;
                margin-top: 12px;
                padding-top: 8px;
                background-color: transparent;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }}
""", """            QGroupBox {{
                color: {t['group_title']};
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                border: 1px solid {t['border_color']};
                border-radius: {_T.R_CONTAINER}px;
                margin-top: 14px;
                padding: 10px 8px 8px 8px;
                background-color: {t['bg_secondary']};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                background-color: {t['bg_secondary']};
                border-radius: {_T.R_SMALL}px;
            }}
""")

# ---- 19 主题色卡 ----
edit('src/main.py', """        self._popup_style_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
""", """        self._popup_style_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        # 主题色卡：8 个圆点直接点选（与下拉联动）
        from PyQt6.QtWidgets import QHBoxLayout as _QHL
        self._swatch_row = QWidget()
        _sl = _QHL(self._swatch_row)
        _sl.setContentsMargins(0, 0, 0, 0)
        _sl.setSpacing(8)
        self._swatches = {}
        try:
            from .utils.theme import THEME_DISPLAY_NAMES, THEMES
        except ImportError:
            from src.utils.theme import THEME_DISPLAY_NAMES, THEMES
        for _key, _name in THEME_DISPLAY_NAMES.items():
            if _key == 'custom':
                continue
            _b = AnimatedButton()
            _b.setFixedSize(22, 22)
            _b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            _b.setToolTip(t(_name))
            _th = THEMES.get(_key, {})
            _b.setStyleSheet(
                f"QPushButton {{ background-color: {_th.get('bg_color', '#333')}; "
                f"border: 2px solid {_th.get('accent_color', '#888')}; "
                f"border-radius: {_T.pill(11)}px; }}")
            _b.clicked.connect(lambda _=False, k=_key: self._pick_theme_swatch(k))
            _sl.addWidget(_b)
            self._swatches[_key] = _b
        _sl.addStretch(1)
        theme_layout.addRow(QLabel(t('色卡:')), self._swatch_row)
        self._sync_swatches()
""")
edit('src/main.py', """    def _on_theme_combo_changed(self, index):
""", """    def _pick_theme_swatch(self, key):
        if key in self._theme_keys:
            self._popup_style_combo.setCurrentIndex(self._theme_keys.index(key))
        self._sync_swatches()

    def _sync_swatches(self):
        idx = self._popup_style_combo.currentIndex()
        cur = self._theme_keys[idx] if 0 <= idx < len(self._theme_keys) else None
        for k, b in getattr(self, '_swatches', {}).items():
            th = get_theme(k)
            if k == cur:
                b.setStyleSheet(
                    f"QPushButton {{ background-color: {th['bg_color']}; "
                    f"border: 3px solid {th['text_primary']}; "
                    f"border-radius: {_T.pill(11)}px; }}")
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background-color: {th['bg_color']}; "
                    f"border: 2px solid {th['accent_color']}; "
                    f"border-radius: {_T.pill(11)}px; }}")

    def _on_theme_combo_changed(self, index):
        # 主题下拉框选项变更时，控制自定义颜色选择器的可见性
        self._update_custom_color_visibility()
        self._sync_swatches()
""")
print('C part1 done')