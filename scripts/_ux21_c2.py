# -*- coding: utf-8 -*-
"""美化批次 C2：16 空状态 chips / 17 行内重命名 / 21 换主题交叉淡入 / i18n。"""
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

# ---- 16 空状态建议 chips ----
edit(C, """            wl.addWidget(title)
            self._message_layout.addWidget(wrap)
""", """            wl.addWidget(title)
            hint = QLabel(t('试试这些开场：'))
            hint.setObjectName("emptyHint")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wl.addWidget(hint)
            chip_row = QWidget()
            cl = QHBoxLayout(chip_row)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(8)
            cl.addStretch(1)
            for _s in ('帮我润色一段英文邮件', '解释一个英语语法点',
                       '总结一篇文章的要点', '用英文陪我练口语'):
                _b = AnimatedButton(_s)
                _b.setObjectName("emptyChip")
                _b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                _b.clicked.connect(lambda _=False, txt=_s: self._use_suggestion(txt))
                cl.addWidget(_b)
            cl.addStretch(1)
            wl.addWidget(chip_row)
            self._message_layout.addWidget(wrap)
""")
edit(C, """            #emptyTitle {{
                color: {text1}; font-size: {_T.TYPE_DISPLAY}px; font-weight: 700; background: transparent;
            }}
""", """            #emptyTitle {{
                color: {text1}; font-size: {_T.TYPE_DISPLAY}px; font-weight: 700; background: transparent;
            }}
            #emptyHint {{
                color: {text2}; font-size: {_T.TYPE_CAPTION}px; background: transparent;
            }}
            #emptyChip {{
                background-color: {bg2}; color: {text2};
                border: 1px solid {border}; border-radius: {_T.pill(14)}px;
                padding: 6px 14px; font-size: {_T.TYPE_BODY}px;
            }}
            #emptyChip:hover {{ border-color: {accent}; color: {accent}; }}
""")
edit(C, """    def _render_messages(self, streaming_extra: str = "", streaming_reasoning: str = "",
""", """    def _use_suggestion(self, text: str):
        self._input_edit.setPlainText(text)
        self._input_edit.setFocus()

    def _render_messages(self, streaming_extra: str = "", streaming_reasoning: str = "",
""")

# ---- 17 行内重命名 ----
edit(C, """    QToolButton, QInputDialog, QSplitter, QSplitterHandle, QStyle,
""", """    QToolButton, QInputDialog, QSplitter, QSplitterHandle, QStyle, QLineEdit,
""")
edit(C, """class SessionItemDelegate(QStyledItemDelegate):
""", """class _InlineRenameEdit(QLineEdit):
    \"\"\"会话列表行内重命名编辑框：Esc 取消（cancelled 信号）。\"\"\"
    cancelled = pyqtSignal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class SessionItemDelegate(QStyledItemDelegate):
""")
edit(C, """            new_title, ok = QInputDialog.getText(self, t('重命名对话'), t('新名称:'), text=old_title)
            if ok and new_title.strip():
                self._store.rename_session(sid, new_title)
                self._reload_session_list()
""", """            item = next((self._session_list.item(i)
                         for i in range(self._session_list.count())
                         if self._session_list.item(i).data(Qt.ItemDataRole.UserRole) == sid), None)
            if item is None:
                return
            th = get_theme()
            ed = _InlineRenameEdit(old_title)
            ed.setStyleSheet(
                f"QLineEdit {{ background: {th['input_bg']}; color: {th['text_primary']}; "
                f"border: 1px solid {th['accent_color']}; border-radius: {_T.R_SMALL}px; "
                f"padding: 2px 6px; font-size: {_T.TYPE_BODY}px; }}")
            self._renaming = True

            def _commit():
                if not getattr(self, '_renaming', False):
                    return
                self._renaming = False
                txt = ed.text().strip()
                self._session_list.removeItemWidget(item)
                ed.deleteLater()
                if txt and txt != old_title:
                    self._store.rename_session(sid, txt)
                self._reload_session_list()

            def _cancel():
                self._renaming = False
                self._session_list.removeItemWidget(item)
                ed.deleteLater()
                self._reload_session_list()

            ed.cancelled.connect(_cancel)
            ed.editingFinished.connect(_commit)
            self._session_list.setItemWidget(item, ed)
            ed.setFocus()
            ed.selectAll()
""")

# ---- 21 换主题交叉淡入 ----
WRAP = {
    'src/ui/history_window.py': ('    def _apply_theme(self):', '_apply_theme_impl'),
    'src/ui/help_window.py': ('    def _apply_theme(self):', '_apply_theme_impl'),
    'src/ui/translator_window.py': ('    def _apply_theme(self):', '_apply_theme_impl'),
    'src/ui/word_popup.py': ('    def _apply_theme(self):', '_apply_theme_impl'),
    'src/ui/chat_window.py': ('    def _apply_theme(self):', '_apply_theme_impl'),
    'src/ui/vocabulary_window.py': ('    def update_theme(self) -> None:', 'update_theme_impl'),
    'src/ui/reminder_window.py': ('    def _rebuild_content(self):', '_rebuild_content_impl'),
}
for path, (sig, impl) in WRAP.items():
    ret = ' -> None' if '-> None' in sig else ''
    name = sig.split('def ')[1].split('(')[0]
    new = (f"    def {name}(self){ret}:\n"
           "        try:\n"
           "            from .anim_clock import crossfade_repaint\n"
           "        except ImportError:\n"
           "            from src.ui.anim_clock import crossfade_repaint\n"
           f"        crossfade_repaint(self, self.{impl})\n"
           "\n"
           f"    def {impl}(self){ret}:\n")
    edit(path, sig + '\n', new)

# ---- i18n 英文键 ----
edit('src/utils/i18n_en.py', "    '测试连接': 'Test connection',\n",
     "    '测试连接': 'Test connection',\n"
     "    '色卡:': 'Swatches:',\n"
     "    '试试这些开场：': 'Try these openers:',\n"
     "    '帮我润色一段英文邮件': 'Polish an English email for me',\n"
     "    '解释一个英语语法点': 'Explain an English grammar point',\n"
     "    '总结一篇文章的要点': 'Summarize the key points of an article',\n"
     "    '用英文陪我练口语': 'Practice spoken English with me',\n")
print('C2 DONE')