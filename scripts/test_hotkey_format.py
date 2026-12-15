# -*- coding: utf-8 -*-
"""热键格式转换回归：Qt 便携缩写（Ins/Del/PgUp/Print…）必须能落到 pynput 合法键。

起因：实机日志 `无法注册热键 [selection_translate]: 格式转换失败 'Ctrl+Ins'`，
兜底把 Ins 包成 <ins>（pynput 只认 <insert>），重试三次后放弃。
本测试锁死映射表 + 「+」键本体 + Qt toString 全链路。
"""
import os, sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence
from utils.hotkey_manager import _convert_hotkey_format, ExactGlobalHotKeys

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f'  [{detail}]' if detail else ''))


CASES = [
    ('Ctrl+Ins', '<ctrl>+<insert>'),
    ('Ctrl+Insert', '<ctrl>+<insert>'),
    ('Ctrl+Del', '<ctrl>+<delete>'),
    ('Ctrl+Delete', '<ctrl>+<delete>'),
    ('Ctrl+PgUp', '<ctrl>+<page_up>'),
    ('Ctrl+PgDown', '<ctrl>+<page_down>'),
    ('Ctrl+PageUp', '<ctrl>+<page_up>'),
    ('Alt+Print', '<alt>+<print_screen>'),
    ('Ctrl+CapsLock', '<ctrl>+<caps_lock>'),
    ('Ctrl+NumLock', '<ctrl>+<num_lock>'),
    ('Ctrl+ScrollLock', '<ctrl>+<scroll_lock>'),
    ('Pause', '<pause>'),
    ('Ctrl+Menu', '<ctrl>+<menu>'),
    ('Ctrl+Backtab', '<ctrl>+<shift>+<tab>'),
    ('Ctrl+Shift+P', '<ctrl>+<shift>+p'),
    ('Ctrl+O', '<ctrl>+o'),
    ('Alt+F1', '<alt>+<f1>'),
    ('Ctrl+F20', '<ctrl>+<f20>'),
    ('Ctrl+Esc', '<ctrl>+<esc>'),
    ('Ctrl+Space', '<ctrl>+<space>'),
    ('Ctrl++', '<ctrl>++'),
    ('+', '+'),
    ('Ctrl+`', '<ctrl>+`'),
    ('Ctrl+·', '<ctrl>+`'),
]
for src, want in CASES:
    got = _convert_hotkey_format(src)
    check(f'convert {src!r}', got == want, f'got={got}')

for bad in ('Ctrl+', '', 'Ctrl+ +'):
    check(f'reject {bad!r}', _convert_hotkey_format(bad) is None)

# 转换结果必须能真正构造 pynput 组合键（注册前的最后一道校验）
_ok = True
for src, _want in CASES:
    conv = _convert_hotkey_format(src)
    try:
        ExactGlobalHotKeys({conv: lambda: None})
    except Exception as e:
        _ok = False
        print('   construct fail', src, e)
check('all converted combos constructible by pynput', _ok)

# Qt toString 全链路：捕获控件存的就是这些字符串
QT_KEYS = [
    (Qt.Key.Key_Insert, 'Ctrl+Ins'),
    (Qt.Key.Key_Delete, 'Ctrl+Del'),
    (Qt.Key.Key_PageUp, 'Ctrl+PgUp'),
    (Qt.Key.Key_PageDown, 'Ctrl+PgDown'),
    (Qt.Key.Key_Print, 'Ctrl+Print'),
    (Qt.Key.Key_CapsLock, 'Ctrl+CapsLock'),
    (Qt.Key.Key_Pause, 'Ctrl+Pause'),
    (Qt.Key.Key_Menu, 'Ctrl+Menu'),
    (Qt.Key.Key_Backtab, 'Ctrl+Backtab'),
    (Qt.Key.Key_Space, 'Ctrl+Space'),
    (Qt.Key.Key_Escape, 'Ctrl+Esc'),
    (Qt.Key.Key_Home, 'Ctrl+Home'),
    (Qt.Key.Key_End, 'Ctrl+End'),
    (Qt.Key.Key_Up, 'Ctrl+Up'),
    (Qt.Key.Key_F20, 'Ctrl+F20'),
    (Qt.Key.Key_Plus, 'Ctrl++'),
]
for key, expect in QT_KEYS:
    s = QKeySequence(Qt.KeyboardModifier.ControlModifier | key).toString()
    check(f'Qt toString {s!r} converts', s == expect and _convert_hotkey_format(s) is not None,
          f'seq={s}')

# 注册入口校验路径（不真装钩子：替换 _rebuild_listener）
from PyQt6.QtCore import QCoreApplication
_app = QCoreApplication.instance() or QCoreApplication([])
from utils.hotkey_manager import HotkeyManager
_mgr = HotkeyManager()
_mgr._rebuild_listener = lambda reason='': True
check('register_hotkey(Ctrl+Ins) passes validation',
      _mgr.register_hotkey('Ctrl+Ins', lambda: None, 'selection_translate') is True)
check('hotkey stored as Qt string', _mgr.get_hotkey('selection_translate') == 'Ctrl+Ins')
check('register_hotkey rejects malformed',
      _mgr.register_hotkey('Ctrl+', lambda: None, 'bad') is False)
_mgr.stop()

print(f'\n{sum(RESULTS)}/{len(RESULTS)} passed')
print('RESULT:', 'ALL_PASS' if all(RESULTS) else 'FAIL')
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if all(RESULTS) else 1)