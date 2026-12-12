# -*- coding: utf-8 -*-
"""热键修复验证脚本（一次性运行，约 15 秒）

验证项：
1. 注册/精确匹配/子集不误触
2. 幽灵修饰键校准（GetAsyncKeyState）
3. 监听线程死亡 -> check_liveness 立即重建
4. 5 分钟看门狗无条件重建
5. 回调异常不再杀死监听线程
6. WTS 会话通知注册 + 锁屏/解锁消息处理 + 解锁后重装钩子
7. stop() 清理看门狗与监听线程

运行: .venv\\Scripts\\python.exe scripts\\test_hotkey_fix.py
"""
import sys
import time
import ctypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer

app = QApplication(sys.argv)

from src.utils.hotkey_manager import HotkeyManager, ExactGlobalHotKeys
from pynput.keyboard import Key, KeyCode

results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('PASS' if cond else 'FAIL'), '-', name, flush=True)


hm = HotkeyManager()
hits = []
hm.hotkey_triggered.connect(lambda: hits.append(1))

# 1. 注册
ok = hm.register_hotkey('Ctrl+O', name='translator_window')
hm.register_hotkey('Ctrl+Shift+P', name='ai_chat')
time.sleep(0.3)
app.processEvents()
check('注册成功且处于监听状态', ok and hm.is_listening)
inner = hm._listener._listener
check('监听线程存活', inner.is_alive())

# 2. 精确匹配触发
hm._listener._on_press(Key.ctrl, False)
hm._listener._on_press(KeyCode.from_char('o'), False)
app.processEvents()
check('Ctrl+O 触发一次', len(hits) == 1)
hm._listener._on_release(KeyCode.from_char('o'), False)
hm._listener._on_release(Key.ctrl, False)

# 3. 子集不误触
hm._listener._on_press(Key.ctrl, False)
hm._listener._on_press(Key.shift, False)
hm._listener._on_press(KeyCode.from_char('o'), False)
app.processEvents()
check('Ctrl+Shift+O 不误触 Ctrl+O', len(hits) == 1)
for k in (KeyCode.from_char('o'), Key.shift, Key.ctrl):
    hm._listener._on_release(k, False)

# 4. 幽灵修饰键校准：模拟漏掉 Ctrl 的 keyup（物理上 Ctrl 并未按下）
#    校准只在静默期（距上次事件 >1s）后执行，先把上次事件时间拨早
ck_ctrl = hm._listener._listener.canonical(Key.ctrl)
hm._listener._pressed.add(ck_ctrl)
hm._listener._last_event_time = time.monotonic() - 5
hm._listener._on_press(KeyCode.from_char('o'), False)
app.processEvents()
check('幽灵 Ctrl 被清除，单按 O 不触发',
      len(hits) == 1 and ck_ctrl not in hm._listener._pressed)
hm._listener._on_release(KeyCode.from_char('o'), False)

# 5. 监听线程死亡 -> check_liveness 立即重建
old_id = inner.ident
inner.stop()
time.sleep(0.5)
check('旧线程已停止（模拟死亡）', not inner.is_alive())
hm.check_liveness()
time.sleep(0.3)
new_inner = hm._listener._listener
check('check_liveness 重建了新线程', new_inner.is_alive() and new_inner.ident != old_id)

# 6. 看门狗无条件重建
old_id = new_inner.ident
hm._on_watchdog()
time.sleep(0.3)
new2 = hm._listener._listener
check('看门狗重建了新线程', new2.is_alive() and new2.ident != old_id)
check('看门狗周期为 5 分钟',
      hm.WATCHDOG_INTERVAL_MS == 300000 and hm._watchdog_timer.interval() == 300000
      and hm._watchdog_timer.isActive())

# 7. 回调异常不杀死监听线程
def boom():
    raise RuntimeError('test callback exception')


eg = ExactGlobalHotKeys({'<ctrl>+u': boom})
eg.start()
time.sleep(0.3)
eg._on_press(Key.ctrl, False)
eg._on_press(KeyCode.from_char('u'), False)
time.sleep(0.3)
check('回调抛异常后监听线程仍存活', eg._listener.is_alive())
eg.stop()

# 8. WTS 会话通知（用未初始化的 MainController 壳测真实方法，不启动整个应用）
import src.main as m
from PyQt6.QtCore import QObject

ctrl = m.MainController.__new__(m.MainController)
QObject.__init__(ctrl)  # 只初始化 QObject C++ 侧，使 singleShot 绑定方法有效
ctrl._session_was_locked = False
ctrl._hotkey_retry_count = 0
ctrl._hotkey_manager = hm
ctrl._setup_session_notification()
check('WTS 会话通知注册成功', ctrl._wts_registered)

from ctypes import wintypes
import PyQt6.sip as sip

msg = wintypes.MSG()
msg.message = 0x02B1  # WM_WTSSESSION_CHANGE
msg.wParam = 0x7      # WTS_SESSION_LOCK
ctrl._session_native_filter.nativeEventFilter(
    b'windows_generic_MSG', sip.voidptr(ctypes.addressof(msg)))
check('锁屏消息置位 locked 标志', ctrl._session_was_locked is True)

msg.wParam = 0x8      # WTS_SESSION_UNLOCK
old_id = hm._listener._listener.ident
ctrl._session_native_filter.nativeEventFilter(
    b'windows_generic_MSG', sip.voidptr(ctypes.addressof(msg)))
check('解锁消息清除 locked 标志', ctrl._session_was_locked is False)

# 等待 2 秒延迟重装完成
done = []
QTimer.singleShot(2800, lambda: done.append(1))
while not done:
    app.processEvents()
    time.sleep(0.05)
check('解锁后钩子已重装（新线程）',
      hm._listener._listener.ident != old_id and hm._listener._listener.is_alive())

ctrl._cleanup_session_notification()
check('WTS 注销与窗口清理完成',
      not ctrl._wts_registered and ctrl._session_msg_window is None
      and ctrl._session_native_filter is None)

# 9. stop 清理
hm.stop()
time.sleep(0.3)
check('stop 停止看门狗并清理监听器',
      not hm._watchdog_timer.isActive() and hm._listener is None)

failed = [n for n, c in results if not c]
print('---')
print(f'TOTAL {len(results)}  FAILED {len(failed)}')
if failed:
    print('失败项:', failed)
sys.exit(1 if failed else 0)