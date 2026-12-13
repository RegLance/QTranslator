# -*- coding: utf-8 -*-
"""按用户要求回退清单 21（标题栏按钮统一）：help_window 无 QTimer 导入致 NameError 崩溃，
用户决定全改回原样。移除六窗接线 + objectName 补充 + titlebar.py 移入 _trash。"""
import sys
import shutil
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]

SCHED = """        try:
            from .titlebar import unify_title_buttons as _utb
        except ImportError:
            from src.ui.titlebar import unify_title_buttons as _utb
        QTimer.singleShot(0, lambda w=self: _utb(w, get_theme()))
"""
FILES = ('src/ui/chat_window.py', 'src/ui/help_window.py',
         'src/ui/history_window.py', 'src/ui/translator_window.py',
         'src/ui/vocabulary_window.py', 'src/ui/reminder_window.py')
for path in FILES:
    p = ROOT / path
    t = p.read_text(encoding='utf-8')
    n = t.count(SCHED)
    assert n == 2, (path, n)
    p.write_text(t.replace(SCHED, ''), encoding='utf-8')
    print('OK revert sched x2', path)

for path in ('src/ui/vocabulary_window.py', 'src/ui/reminder_window.py'):
    p = ROOT / path
    t = p.read_text(encoding='utf-8')
    old = ('        self._close_btn = AnimatedButton("×")\n'
           '        self._close_btn.setObjectName("closeBtn")\n')
    assert t.count(old) == 1, path
    p.write_text(t.replace(old, '        self._close_btn = AnimatedButton("×")\n'),
                 encoding='utf-8')
    print('OK revert objectName', path)

src = ROOT / 'src' / 'ui' / 'titlebar.py'
dst = ROOT / 'scripts' / '_trash' / 'titlebar.py'
dst.parent.mkdir(exist_ok=True)
shutil.move(str(src), str(dst))
print('OK titlebar.py -> scripts/_trash/')

# 回归锁 M4 随功能回退删除
p = ROOT / 'scripts' / 'test_ux_batch.py'
t = p.read_text(encoding='utf-8')
old = '''check("M4 title buttons unified 28px + close hover red",
      cw._close_btn.width() == 28 and cw._minimize_btn.width() == 28
      and "#E81123" in cw._close_btn.styleSheet(),
      f"close={cw._close_btn.width()} min={cw._minimize_btn.width()}")
'''
assert t.count(old) == 1
p.write_text(t.replace(old, ''), encoding='utf-8')
print('OK drop M4 lock')
print('REVERT DONE')