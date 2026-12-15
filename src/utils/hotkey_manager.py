"""全局热键管理模块 - 用于注册和管理全局快捷键

使用 pynput.keyboard.Listener 与精确组合匹配（ExactGlobalHotKeys）实现全局热键监听。
相比 pynput 自带的 GlobalHotKeys，可避免「Ctrl+Shift+T」误触发「Ctrl+T」这类子集误触。
相比 keyboard 库，pynput 提供干净的 stop/start 生命周期，
锁屏恢复时只需重建 listener，无需 hack 内部状态。

支持多个热键注册：
- 翻译窗口热键
- 写作热键
- 选中内容翻译热键（Excel/PPT 等场景）
"""
import sys
import time
import ctypes
import ctypes.wintypes
import threading
from typing import Optional, Callable, Dict
from PyQt6.QtCore import (QObject, pyqtSignal, pyqtSlot, Qt, QMetaObject, QTimer,
                          QAbstractNativeEventFilter)
from PyQt6.QtWidgets import QApplication, QWidget

try:
    from ..utils.logger import log_info, log_error, log_debug, log_warning
except ImportError:
    from src.utils.logger import log_info, log_error, log_debug, log_warning


# Qt 格式 -> pynput 格式的修饰键/特殊键映射
# 注意 Qt 的 QKeySequence.toString() 用便携缩写（Ins/Del/PgUp/PgDown/Print…），
# 而 pynput 只认 <insert>/<delete>/<page_up>/<page_down>/<print_screen> 等全名，
# 两套名字都要登记，否则缩写会走兜底被包成 <ins> 这类非法键导致注册失败。
_KEY_MAP = {
    'ctrl': '<ctrl>',
    'control': '<ctrl>',
    'shift': '<shift>',
    'alt': '<alt>',
    'altgr': '<alt_gr>',
    'mode_switch': '<alt_gr>',
    'meta': '<cmd>',
    'win': '<cmd>',
    'super': '<cmd>',
    'space': '<space>',
    'tab': '<tab>',
    'backtab': '<shift>+<tab>',
    'enter': '<enter>',
    'return': '<enter>',
    'backspace': '<backspace>',
    'delete': '<delete>',
    'del': '<delete>',
    'escape': '<esc>',
    'esc': '<esc>',
    'home': '<home>',
    'end': '<end>',
    'insert': '<insert>',
    'ins': '<insert>',
    'pageup': '<page_up>',
    'pgup': '<page_up>',
    'pagedown': '<page_down>',
    'pgdown': '<page_down>',
    'up': '<up>',
    'down': '<down>',
    'left': '<left>',
    'right': '<right>',
    'capslock': '<caps_lock>',
    'numlock': '<num_lock>',
    'scrolllock': '<scroll_lock>',
    'print': '<print_screen>',
    'printscreen': '<print_screen>',
    'sysreq': '<print_screen>',
    'pause': '<pause>',
    'menu': '<menu>',
}

# 反引号键（Esc 下方、Tab 上方；中文键盘常标为 · 或 `）
_GRAVE_KEY_ALIASES = frozenset({'`', '·', '~', '、', '｀', 'grave', 'backquote', 'backtick'})
for _i in range(1, 25):
    _KEY_MAP[f'f{_i}'] = f'<f{_i}>'


def _convert_hotkey_format(hotkey: str) -> Optional[str]:
    """将 Qt 格式的热键字符串转换为 pynput 格式

    Qt 格式: "Ctrl+O", "Ctrl+Shift+A", "Alt+F1"
    pynput 格式: "<ctrl>+o", "<ctrl>+<shift>+a", "<alt>+<f1>"

    Returns:
        转换后的 pynput 格式字符串，转换失败返回 None
    """
    try:
        # 「+」键本身：Qt 写作 "Ctrl++" / "+"，直接 split('+') 会把它拆没，
        # 这里显式把末尾的加号还原成按键本体。
        if hotkey == '+':
            parts = ['+']
        elif hotkey.endswith('++'):
            parts = hotkey[:-2].split('+') + ['+']
        else:
            parts = hotkey.split('+')
        converted = []
        for part in parts:
            part_stripped = part.strip()
            part_lower = part_stripped.lower()

            if not part_stripped:
                log_error(f"热键格式转换失败: '{hotkey}' -> 空按键段")
                return None
            if part_lower in _KEY_MAP:
                converted.append(_KEY_MAP[part_lower])
            elif part_lower in _GRAVE_KEY_ALIASES or part_stripped in _GRAVE_KEY_ALIASES:
                converted.append('`')
            elif len(part_stripped) == 1:
                # 单个字符键（字母、数字、符号）
                converted.append(part_stripped.lower())
            else:
                # 尝试作为 pynput 特殊键名
                converted.append(f'<{part_lower}>')

        result = '+'.join(converted)

        # 用 HotKey.parse 验证格式是否合法
        from pynput.keyboard import HotKey
        HotKey.parse(result)

        return result
    except Exception as e:
        log_error(f"热键格式转换失败: '{hotkey}' -> {e}")
        return None


class ExactGlobalHotKeys:
    """与 pynput.GlobalHotKeys 相同接口，但组合键必须完全一致才触发。

    标准 GlobalHotKeys 在判断 Ctrl+O 时只检查 Ctrl 与 O 是否按下，会忽略仍按着的 Shift，
    因此按 Ctrl+Shift+O 时会同时满足 Ctrl+O 与 Ctrl+Shift+O。本类用「当前按下键集合」与
    注册组合做全集合相等比较，避免多修饰键误触。
    """

    # Windows 修饰键虚拟键码（canonical 归一化后的 Key -> 用于查询物理状态的 VK）
    # VK_CONTROL/VK_SHIFT/VK_MENU 会同时反映左右两侧按键的状态
    _MODIFIER_VKS = None  # 延迟初始化（依赖 pynput.keyboard.Key）

    def __init__(self, hotkeys: Dict[str, Callable], *args, **kwargs):
        from pynput.keyboard import HotKey, Listener, Key

        self._pressed = set()
        self._combos = []
        self._last_event_time = 0.0  # 最近一次按键事件时间（monotonic）
        if ExactGlobalHotKeys._MODIFIER_VKS is None:
            ExactGlobalHotKeys._MODIFIER_VKS = {
                Key.ctrl: (0x11,),        # VK_CONTROL
                Key.shift: (0x10,),       # VK_SHIFT
                Key.alt: (0x12,),         # VK_MENU
                Key.alt_gr: (0xA5,),      # VK_RMENU
                Key.cmd: (0x5B, 0x5C),    # VK_LWIN / VK_RWIN
            }
        self._listener = Listener(
            on_press=self._on_press,
            on_release=self._on_release,
            *args,
            **kwargs,
        )
        for key_str, callback in hotkeys.items():
            parsed = HotKey.parse(key_str)
            self._combos.append(
                (
                    frozenset(self._listener.canonical(k) for k in parsed),
                    callback,
                )
            )

    def start(self):
        self._listener.start()

    def stop(self):
        try:
            self._listener.stop()
        except Exception:
            pass
        # 等待监听线程退出，确保旧钩子已卸载（重建时避免新旧钩子短暂重叠）。
        # join 会把线程内被吞掉的异常重新抛出，这里捕获忽略（由看门狗负责记录）。
        try:
            self._listener.join(timeout=1.0)
        except Exception:
            pass
        self._pressed.clear()

    def _resync_modifiers(self):
        """用 GetAsyncKeyState 校准修饰键的物理状态。

        钩子被系统短暂卸载、锁屏/UAC 安全桌面切换等场景可能漏掉修饰键的 keyup，
        导致 _pressed 中残留"幽灵修饰键"，之后所有组合都永远匹配不上。
        这里把物理上已松开的修饰键从集合中清除（只删不加，安全）。

        仅在距上次按键事件超过 1 秒（静默期）后才校准：
        幽灵修饰键都是长期残留，静默期后的首次按键必然能清掉；
        而连续快速按键时事件处理可能滞后于物理状态，此时校准会误删
        正在按下的修饰键，故跳过。
        """
        if sys.platform != 'win32' or not self._pressed:
            return
        import time as _time
        now = _time.monotonic()
        if now - self._last_event_time < 1.0:
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            for mod_key, vks in self._MODIFIER_VKS.items():
                ck = self._listener.canonical(mod_key)
                if ck in self._pressed:
                    if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in vks):
                        self._pressed.discard(ck)
        except Exception:
            pass

    def _on_press(self, key, injected):
        if injected:
            return
        try:
            # 先用"上一次事件的时间"判断静默期并校准，再更新本次事件时间
            self._resync_modifiers()
            import time as _time
            self._last_event_time = _time.monotonic()
            ck = self._listener.canonical(key)
            if ck in self._pressed:
                return
            self._pressed.add(ck)
            current = frozenset(self._pressed)
            for combo_keys, callback in self._combos:
                if current == combo_keys:
                    try:
                        callback()
                    except Exception:
                        # 回调异常不能向上抛：pynput 会因此静默停掉整个监听线程
                        pass
                    return
        except Exception as e:
            # 任何按键事件都不允许杀死监听线程：pynput 对回调异常会静默停线程，
            # 表现为「按快捷键就线程退出→重建→再按再退」的死循环。
            self._log_handler_error('press', e)

    def _on_release(self, key, injected):
        if injected:
            return
        try:
            import time as _time
            self._last_event_time = _time.monotonic()
            ck = self._listener.canonical(key)
            self._pressed.discard(ck)
        except Exception as e:
            self._log_handler_error('release', e)

    def _log_handler_error(self, kind, exc):
        """按键回调异常节流记录（60s 一次），避免刷屏但保留根因。"""
        import time as _time
        now = _time.monotonic()
        if now - getattr(self, '_handler_err_last', 0.0) < 60.0:
            return
        self._handler_err_last = now
        log_error(f"热键按键回调异常({kind})，已忽略以保持监听存活: {exc}")


# ── RegisterHotKey 主路径（OS 维护，无 LL 钩子超时卸载问题）─────────────
# 参考 SoundSwitch / global_hotkey 的结论：优先 RegisterHotKey（WM_HOTKEY），
# LL 钩子仅作注册失败/保留组合的兜底。RegisterHotKey 由系统维护，不会像
# WH_KEYBOARD_LL 那样被 LowLevelHooksTimeout 静默卸载，也不被杀软当钩子标记。
_MOD_ALT = 0x1
_MOD_CONTROL = 0x2
_MOD_SHIFT = 0x4
_MOD_WIN = 0x8
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_POWERBROADCAST = 0x0218
_PBT_APMRESUMEAUTOMATIC = 0x0012

# 特殊键 / OEM 键 -> 虚拟键码（字母数字走 ord，F 键走 0x70+n-1）
_VK_MAP = {
    'space': 0x20, 'tab': 0x09, 'enter': 0x0D, 'return': 0x0D,
    'backspace': 0x08, 'delete': 0x2E, 'del': 0x2E,
    'escape': 0x1B, 'esc': 0x1B, 'home': 0x24, 'end': 0x23,
    'insert': 0x2D, 'ins': 0x2D, 'pageup': 0x21, 'pgup': 0x21,
    'pagedown': 0x22, 'pgdown': 0x22, 'up': 0x26, 'down': 0x28,
    'left': 0x25, 'right': 0x27, 'capslock': 0x14, 'numlock': 0x90,
    'scrolllock': 0x91, 'print': 0x2C, 'printscreen': 0x2C,
    'sysreq': 0x2C, 'pause': 0x13, 'menu': 0x5D,
    '`': 0xC0, '-': 0xBD, '=': 0xBB, '[': 0xDB, ']': 0xDD,
    '\\': 0xDC, ';': 0xBA, "'": 0xDE, ',': 0xBC, '.': 0xBE, '/': 0xBF,
    '+': 0xBB,
}


def _parse_register_hotkey(hotkey: str):
    """Qt 格式热键 -> (RegisterHotKey 修饰 flags, vk)；不支持返回 None（走 LL 兜底）。

    RegisterHotKey 只支持「修饰键 + 单个触发键」；多触发键、纯修饰键、
    AltGr 等无法表达的组合返回 None 交给 pynput 兜底。
    """
    try:
        if hotkey == '+':
            parts = ['+']
        elif hotkey.endswith('++'):
            parts = hotkey[:-2].split('+') + ['+']
        else:
            parts = hotkey.split('+')
        mods = 0
        trigger = None
        for part in parts:
            p = part.strip()
            low = p.lower()
            if not p:
                return None
            if low in ('ctrl', 'control'):
                mods |= _MOD_CONTROL
            elif low == 'shift':
                mods |= _MOD_SHIFT
            elif low == 'alt':
                mods |= _MOD_ALT
            elif low in ('meta', 'win', 'super'):
                mods |= _MOD_WIN
            elif low in ('altgr', 'mode_switch'):
                return None  # RegisterHotKey 无 AltGr，走兜底
            elif low == 'backtab':
                if trigger is not None:
                    return None
                trigger = 'tab'
                mods |= _MOD_SHIFT
            else:
                if trigger is not None:
                    return None  # 多触发键不支持
                trigger = p
        if trigger is None:
            return None  # 纯修饰键不支持
        low = trigger.lower()
        if low in _GRAVE_KEY_ALIASES or trigger in _GRAVE_KEY_ALIASES:
            return mods, 0xC0
        if low in _VK_MAP:
            return mods, _VK_MAP[low]
        if len(trigger) == 1:
            ch = trigger.upper()
            if ch.isalnum():
                return mods, ord(ch)
            if trigger in _VK_MAP:
                return mods, _VK_MAP[trigger]
            return None
        if low.startswith('f') and low[1:].isdigit():
            n = int(low[1:])
            if 1 <= n <= 24:
                return mods, 0x70 + n - 1
        return None
    except Exception:
        return None


class _HotkeyNativeFilter(QAbstractNativeEventFilter):
    """睡眠唤醒重注册（WM_HOTKEY 由独立 Win32 窗的 WNDPROC 接收，不走 Qt 过滤器）。"""

    def __init__(self, owner):
        super().__init__()
        self._owner = owner

    def nativeEventFilter(self, eventType, message):
        try:
            if eventType != b'windows_generic_MSG':
                return False, 0
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == _WM_POWERBROADCAST and \
                    int(msg.wParam) == _PBT_APMRESUMEAUTOMATIC:
                # 睡眠/唤醒后 RegisterHotKey 会丢失，需重注册
                QTimer.singleShot(0, self._owner.reinstall_all)
        except Exception:
            pass
        return False, 0


# ── 独立 Win32 隐藏窗接收 WM_HOTKEY ────────────────────────────────
# Qt 隐藏窗（未 show / WA_DontShowOnScreen）收 posted 消息不可靠，
# 故用 CreateWindowExW 建一个从不 ShowWindow 的普通隐藏窗 + 自己的 WNDPROC，
# RegisterHotKey 的 WM_HOTKEY 直接 posted 到该 hwnd，由 WNDPROC 转发给 manager。
_WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_uint,
    ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM)
_hotkey_wnd_owners = {}
_hotkey_wndproc_ref = None
_hotkey_class_atom = 0
_HOTKEY_WND_CLASS = 'QTranslatorHotkeyWnd'


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ('style', ctypes.c_uint),
        ('lpfnWndProc', _WNDPROC),
        ('cbClsExtra', ctypes.c_int),
        ('cbWndExtra', ctypes.c_int),
        ('hInstance', ctypes.wintypes.HINSTANCE),
        ('hIcon', ctypes.wintypes.HANDLE),
        ('hCursor', ctypes.wintypes.HANDLE),
        ('hbrBackground', ctypes.wintypes.HANDLE),
        ('lpszMenuName', ctypes.wintypes.LPCWSTR),
        ('lpszClassName', ctypes.wintypes.LPCWSTR),
    ]


def _hotkey_wndproc(hwnd, msg, wp, lp):
    if msg == _WM_HOTKEY:
        log_info(f"收到 WM_HOTKEY id={int(wp)} hwnd={hwnd:#x}")
        owner = _hotkey_wnd_owners.get(hwnd)
        if owner is not None:
            try:
                owner._on_wm_hotkey(int(wp))
            except Exception:
                pass
        return 0
    return ctypes.windll.user32.DefWindowProcW(hwnd, msg, wp, lp)


def _setup_win32_api():
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    u.DefWindowProcW.restype = ctypes.c_long
    u.DefWindowProcW.argtypes = [ctypes.wintypes.HWND, ctypes.c_uint,
                                 ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
    u.CreateWindowExW.restype = ctypes.wintypes.HWND
    u.CreateWindowExW.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.LPCWSTR,
                                  ctypes.wintypes.LPCWSTR, ctypes.wintypes.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.wintypes.HWND, ctypes.wintypes.HMENU,
                                  ctypes.wintypes.HINSTANCE, ctypes.wintypes.LPVOID]
    u.RegisterHotKey.restype = ctypes.wintypes.BOOL
    u.RegisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int,
                                 ctypes.c_uint, ctypes.c_uint]
    u.UnregisterHotKey.restype = ctypes.wintypes.BOOL
    u.UnregisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
    u.DestroyWindow.restype = ctypes.wintypes.BOOL
    u.DestroyWindow.argtypes = [ctypes.wintypes.HWND]
    u.RegisterClassW.restype = ctypes.c_ushort
    u.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
    k.GetModuleHandleW.restype = ctypes.wintypes.HINSTANCE
    k.GetModuleHandleW.argtypes = [ctypes.wintypes.LPCWSTR]


class HotkeyManager(QObject):
    """全局热键管理器（基于 pynput.keyboard.GlobalHotKeys）"""

    # 信号
    hotkey_triggered = pyqtSignal()  # 翻译窗口热键触发信号
    writing_hotkey_triggered = pyqtSignal()  # 写作热键触发信号
    selection_translate_hotkey_triggered = pyqtSignal()  # 选中内容翻译热键（主动取词）
    ai_chat_hotkey_triggered = pyqtSignal()  # AI 对话窗口热键触发信号

    # 看门狗周期：无条件重建监听器。
    # Windows 可能在无任何锁屏/休眠事件的情况下静默卸载 WH_KEYBOARD_LL 钩子
    # （回调超时、系统长时间高负载等），此时监听线程仍活着、不报任何错误，
    # 只有定期重装钩子才能兜底恢复。
    WATCHDOG_INTERVAL_MS = 5 * 60 * 1000

    def __init__(self):
        super().__init__()
        self._hotkeys: Dict[str, str] = {}  # hotkey_name -> hotkey_string (Qt 格式)
        self._listener = None  # pynput GlobalHotKeys 实例（仅兜底组合）
        self._is_listening = False
        # RegisterHotKey 主路径状态
        self._reg_ids: Dict[str, int] = {}  # name -> hotkey id
        self._reg_meta: Dict[str, tuple] = {}  # name -> (mods, vk)
        self._fallback: Dict[str, str] = {}  # name -> hotkey（RegisterHotKey 不支持/失败者）
        self._next_id = 1
        self._msg_win = None
        self._hwnd = None
        self._native_filter = None
        self._restart_lock = threading.Lock()
        # 诊断计数：重建次数/触发源/线程寿命/速率，供排查"钩子反复卸载重装"
        self._rebuild_count = 0
        self._rebuild_reasons = []  # [(monotonic, reason)] 保留最近 200 条
        self._last_start_mono = 0.0
        self._last_rebuild_reason = ''
        self._last_heartbeat_mono = 0.0
        self._last_rate_warn_mono = 0.0
        self._proc_start_mono = time.monotonic()
        # 看门狗定时器（本对象在主线程创建，定时器也在主线程触发）
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.timeout.connect(self._on_watchdog)
        self._watchdog_timer.start(self.WATCHDOG_INTERVAL_MS)

    def register_hotkey(self, hotkey: str, callback: Callable = None, name: str = "translator_window") -> bool:
        """注册全局热键

        Args:
            hotkey: 热键字符串，如 "Ctrl+O"（Qt 格式）
            callback: 热键触发时的回调函数（可选，建议使用信号）
            name: 热键名称，用于标识不同的热键

        Returns:
            bool: 是否成功注册
        """
        if not hotkey or not str(hotkey).strip():
            if name in self._hotkeys:
                self.unregister_hotkey(name)
            return True

        # 验证格式是否可转换
        pynput_format = _convert_hotkey_format(hotkey)
        if pynput_format is None:
            log_error(f"无法注册热键 [{name}]: 格式转换失败 '{hotkey}'")
            return False

        self._hotkeys[name] = hotkey
        mode = self._register_one(name, hotkey)
        if mode == 'fallback':
            self._fallback[name] = hotkey
        else:
            self._fallback.pop(name, None)
        self._rebuild_listener(reason='register')
        return True

    def unregister_hotkey(self, name: str = None):
        """注销热键

        Args:
            name: 热键名称，如果为 None 则注销所有热键
        """
        if name is None:
            for n in list(self._reg_ids):
                self._unregister_one(n)
            self._hotkeys.clear()
            self._fallback.clear()
        elif name in self._hotkeys:
            del self._hotkeys[name]
            self._unregister_one(name)
            self._fallback.pop(name, None)

        self._rebuild_listener(reason='unregister')

    def reinstall_all(self) -> bool:
        """重建热键监听器（用于锁屏恢复、保存设置等场景）

        pynput 的 GlobalHotKeys 基于 WH_KEYBOARD_LL 钩子，
        Windows 锁屏时钩子可能被系统卸载。
        只需 stop + 新建 + start 即可恢复，无需任何内部状态 hack。

        Returns:
            bool: 是否成功重建
        """
        # RegisterHotKey 主路径：先注销再重注册（睡眠/唤醒/锁屏恢复后系统会丢失注册）
        for n, (mods, vk) in list(self._reg_meta.items()):
            hid = self._reg_ids.get(n)
            if hid is None or not self._hwnd:
                continue
            try:
                ctypes.windll.user32.UnregisterHotKey(self._hwnd, hid)
            except Exception:
                pass
            try:
                ok = ctypes.windll.user32.RegisterHotKey(
                    self._hwnd, hid, mods | _MOD_NOREPEAT, vk)
            except Exception:
                ok = False
            if not ok:
                # 重注册失败（如被别的进程抢占）→ 降级 LL 兜底
                self._reg_ids.pop(n, None)
                self._reg_meta.pop(n, None)
                if n in self._hotkeys:
                    self._fallback[n] = self._hotkeys[n]
                log_warning(f"热键[{n}] 重注册失败，降级 LL 钩子兜底")
        return self._rebuild_listener(reason='reinstall')

    def _ensure_msg_window(self):
        """建独立 Win32 隐藏窗接收 WM_HOTKEY；非 win32 返回 False 走兜底。"""
        global _hotkey_wndproc_ref, _hotkey_class_atom
        if sys.platform != 'win32':
            return False
        if self._hwnd:
            return True
        try:
            _setup_win32_api()
            u = ctypes.windll.user32
            k = ctypes.windll.kernel32
            hinst = k.GetModuleHandleW(None)
            if not _hotkey_class_atom:
                _hotkey_wndproc_ref = _WNDPROC(_hotkey_wndproc)
                wc = _WNDCLASSW()
                wc.style = 0
                wc.lpfnWndProc = _hotkey_wndproc_ref
                wc.cbClsExtra = 0
                wc.cbWndExtra = 0
                wc.hInstance = hinst
                wc.hIcon = None
                wc.hCursor = None
                wc.hbrBackground = None
                wc.lpszMenuName = None
                wc.lpszClassName = _HOTKEY_WND_CLASS
                _hotkey_class_atom = u.RegisterClassW(ctypes.byref(wc))
                if not _hotkey_class_atom and k.GetLastError() != 1410:
                    log_warning(f"热键窗类注册失败 err={k.GetLastError()}，走 LL 兜底")
                    return False
            hwnd = u.CreateWindowExW(0, _HOTKEY_WND_CLASS, 'QTranslatorHotkey',
                                     0, 0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                log_warning(f"热键隐藏窗创建失败 err={k.GetLastError()}，走 LL 兜底")
                return False
            self._hwnd = int(hwnd)
            _hotkey_wnd_owners[self._hwnd] = self
            # 睡眠唤醒重注册仍走 Qt 原生过滤器（广播消息到 Qt 窗）
            app = QApplication.instance()
            if app is not None and self._native_filter is None:
                self._native_filter = _HotkeyNativeFilter(self)
                app.installNativeEventFilter(self._native_filter)
            log_info(f"热键隐藏窗已创建 hwnd={self._hwnd:#x}")
            return True
        except Exception as e:
            log_warning(f"热键隐藏窗异常，走 LL 兜底: {e}")
            self._hwnd = None
            return False

    def _register_one(self, name, hotkey):
        """尝试 RegisterHotKey 主路径；不支持/失败返回 'fallback'。"""
        parsed = _parse_register_hotkey(hotkey)
        if parsed is None:
            return 'fallback'
        if not self._ensure_msg_window():
            return 'fallback'
        mods, vk = parsed
        hid = self._next_id
        self._next_id += 1
        try:
            ok = ctypes.windll.user32.RegisterHotKey(
                self._hwnd, hid, mods | _MOD_NOREPEAT, vk)
        except Exception:
            ok = False
        if ok:
            self._reg_ids[name] = hid
            self._reg_meta[name] = (mods, vk)
            log_info(f"热键[{name}] '{hotkey}' 走 RegisterHotKey "
                     f"id={hid} mods={mods} vk={vk:#x}")
            return 'registered'
        err = ctypes.GetLastError()
        log_warning(f"热键[{name}] '{hotkey}' RegisterHotKey 失败(err={err})，回退 LL 钩子")
        return 'fallback'

    def _unregister_one(self, name):
        hid = self._reg_ids.pop(name, None)
        self._reg_meta.pop(name, None)
        if hid is not None and self._hwnd:
            try:
                ctypes.windll.user32.UnregisterHotKey(self._hwnd, hid)
            except Exception:
                pass

    def _on_wm_hotkey(self, hid):
        log_debug(f"收到 WM_HOTKEY id={hid}")
        for n, i in self._reg_ids.items():
            if i == hid:
                self._dispatch_name(n)
                return
        log_warning(f"WM_HOTKEY id={hid} 无对应热键（可能已注销）")

    def _dispatch_name(self, name):
        log_info(f"热键触发分发: {name}")
        if name == 'writing':
            self._on_writing_hotkey_pressed()
        elif name == 'selection_translate':
            self._on_selection_translate_pressed()
        elif name == 'ai_chat':
            self._on_ai_chat_pressed()
        else:
            self._on_hotkey_pressed()

    def check_liveness(self):
        """轻量存活检查（供外部高频健康定时器调用，开销极小）。

        监听线程死亡（回调异常等）时立即重建；
        钩子被静默卸载但线程仍活着的情况由 5 分钟看门狗无条件重建兜底。
        每 60s 打一条心跳日志（重建累计/近60s速率/线程存活/距上次启动），
        用于排查"钩子被反复卸载重装"的节奏与触发源。
        """
        now = time.monotonic()
        if now - self._last_heartbeat_mono >= 60.0:
            self._last_heartbeat_mono = now
            recent = sum(1 for t, _ in self._rebuild_reasons if now - t <= 60.0)
            inner = getattr(self._listener, '_listener', None) if self._listener else None
            try:
                alive = inner is None or inner.is_alive()
            except Exception:
                alive = True
            life = (now - self._last_start_mono) if self._last_start_mono else -1.0
            log_info(
                f"热键心跳：重建累计{self._rebuild_count} 近60s{recent}次 "
                f"线程alive={alive} 距上次启动={life:.1f}s "
                f"上次触发={self._last_rebuild_reason or '-'} "
                f"进程运行={now - self._proc_start_mono:.0f}s")
        if not self._hotkeys:
            return
        if self._listener is None:
            if self._fallback and self._is_listening:
                log_error("热键监听器实例丢失，立即重建")
                self._rebuild_listener(reason='instance_lost')
            return
        inner = getattr(self._listener, '_listener', None)
        try:
            alive = inner is None or inner.is_alive()
        except Exception:
            alive = True
        if not alive:
            life = (now - self._last_start_mono) if self._last_start_mono else -1.0
            self._log_dead_listener_thread()
            log_error(f"热键监听线程已退出(存活{life:.1f}s)，立即重建")
            self._rebuild_listener(reason='liveness')

    def _log_dead_listener_thread(self):
        """监听线程已退出时，取出被 pynput 吞掉的异常并记录。

        pynput 把线程内异常存在内部队列里，只有 join() 才会重新抛出；
        此前从不调用 join()，导致线程死掉后无任何日志可查。
        """
        inner = getattr(self._listener, '_listener', None)
        if inner is None:
            return
        try:
            inner.join(timeout=0)
        except Exception as e:
            log_error(f"热键监听线程退出异常: {e}")

    def _verify_rebuilt(self, lst):
        """重建 200ms 后校验监听线程存活；立即退出则记录根因与连续次数。"""
        if self._listener is not lst:
            return  # 已被更新的重建取代
        inner = getattr(lst, '_listener', None)
        try:
            alive = inner is None or inner.is_alive()
        except Exception:
            alive = True
        if alive:
            self._consecutive_immediate_dead = 0
            return
        self._consecutive_immediate_dead = getattr(self, '_consecutive_immediate_dead', 0) + 1
        self._log_dead_listener_thread()
        life = (time.monotonic() - self._last_start_mono) if self._last_start_mono else -1.0
        log_error(
            f"热键重建后监听线程立即退出(连续{self._consecutive_immediate_dead}次, 存活{life:.2f}s)："
            f"钩子可能被系统/安全软件拦截，或存在按键回调异常，见上一条退出异常日志")

    def _on_watchdog(self):
        """看门狗（每 5 分钟）：无条件重建监听器，兜底恢复被静默卸载的钩子。"""
        if not self._hotkeys:
            return
        self._log_dead_listener_thread()
        if self.reinstall_all():
            log_debug("热键看门狗：主路径重注册+兜底重建完成")
        else:
            log_error("热键看门狗：恢复失败")

    def _rebuild_listener(self, reason: str = 'unspecified') -> bool:
        """重建 GlobalHotKeys 监听器（核心方法）

        停止旧的 listener，根据当前 _hotkeys 创建新的。
        线程安全，防止并发重建。reason 记录触发源供诊断。

        Returns:
            bool: 是否成功构建并启动
        """
        if not self._restart_lock.acquire(blocking=False):
            log_warning("热键监听器重建已在进行中，跳过本次请求")
            return False  # 已有重建在进行中

        try:
            now = time.monotonic()
            prev_life = (now - self._last_start_mono) if self._last_start_mono else -1.0
            self._rebuild_count += 1
            self._last_rebuild_reason = reason
            self._rebuild_reasons.append((now, reason))
            if len(self._rebuild_reasons) > 200:
                self._rebuild_reasons = self._rebuild_reasons[-200:]
            recent = sum(1 for t, _ in self._rebuild_reasons if now - t <= 60.0)
            log_info(
                f"热键重建#{self._rebuild_count} 触发={reason} "
                f"距上次启动={prev_life:.1f}s 近60s{recent}次 "
                f"进程运行={now - self._proc_start_mono:.0f}s")
            if recent > 6 and now - self._last_rate_warn_mono >= 60.0:
                self._last_rate_warn_mono = now
                from collections import Counter
                dist = Counter(r for t, r in self._rebuild_reasons if now - t <= 60.0)
                log_warning(
                    f"热键钩子高频重装：近60s {recent} 次，触发分布={dict(dist)}；"
                    f"疑似钩子被系统/安全软件反复卸载或存活误判，结合重建#与心跳日志定位")
            # 停止旧的 listener
            if self._listener is not None:
                try:
                    self._listener.stop()
                except Exception:
                    pass
                self._listener = None

            # 如果没有热键需要监听
            if not self._hotkeys and not self._reg_ids:
                self._is_listening = False
                return True

            # 构建 pynput 热键字典（仅兜底组合；主路径走 RegisterHotKey 不装 LL 钩子）
            pynput_hotkeys = {}
            for name, hotkey in self._fallback.items():
                pynput_format = _convert_hotkey_format(hotkey)
                if pynput_format is None:
                    continue

                if name == "writing":
                    pynput_hotkeys[pynput_format] = self._on_writing_hotkey_pressed
                elif name == "selection_translate":
                    pynput_hotkeys[pynput_format] = self._on_selection_translate_pressed
                elif name == "ai_chat":
                    pynput_hotkeys[pynput_format] = self._on_ai_chat_pressed
                else:
                    pynput_hotkeys[pynput_format] = self._on_hotkey_pressed

            if not pynput_hotkeys:
                # 无兜底组合：不装 LL 钩子（RegisterHotKey 主路径已覆盖），
                # 从根本上避免 WH_KEYBOARD_LL 被系统反复卸载重装的循环。
                self._is_listening = bool(self._reg_ids)
                return True

            # 创建并启动新的 listener（本模块 ExactGlobalHotKeys，精确组合匹配）
            self._listener = ExactGlobalHotKeys(pynput_hotkeys)
            self._listener.start()
            self._is_listening = True
            self._last_start_mono = time.monotonic()
            # 重建后校验线程真的活着：若立即退出说明钩子装不上/被拦截，
            # 记录根因而不误报"已注册"成功。
            _lst = self._listener
            QTimer.singleShot(200, lambda: self._verify_rebuilt(_lst))

            hotkey_info = ', '.join(f'{n}: {h}' for n, h in self._hotkeys.items())
            log_info(f"已注册全局热键: {hotkey_info} "
                     f"(RegisterHotKey={len(self._reg_ids)} LL兜底={len(self._fallback)})")
            return True

        except Exception as e:
            log_error(f"重建热键监听器失败: {e}")
            self._is_listening = False
            return False
        finally:
            self._restart_lock.release()

    def _on_hotkey_pressed(self):
        """翻译窗口热键按下（pynput 线程回调 -> 切到 Qt 主线程）"""
        log_debug("翻译窗口热键触发")
        try:
            QMetaObject.invokeMethod(
                self, "_emit_hotkey_triggered",
                Qt.ConnectionType.QueuedConnection
            )
        except Exception:
            pass

    def _on_writing_hotkey_pressed(self):
        """写作热键按下（pynput 线程回调 -> 切到 Qt 主线程）"""
        log_debug("写作热键触发")
        try:
            QMetaObject.invokeMethod(
                self, "_emit_writing_hotkey_triggered",
                Qt.ConnectionType.QueuedConnection
            )
        except Exception:
            pass

    def _on_selection_translate_pressed(self):
        """选中内容翻译热键（pynput 线程 -> Qt 主线程）"""
        log_debug("选中内容翻译热键触发")
        try:
            QMetaObject.invokeMethod(
                self, "_emit_selection_translate_hotkey_triggered",
                Qt.ConnectionType.QueuedConnection
            )
        except Exception:
            pass

    def _on_ai_chat_pressed(self):
        """AI 对话热键按下（pynput 线程回调 -> 切到 Qt 主线程）"""
        log_debug("AI 对话热键触发")
        try:
            QMetaObject.invokeMethod(
                self, "_emit_ai_chat_hotkey_triggered",
                Qt.ConnectionType.QueuedConnection
            )
        except Exception:
            pass

    @pyqtSlot()
    def _emit_hotkey_triggered(self):
        """主线程执行：发射翻译窗口热键信号"""
        self.hotkey_triggered.emit()

    @pyqtSlot()
    def _emit_writing_hotkey_triggered(self):
        """主线程执行：发射写作热键信号"""
        self.writing_hotkey_triggered.emit()

    @pyqtSlot()
    def _emit_selection_translate_hotkey_triggered(self):
        self.selection_translate_hotkey_triggered.emit()

    @pyqtSlot()
    def _emit_ai_chat_hotkey_triggered(self):
        """主线程执行：发射 AI 对话热键信号"""
        self.ai_chat_hotkey_triggered.emit()

    def update_hotkey(self, new_hotkey: str, name: str = "translator_window") -> bool:
        """更新热键

        Args:
            new_hotkey: 新的热键字符串
            name: 热键名称

        Returns:
            bool: 是否成功更新
        """
        if not new_hotkey or not str(new_hotkey).strip():
            self.unregister_hotkey(name)
            log_info(f"已清除全局热键: {name}")
            return True
        return self.register_hotkey(new_hotkey, name=name)

    def get_hotkey(self, name: str = "translator_window") -> Optional[str]:
        """获取指定名称的热键

        Args:
            name: 热键名称

        Returns:
            str: 热键字符串，如果不存在则返回 None
        """
        return self._hotkeys.get(name)

    def stop(self):
        """停止热键监听"""
        self._watchdog_timer.stop()
        for n in list(self._reg_ids):
            self._unregister_one(n)
        if self._native_filter is not None:
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._native_filter)
            self._native_filter = None
        if self._hwnd:
            _hotkey_wnd_owners.pop(self._hwnd, None)
            try:
                ctypes.windll.user32.DestroyWindow(self._hwnd)
            except Exception:
                pass
        self._msg_win = None
        self._hwnd = None
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        self._hotkeys.clear()
        self._fallback.clear()
        self._is_listening = False

    @property
    def is_listening(self) -> bool:
        """是否正在监听"""
        return self._is_listening


# 全局热键管理器实例
_hotkey_manager_instance: Optional[HotkeyManager] = None


def get_hotkey_manager() -> HotkeyManager:
    """获取全局热键管理器实例"""
    global _hotkey_manager_instance
    if _hotkey_manager_instance is None:
        _hotkey_manager_instance = HotkeyManager()
    return _hotkey_manager_instance
