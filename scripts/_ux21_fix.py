# -*- coding: utf-8 -*-
"""美化 21 项补漏（对照 memory 二十六节原清单）：
6 助手气泡几何入场 / 19 色块 ring+✓ / 20 选中行左 accent 条 / 21 标题栏按钮统一。"""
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


C = 'src/ui/chat_window.py'

# ---- 6 助手流式气泡首次出现时几何入场（与用户消息同款高度生长，不用 opacity）----
edit(C, """            self._message_layout.addWidget(row)
            self._stream_row = row
""", """            self._message_layout.addWidget(row)
            self._stream_row = row
            # 清单 6：助手气泡首次出现做一次性几何入场（高度生长，不用 opacity）
            if not getattr(self, '_had_stream_row', False):
                try:
                    from .busy import grow_in
                except ImportError:
                    from src.ui.busy import grow_in
                grow_in(row)
""")
edit(C, """        self._message_layout.addStretch()
        if stick:
            QTimer.singleShot(0, self._scroll_to_bottom)
""", """        self._had_stream_row = bool(streaming_extra or streaming_reasoning)
        self._message_layout.addStretch()
        if stick:
            QTimer.singleShot(0, self._scroll_to_bottom)
""")

# ---- 20 历史/收藏选中行左侧 2px 对比色条（与 chat 会话选中条同一几何语言）----
LA = 'src/ui/list_anim.py'
edit(LA, "from PyQt6.QtCore import QObject, QSize, Qt, QEvent, QEasingCurve\n",
     "from PyQt6.QtCore import QObject, QSize, Qt, QEvent, QEasingCurve, QRect\n")
edit(LA, """        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
""", """        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        # 清单 20：选中行左侧 2px 竖条（与 chat 会话选中条统一）
        if bool(option.state & QStyle.StateFlag.State_Selected):
            painter.fillRect(QRect(option.rect.left(), option.rect.top() + 2,
                                   2, option.rect.height() - 4),
                             QColor(contrast_text_on(th['accent_color'])))
""", count=2)

# ---- 19 自定义 accent/bg 色块：2px 外圈 ring + 内部 ✓（按亮度自动黑白）----
edit('src/main.py', """    def _update_color_btn_style(self, btn, hex_color):
        \"\"\"更新颜色按钮的背景色显示\"\"\"
        btn.setStyleSheet(f\"\"\"
            QPushButton {{
                background-color: {hex_color};
                border: 1px solid {self._theme.get('border_color', '#3d3d3d')};
                border-radius: {_T.R_CTRL}px;
            }}
            QPushButton:hover {{
                border-color: {self._theme.get('accent_color', '#007AFF')};
                border-width: 2px;
            }}
        \"\"\")
""", """    def _update_color_btn_style(self, btn, hex_color):
        \"\"\"色块选中标识（清单 19）：2px 外圈 ring + 内部 ✓，✓ 按亮度自动黑白。\"\"\"
        from PyQt6.QtGui import QColor
        try:
            from .ui.icon_flash import make_check_icon
        except ImportError:
            from src.ui.icon_flash import make_check_icon
        c = QColor(hex_color)
        lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255.0
        fg = '#ffffff' if lum < 0.55 else '#000000'
        btn.setIcon(make_check_icon(fg))
        btn.setIconSize(QSize(14, 14))
        btn.setStyleSheet(f\"\"\"
            QPushButton {{
                background-color: {hex_color};
                border: 2px solid {self._theme.get('accent_color', '#007AFF')};
                border-radius: {_T.R_CTRL}px;
            }}
            QPushButton:hover {{
                border-color: {fg};
            }}
        \"\"\")
""")

# ---- 21 标题栏按钮统一：新模块 + 各窗接线 ----
TB = ROOT / 'src' / 'ui' / 'titlebar.py'
TB.write_text('''# -*- coding: utf-8 -*-
"""标题栏按钮统一（清单 21）：28×28 命中区 + hover 圆角底 + 关闭键 hover 红底白×。

各窗（翻译/历史/收藏/帮助/chat/提醒）原先各自写 22×22 QSS，观感不一；
统一由本模块按 objectName 识别标题栏按钮并套同一套样式，主题切换时重套。
"""
from PyQt6.QtWidgets import QPushButton

try:
    from ..utils import theme as _T
    from ..utils.theme import get_theme
except ImportError:
    from src.utils import theme as _T
    from src.utils.theme import get_theme

TITLE_BTN_SIDE = 28
_CLOSE_NAMES = {'closeBtn', 'chatCloseBtn'}
_NORMAL_NAMES = {'minimizeBtn', 'maximizeBtn', 'chatMinimizeBtn', 'chatMaximizeBtn',
                 'aiBtn', 'helpBtn', 'settingsBtn', 'updateBtn'}


def style_title_button(btn, theme, close=False):
    """28×28 命中区、hover 圆角底；关闭键 hover 红底白×。"""
    btn.setFixedSize(TITLE_BTN_SIDE, TITLE_BTN_SIDE)
    hover_bg = theme.get('bg_secondary', theme.get('button_bg', '#3a3a3a'))
    if close:
        hover = ("QPushButton:hover { background-color: #E81123; color: #ffffff; }\\n"
                 "QPushButton:pressed { background-color: #C50F1F; color: #ffffff; }")
    else:
        hover = (f"QPushButton:hover {{ background-color: {hover_bg}; "
                 f"color: {theme['text_primary']}; }}\\n"
                 f"QPushButton:pressed {{ background-color: "
                 f"{theme.get('button_bg', hover_bg)}; color: {theme['text_primary']}; }}")
    btn.setStyleSheet(f"""
        QPushButton {{
            background-color: transparent;
            color: {theme['text_muted']};
            border: none;
            border-radius: {_T.R_SMALL}px;
            font-size: {_T.TYPE_BODY}px;
            font-weight: bold;
        }}
        {hover}
        QPushButton:focus {{ border: none; outline: none; }}
    """)


def unify_title_buttons(root, theme=None):
    """按 objectName 找出标题栏按钮并套统一样式（窗口销毁后静默跳过）。"""
    try:
        th = theme if theme is not None else get_theme()
        for btn in root.findChildren(QPushButton):
            name = btn.objectName()
            if name in _CLOSE_NAMES:
                style_title_button(btn, th, close=True)
            elif name in _NORMAL_NAMES:
                style_title_button(btn, th, close=False)
    except RuntimeError:
        pass
''', encoding='utf-8')
print('OK new src/ui/titlebar.py')

SCHED = """        try:
            from .titlebar import unify_title_buttons as _utb
        except ImportError:
            from src.ui.titlebar import unify_title_buttons as _utb
        QTimer.singleShot(0, lambda w=self: _utb(w, get_theme()))
"""
IMPL_ANCHORS = {
    'src/ui/chat_window.py': '    def _apply_theme_impl(self):\n',
    'src/ui/help_window.py': '    def _apply_theme_impl(self):\n',
    'src/ui/history_window.py': '    def _apply_theme_impl(self):\n',
    'src/ui/translator_window.py': '    def _apply_theme_impl(self):\n',
    'src/ui/vocabulary_window.py': '    def update_theme_impl(self) -> None:\n',
    'src/ui/reminder_window.py': '    def _on_theme_changed(self):\n',
}
for path, anchor in IMPL_ANCHORS.items():
    edit(path, anchor, anchor + SCHED)

# 创建处也排一次（覆盖首帧，不等主题切换）；vocab/reminder 补 objectName
CREATE_ANCHOR = '        self._close_btn.setFixedSize(22, 22)\n'
for path in ('src/ui/chat_window.py', 'src/ui/help_window.py',
             'src/ui/history_window.py', 'src/ui/translator_window.py',
             'src/ui/vocabulary_window.py', 'src/ui/reminder_window.py'):
    edit(path, CREATE_ANCHOR, CREATE_ANCHOR + SCHED)
for path in ('src/ui/vocabulary_window.py', 'src/ui/reminder_window.py'):
    edit(path, '        self._close_btn = AnimatedButton("×")\n',
         '        self._close_btn = AnimatedButton("×")\n'
         '        self._close_btn.setObjectName("closeBtn")\n')
print('FIX BATCH DONE')