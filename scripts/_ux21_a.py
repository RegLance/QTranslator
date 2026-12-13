# -*- coding: utf-8 -*-
"""美化批次 A（清单 1-4）：按压反馈铺满 / 滚动条淡出补设置 / 复制收藏 morph / 会话删除退场。"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'src' / 'ui'

IMPORT_UI = ("try:\n    from .animated_button import AnimatedButton\n"
             "except ImportError:\n    from src.ui.animated_button import AnimatedButton\n")
IMPORT_MAIN = ("try:\n    from .ui.animated_button import AnimatedButton\n"
               "    from .ui.scroll_fade import attach_scroll_fade\n"
               "except ImportError:\n    from src.ui.animated_button import AnimatedButton\n"
               "    from src.ui.scroll_fade import attach_scroll_fade\n")
IMPORT_HISTORY_EXTRA = ("try:\n    from .icon_flash import flash_icon, make_check_icon\n"
                        "except ImportError:\n    from src.ui.icon_flash import flash_icon, make_check_icon\n")

FILES = {
    'history_window.py': IMPORT_UI + IMPORT_HISTORY_EXTRA,
    'vocabulary_window.py': IMPORT_UI,
    'reminder_window.py': IMPORT_UI,
    'help_window.py': IMPORT_UI,
    'chat_window.py': IMPORT_UI + (
        "try:\n    from .list_anim import fade_remove_row\n"
        "except ImportError:\n    from src.ui.list_anim import fade_remove_row\n"),
    'translator_window.py': IMPORT_UI + (
        "try:\n    from .icon_flash import flash_icon, make_check_icon\n"
        "except ImportError:\n    from src.ui.icon_flash import flash_icon, make_check_icon\n"),
    'toast.py': IMPORT_UI,
    'first_run_language.py': IMPORT_UI,
}


def insert_import(text: str, block: str) -> str:
    if 'animated_button import AnimatedButton' in text and block == IMPORT_UI:
        return text  # 已有（chat 局部导入不算模块级，但重复导入无害；仍插模块级）
    lines = text.split('\n')
    first_def = next(i for i, l in enumerate(lines)
                     if l.startswith('class ') or l.startswith('def '))
    last_imp = max(i for i in range(first_def)
                   if lines[i].startswith('from ') or lines[i].startswith('import '))
    lines.insert(last_imp + 1, block.rstrip('\n'))
    return '\n'.join(lines)


for name, block in FILES.items():
    p = UI / name
    t = p.read_text(encoding='utf-8')
    t2, n = re.subn(r'(?<![A-Za-z_.])QPushButton\(', 'AnimatedButton(', t)
    assert n > 0, name
    if '\nfrom .animated_button import AnimatedButton' not in t2:
        t2 = insert_import(t2, block)
    p.write_text(t2, encoding='utf-8')
    print(f'OK {name}: {n} buttons -> AnimatedButton')

# main.py：按钮转换 + 分页/黑名单滚动条淡出
p = ROOT / 'src' / 'main.py'
t = p.read_text(encoding='utf-8')
t, n = re.subn(r'(?<![A-Za-z_.])QPushButton\(', 'AnimatedButton(', t)
print('main buttons:', n)
if 'animated_button import AnimatedButton' not in t:
    t = insert_import(t, IMPORT_MAIN)
anchor = '            self._category_pages.append(_page)\n'
assert t.count(anchor) == 1
t = t.replace(anchor, anchor + '            attach_scroll_fade(_page)\n')
for nm in ('_blacklist_active_scroll', '_blacklist_inactive_scroll'):
    a = f'        self.{nm} = QScrollArea()\n'
    assert t.count(a) == 1, nm
    t = t.replace(a, a + f'        attach_scroll_fade(self.{nm})\n')
p.write_text(t, encoding='utf-8')
print('OK main scroll fade attached')

# 历史复制 ✓ morph
p = UI / 'history_window.py'
t = p.read_text(encoding='utf-8')
for btn, msg in (('_copy_original_btn', '原文已复制到剪贴板'),
                 ('_copy_btn', '译文已复制到剪贴板')):
    a = f"            self._status_label.setText(t('{msg}'))\n"
    assert t.count(a) == 1, msg
    t = t.replace(a, a + (
        f"            flash_icon(self.{btn}, make_check_icon(get_theme()['accent_color']))\n"))
p.write_text(t, encoding='utf-8')
print('OK history copy flash')

# 翻译窗收藏 ✓ morph（成功收藏分支，pulse 之外加图标确认）
p = UI / 'translator_window.py'
t = p.read_text(encoding='utf-8')
a = "                self._show_toast(t('已收藏到单词本'))\n"
assert t.count(a) == 1
t = t.replace(a, a + (
    "                flash_icon(self._collect_output_btn,\n"
    "                           make_check_icon(get_theme(self._theme_style)['accent_color']))\n"))
p.write_text(t, encoding='utf-8')
print('OK translator collect flash')

# chat 会话删除退场动画
p = UI / 'chat_window.py'
t = p.read_text(encoding='utf-8')
old = """    def _delete_session(self, sid):
        if not sid:
            return
        self._store.delete_session(sid)
        if sid == self._current_session_id:
            self._current_session_id = None
        self._reload_session_list()
        self._ensure_session()
"""
new = """    def _delete_session(self, sid):
        if not sid:
            return

        def finish():
            self._store.delete_session(sid)
            if sid == self._current_session_id:
                self._current_session_id = None
            self._reload_session_list()
            self._ensure_session()

        row = next((i for i in range(self._session_list.count())
                    if self._session_list.item(i).data(Qt.ItemDataRole.UserRole) == sid),
                   None)
        if row is None or not self._session_list.isVisible():
            finish()
            return
        fade_remove_row(self._session_list, row, finish,
                        text_color=get_theme()['text_primary'])
"""
assert t.count(old) == 1
t = t.replace(old, new)
p.write_text(t, encoding='utf-8')
print('OK chat session delete fade')
print('BATCH A DONE')