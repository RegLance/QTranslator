"""QTranslator - 主入口文件"""
from __future__ import annotations
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
try:
    from .utils.i18n import t
except ImportError:
    from src.utils.i18n import t

import sys
from pathlib import Path

# 确保 src 和项目根目录在 sys.path 中（直接运行 main.py 时）
_src_dir = Path(__file__).parent
_project_dir = _src_dir.parent
for _d in (str(_src_dir), str(_project_dir)):
    if _d not in sys.path:
        sys.path.insert(0, _d)

# SplashScreen 提前导入（已在下方 import 块中导入，此处备选）
try:
    from .ui.splash_screen import SplashScreen
except ImportError:
    from src.ui.splash_screen import SplashScreen
import os
import time
import traceback
import threading
from pathlib import Path
from typing import Optional
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFormLayout, QComboBox,
    QCheckBox, QGroupBox, QMessageBox, QSizePolicy, QFrame,
    QGraphicsDropShadowEffect, QScrollArea, QMenu, QWidget,
    QSpinBox, QKeySequenceEdit, QColorDialog, QSlider,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject, QPoint, QTimer, QPropertyAnimation, QRect, QByteArray, QEvent, QSize, QMetaObject, pyqtSlot
from PyQt6.QtGui import QColor, QCursor, QMouseEvent, QAction, QIcon, QPixmap, QPainter, QPen, QKeySequence, QPolygonF, QBrush
from PyQt6.QtCore import QPointF
from PyQt6.QtSvg import QSvgRenderer

try:
    from .utils.context_probe import probe_context_limit, guess_context_limit
except ImportError:
    from src.utils.context_probe import probe_context_limit, guess_context_limit

# 设置 Windows 高 DPI 支持（per-monitor DPI awareness）
import ctypes
try:
    # Win10 1703+：per-monitor DPI aware v2（推荐，覆盖非客户区/子窗口）
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        # Win8.1+：per-monitor DPI aware。注意该函数位于 shcore.dll，
        # 不在 user32.dll（此前误写在 user32 上导致静默失败、程序按 DPI 无关运行）
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


# ── 启动耗时打点：定位慢启动（bootloader/DLL 加载 vs Python 导入 vs 初始化）──
import time as _boot_time
try:
    from .ui.animated_button import AnimatedButton
    from .ui.scroll_fade import attach_scroll_fade
except ImportError:
    from src.ui.animated_button import AnimatedButton
    from src.ui.scroll_fade import attach_scroll_fade
_MODULE_ENTER = _boot_time.time()


def _process_create_ts():
    """进程创建时间戳（含 PyInstaller bootloader 启动前的时刻）"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32

        class _FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                        ("dwHighDateTime", ctypes.c_uint32)]

        # 必须显式声明原型：GetCurrentProcess 返回的伪句柄高位全 1，
        # 默认按 32 位 int 处理会丢失信息导致 GetProcessTimes 失败
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.GetProcessTimes.argtypes = [ctypes.c_void_p] + [
            ctypes.POINTER(_FILETIME)] * 4
        create = _FILETIME()
        dummy = _FILETIME()
        if k32.GetProcessTimes(k32.GetCurrentProcess(),
                               ctypes.byref(create), ctypes.byref(dummy),
                               ctypes.byref(dummy), ctypes.byref(dummy)):
            ft100ns = create.dwLowDateTime | (create.dwHighDateTime << 32)
            return ft100ns / 1e7 - 11644473600  # FILETIME → Unix 时间戳
    except Exception:
        pass
    return None


_PROCESS_CREATE = _process_create_ts()


def _startup_timing(label):
    """启动阶段耗时打点 → logs/startup_timing.log（排查企业版慢启动用）"""
    try:
        now = time.time()
        parts = [datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], label]
        if _PROCESS_CREATE is not None:
            parts.append(f"进程创建至今={now - _PROCESS_CREATE:.2f}s")
        parts.append(f"模块导入至今={now - _MODULE_ENTER:.2f}s")
        parts.append(f"frozen={getattr(sys, 'frozen', False)}")
        log_dir = Path(os.environ.get(
            "LOCALAPPDATA", str(Path.home()))) / "QTranslator" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        with open(log_dir / "startup_timing.log", "a", encoding="utf-8") as f:
            f.write(" | ".join(parts) + "\n")
    except Exception:
        pass


_startup_timing('main 模块导入完成（含 PyQt6/全部依赖加载）')


# OpenAI 兼容服务商速查表：(显示名, Base URL, 推荐文本模型, 推荐识图模型)
# Base URL 一律填到 /v1（智谱为 /api/paas/v4），SDK 自行拼接 /chat/completions。
_API_PROVIDERS = (
    ('OpenAI', 'https://api.openai.com/v1', 'gpt-4o-mini', 'gpt-4o'),
    ('DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat', ''),
    ('通义千问（兼容模式）', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-plus', 'qwen-vl-plus'),
    ('Kimi（Moonshot）', 'https://api.moonshot.cn/v1', 'moonshot-v1-8k', 'moonshot-v1-8k-vision-preview'),
    ('智谱 GLM', 'https://open.bigmodel.cn/api/paas/v4', 'glm-4-flash', 'glm-4v-flash'),
    ('硅基流动 SiliconFlow', 'https://api.siliconflow.cn/v1', 'deepseek-ai/DeepSeek-V3', 'Qwen/Qwen2.5-VL-72B-Instruct'),
    ('OpenRouter', 'https://openrouter.ai/api/v1', 'openai/gpt-4o-mini', 'openai/gpt-4o'),
    ('Groq', 'https://api.groq.com/openai/v1', 'llama-3.3-70b-versatile', ''),
    ('本地 Ollama', 'http://localhost:11434/v1', 'qwen2.5:7b', 'llava'),
)

_API_FORMAT_HINT = '本软件使用 OpenAI 兼容接口（/chat/completions）：Base URL 填到 /v1 为止（智谱为 /api/paas/v4），不要带 /chat/completions。示例：https://api.deepseek.com/v1、https://dashscope.aliyuncs.com/compatible-mode/v1。任何兼容 OpenAI 格式的服务或中转均可；可用下方「服务商」一键填入，再点「测试连接」验证。'


def _diagnose_api_error(error: str, base_url: str = '') -> str:
    """把连接测试的原始报错翻译成可操作的排查建议（OpenAI 兼容接口常见坑）。"""
    e = (error or '').lower()
    if '404' in e or 'not found' in e:
        return t('排查建议：Base URL 路径不对。应填到 /v1 为止（智谱为 /api/paas/v4），不要带 /chat/completions。当前填写：{0}', base_url or '(空)')
    if '401' in e or 'unauthorized' in e or 'invalid api key' in e \
            or 'incorrect api key' in e or 'authentication' in e:
        return t('排查建议：API Key 无效或不属于该服务商，检查是否复制完整、有无多余空格。')
    if '403' in e or 'forbidden' in e or 'permission' in e:
        return t('排查建议：Key 无权限，或账号受地区/额度限制。')
    if '429' in e or 'rate limit' in e or 'quota' in e or 'insufficient' in e or 'balance' in e:
        return t('排查建议：触发限流或余额/额度不足，稍后重试或充值。')
    if 'model' in e and ('not exist' in e or 'not found' in e or 'invalid' in e
                         or 'unknown' in e or 'does not exist' in e):
        return t('排查建议：模型名不存在，请填服务端支持的模型名（如 deepseek-chat / qwen-plus / gpt-4o-mini）。')
    if 'timeout' in e or 'timed out' in e:
        return t('排查建议：请求超时。检查网络/代理，或增大超时；访问境外端点通常需要代理。')
    if 'ssl' in e or 'certificate' in e:
        return t('排查建议：TLS/证书错误，检查代理是否拦截 HTTPS，或 Base URL 是否误用 http。')
    if 'connection' in e or 'connect' in e or 'getaddrinfo' in e or 'network' in e:
        return t('排查建议：无法建立连接。检查 Base URL 拼写、网络与 No Proxy 设置。')
    return t('排查建议：确认该服务为 OpenAI 兼容接口（/chat/completions），并核对 Base URL、API Key、Model 三项。')


class _CtxProbeEmitter(QObject):
    """上下文探测后台线程 -> 主线程信号桥"""
    done = pyqtSignal(int, int, str)  # (序号, tokens, 来源 api/guess)


class _ChatApiTestWorker(QThread):
    """AI 对话独立 API 连通性测试线程：发一条最小请求验证通路，
    成功后顺带探测模型上下文长度（/models 端点优先，查不到退回内置表）"""
    ok = pyqtSignal(int)    # 测试通过，参数为探测到的上下文 tokens（0=未探测到）
    fail = pyqtSignal(str)  # 测试失败，参数为错误信息

    def __init__(self, api_key: str, base_url: str, model: str,
                 timeout: int, parent=None):
        super().__init__(parent)
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._timeout = max(5, int(timeout or 60))

    def run(self):
        try:
            from openai import OpenAI
            # max_retries=0：测试要快速反馈不通，不做 SDK 默认 2 次自动重试
            client = OpenAI(api_key=self._api_key or 'sk-no-key',
                            base_url=self._base_url, timeout=self._timeout,
                            max_retries=0)
            # 最小请求：只要求 1 个 token，验证 key/base_url/model 全链路可用
            client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=1,
                stream=False,
            )
        except Exception as e:
            self.fail.emit(str(e).strip() or type(e).__name__)
            return
        # 测试通过：探测上下文窗口（探测失败不影响测试结论）
        tokens = probe_context_limit(self._base_url, self._api_key, self._model,
                                     timeout=min(self._timeout, 8.0))
        if not tokens:
            tokens = guess_context_limit(self._model)
        self.ok.emit(int(tokens or 0))


class _VisionApiTestWorker(QThread):
    """识图连通性测试线程：发一条带 1×1 图片的最小多模态请求。

    比纯文本 ping 多验一件事：模型/端点真的接受 image_url 输入，
    避免「文本通但识图必挂」的配置被误判为可用。
    """
    ok = pyqtSignal()
    fail = pyqtSignal(str)

    def __init__(self, api_key: str, base_url: str, model: str,
                 timeout: int, parent=None):
        super().__init__(parent)
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._timeout = max(5, int(timeout or 60))

    def run(self):
        try:
            from openai import OpenAI
            from PyQt6.QtCore import QBuffer, QIODevice
            from PyQt6.QtGui import QImage
            img = QImage(1, 1, QImage.Format.Format_RGB32)
            img.fill(0xFFFFFFFF)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, 'PNG')
            b64 = bytes(buf.data().toBase64()).decode('ascii')
            buf.close()
            client = OpenAI(api_key=self._api_key or 'sk-no-key',
                            base_url=self._base_url, timeout=self._timeout,
                            max_retries=0)
            client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": "ping"},
                    {"type": "image_url",
                     "image_url": {"url": "data:image/png;base64," + b64}},
                ]}],
                max_tokens=1,
                stream=False,
            )
        except Exception as e:
            self.fail.emit(str(e).strip() or type(e).__name__)
            return
        self.ok.emit()


def _diagnose_vision_error(error: str, base_url: str = '') -> str:
    """识图测试失败诊断：先排除模型名问题，再识别「不支持图片输入」"""
    e = (error or '').lower()
    if 'model' in e and ('not exist' in e or 'does not exist' in e
                         or 'not found' in e or 'unknown' in e):
        return _diagnose_api_error(error, base_url)
    if 'image' in e or 'multimodal' in e or 'visual' in e:
        return t('排查建议：该模型或端点不支持图片输入（image_url）。请换多模态模型，如 qwen-vl-plus / glm-4v-flash / gpt-4o。')
    return _diagnose_api_error(error, base_url)


# ============================================================================
# 自定义 SpinBox 组件（带三角形箭头）
# ============================================================================

class StyledSpinBox(QSpinBox):
    """带自定义小箭头的 SpinBox（精致对称设计）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._arrow_color = QColor('#999999')
        self._up_hover = False
        self._down_hover = False
        self._up_pressed = False
        self._down_pressed = False

    def set_arrow_color(self, color: str):
        """设置箭头颜色"""
        self._arrow_color = QColor(color)

    def _state_colors(self):
        """箭头三态颜色：base 由主题注入；hover/pressed 从当前主题派生，
        保证浅色主题下按下态仍清晰（旧硬编码 #ccc/#fff 在亮色下不可见）。"""
        try:
            from .utils.theme import get_theme
        except ImportError:
            from src.utils.theme import get_theme
        th = get_theme()
        return (self._arrow_color, QColor(th['text_primary']),
                QColor(th['accent_color']))

    def _get_button_rects(self):
        """计算上下按钮的矩形区域（对称布局）"""
        btn_width = 18
        rect = self.rect()
        right = rect.right() - 1
        top = rect.top() + 1
        half_h = rect.height() // 2

        up_rect = QRect(right - btn_width, top, btn_width, half_h)
        down_rect = QRect(right - btn_width, top + half_h, btn_width, rect.height() - half_h - 1)
        return up_rect, down_rect

    def paintEvent(self, event):
        """自定义绘制事件"""
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        up_rect, down_rect = self._get_button_rects()

        # 绘制上箭头
        _base, _hover, _pressed = self._state_colors()
        up_color = _pressed if self._up_pressed else (_hover if self._up_hover else _base)
        self._draw_arrow(painter, up_rect, 'up', up_color)

        # 绘制下箭头
        down_color = _pressed if self._down_pressed else (_hover if self._down_hover else _base)
        self._draw_arrow(painter, down_rect, 'down', down_color)

    def _draw_arrow(self, painter: QPainter, rect: QRect, direction: str, color: QColor):
        """绘制精致小三角形箭头（箭头靠右，左右留白对称）"""
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))

        polygon = QPolygonF()
        # 箭头中心往右偏1.5px，补偿 border-left 分隔线，使箭头左右留白对称
        cx = rect.center().x() + 1.5
        cy = rect.center().y()
        w = 3.5   # 半宽
        h = 2.5   # 半高

        if direction == 'up':
            polygon.append(QPointF(cx, cy - h))
            polygon.append(QPointF(cx - w, cy + h))
            polygon.append(QPointF(cx + w, cy + h))
        else:
            polygon.append(QPointF(cx - w, cy - h))
            polygon.append(QPointF(cx + w, cy - h))
            polygon.append(QPointF(cx, cy + h))

        painter.drawPolygon(polygon)

    def mousePressEvent(self, event):
        """鼠标按下事件"""
        up_rect, down_rect = self._get_button_rects()

        if up_rect.contains(event.pos()):
            self._up_pressed = True
            self.stepUp()
            self.update()
            return
        elif down_rect.contains(event.pos()):
            self._down_pressed = True
            self.stepDown()
            self.update()
            return

        super().mousePressEvent(event)
        self.update()

    def mouseReleaseEvent(self, event):
        """鼠标释放事件"""
        self._up_pressed = False
        self._down_pressed = False
        super().mouseReleaseEvent(event)
        self.update()

    def mouseMoveEvent(self, event):
        """鼠标移动事件"""
        up_rect, down_rect = self._get_button_rects()

        old_up_hover = self._up_hover
        old_down_hover = self._down_hover

        self._up_hover = up_rect.contains(event.pos())
        self._down_hover = down_rect.contains(event.pos())

        if old_up_hover != self._up_hover or old_down_hover != self._down_hover:
            self.update()

        super().mouseMoveEvent(event)


class ClickableLabel(QLabel):
    """可点击标签（用于快捷键清除按钮，避免 QPushButton 在 Windows 上的默认焦点框）"""

    clicked = pyqtSignal()

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


# ============================================================================
# 全局异常处理器和闪退日志机制
# ============================================================================

class CrashHandler:
    """闪退处理和日志记录器"""

    _instance: Optional['CrashHandler'] = None
    _crash_log_path: Optional[Path] = None

    @classmethod
    def initialize(cls):
        """初始化闪退处理器"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        # 获取崩溃日志路径
        try:
            # Windows: C:\Users\用户名\AppData\Local\QTranslator
            base_dir = Path(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')))
            app_dir = base_dir / "QTranslator"

            app_dir.mkdir(parents=True, exist_ok=True)
            self._crash_log_path = app_dir / "crash.log"
        except Exception:
            # 如果无法创建目录，使用临时目录
            import tempfile
            self._crash_log_path = Path(tempfile.gettempdir()) / "qtranslator_crash.log"

        # 设置全局异常处理器
        self._setup_exception_hooks()

    def _setup_exception_hooks(self):
        """设置全局异常钩子"""
        # 设置 sys.excepthook 处理主线程异常
        sys.excepthook = self._handle_exception

        # 处理 Qt 信号槽中的异常
        try:
            # PyQt6 没有直接的异常钩子，我们需要通过其他方式
            # 但可以设置线程异常钩子
            threading.excepthook = self._handle_threading_exception
        except AttributeError:
            # Python 3.7 以下版本没有 threading.excepthook
            pass

    def _handle_exception(self, exc_type, exc_value, exc_traceback):
        """处理主线程异常"""
        # 先记录日志
        self._log_crash(exc_type, exc_value, exc_traceback, "MainThread")

        # 调用默认处理器（显示错误对话框或退出）
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    def _handle_threading_exception(self, args):
        """处理线程异常 (Python 3.8+)"""
        # args 是 threading.ExceptHookArgs 类型
        self._log_crash(
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            args.thread.name if args.thread else "UnknownThread"
        )
        # 调用默认处理器
        threading.__excepthook__(args)

    def _log_crash(self, exc_type, exc_value, exc_traceback, thread_name: str):
        """记录崩溃日志"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 格式化异常信息
            exc_info = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))

            # 写入崩溃日志
            with open(self._crash_log_path, 'a', encoding='utf-8') as f:
                f.write(f"\n{'='*60}\n")
                f.write(f"[{timestamp}] CRASH DETECTED\n")
                f.write(f"Thread: {thread_name}\n")
                f.write(f"{'='*60}\n")
                f.write(exc_info)
                f.write(f"\n{'='*60}\n")

            print(f"\n崩溃日志已写入: {self._crash_log_path}", file=sys.stderr)
            print(f"崩溃详情:\n{exc_info}", file=sys.stderr)

        except Exception as e:
            print(f"写入崩溃日志失败: {e}", file=sys.stderr)
            print(f"崩溃详情:\n{exc_info}", file=sys.stderr)

    @property
    def crash_log_path(self) -> Path:
        return self._crash_log_path


def log_exception_safe(message: str, exc: Exception):
    """安全地记录异常（避免日志记录本身崩溃）"""
    try:
        crash_handler = CrashHandler.initialize()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        exc_info = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))

        with open(crash_handler.crash_log_path, 'a', encoding='utf-8') as f:
            f.write(f"\n[{timestamp}] {message}\n")
            f.write(f"Exception: {exc_info}\n")
    except Exception:
        pass


# 在导入模块前初始化闪退处理器
CrashHandler.initialize()

# ── 启动计时 ──
_import_t0 = time.time()
_startup_timings = []

def _startup_log(msg: str):
    now = time.time()
    _startup_timings.append((now, msg))
    print(f"[Startup] {msg}", file=sys.stderr, flush=True)

def _flush_startup_log():
    try:
        logger = get_logger()
        for _ts, _msg in _startup_timings:
            logger.info(f"[Startup] {_msg}")
    except Exception:
        pass
    _startup_timings.clear()

# ── 模块导入 ──
try:
    from .config import get_config, APP_NAME
    from .core.text_capture import get_text_capture, capture_text_direct
    from .core.selection_detector import get_selection_detector
    from .core.translator import get_translator, reinitialize_translator
    from .core.writing import get_writing_service, WritingResult
    from .core.custom_actions import get_custom_action_manager
    from .core.mcp_client import get_mcp_manager
    from .ui.translate_button import get_translate_button
    from .ui.selection_toolbar import get_selection_toolbar
    from .ui.word_popup import show_word_popup, is_english_word
    from .ui.chat_window import get_chat_window
    from .ui.tray_icon import get_tray_icon
    from .ui.translator_window import get_translator_window
    from .ui.custom_tooltip import CustomTooltip
    from .ui.history_window import get_history_window
    from .ui.vocabulary_window import get_vocabulary_window
    from .ui.help_window import get_help_window
    from .ui.settings_tabs import SettingsTabBar, AnimatedStackedWidget
    from .ui.reminder_window import get_reminder_window
    from .core.reminder import get_reminder_manager
    from .ui.splash_screen import SplashScreen
    from .utils.logger import get_logger, log_info, log_error, log_debug, log_warning, log_exception
    from .utils.history import add_translation_history
    from .utils.theme import get_theme, get_scrollbar_style, get_lineedit_style, get_combobox_style, get_checkbox_style, get_spinbox_style, THEME_DISPLAY_NAMES
    from .utils.hotkey_manager import get_hotkey_manager
    from .utils.selection_blacklist import (
        normalize_blacklist_entries, normalize_exe, entries_for_config, get_active_blacklist_exes,
    )
    from .utils.tts import (
        EDGE_TTS_VOICE_PRESETS, EDGE_TTS_RATE_SLIDER_MIN, EDGE_TTS_RATE_SLIDER_MAX,
        EDGE_TTS_VOLUME_SLIDER_MIN, EDGE_TTS_VOLUME_SLIDER_MAX,
        edge_percent_from_slider, parse_edge_percent_for_slider,
    )
except ImportError:
    from src.config import get_config, APP_NAME
    from src.core.text_capture import get_text_capture, capture_text_direct
    from src.core.selection_detector import get_selection_detector
    from src.core.translator import get_translator, reinitialize_translator
    from src.core.writing import get_writing_service, WritingResult
    from src.core.custom_actions import get_custom_action_manager
    from src.core.mcp_client import get_mcp_manager
    from src.ui.translate_button import get_translate_button
    from src.ui.selection_toolbar import get_selection_toolbar
    from src.ui.word_popup import show_word_popup, is_english_word
    from src.ui.chat_window import get_chat_window
    from src.ui.tray_icon import get_tray_icon
    from src.ui.translator_window import get_translator_window
    from src.ui.custom_tooltip import CustomTooltip
    from src.ui.history_window import get_history_window
    from src.ui.vocabulary_window import get_vocabulary_window
    from src.ui.help_window import get_help_window
    from src.ui.settings_tabs import SettingsTabBar, AnimatedStackedWidget
    from src.ui.reminder_window import get_reminder_window
    from src.core.reminder import get_reminder_manager
    from src.ui.splash_screen import SplashScreen
    from src.utils.logger import get_logger, log_info, log_error, log_debug, log_warning, log_exception
    from src.utils.history import add_translation_history
    from src.utils.theme import get_theme, get_scrollbar_style, get_lineedit_style, get_combobox_style, get_checkbox_style, get_spinbox_style, THEME_DISPLAY_NAMES
    from src.utils.hotkey_manager import get_hotkey_manager
    from src.utils.selection_blacklist import (
        normalize_blacklist_entries, normalize_exe, entries_for_config, get_active_blacklist_exes,
    )
    from src.utils.tts import (
        EDGE_TTS_VOICE_PRESETS, EDGE_TTS_RATE_SLIDER_MIN, EDGE_TTS_RATE_SLIDER_MAX,
        EDGE_TTS_VOLUME_SLIDER_MIN, EDGE_TTS_VOLUME_SLIDER_MAX,
        edge_percent_from_slider, parse_edge_percent_for_slider,
    )

_startup_log(f"模块导入总计: {(time.time() - _import_t0) * 1000:.0f}ms")

def _auto_start_exe_path() -> str:
    """当前生效的自启命令：打包版为 exe 路径，开发模式为 python + __main__.py。"""
    if getattr(sys, 'frozen', False):
        return sys.executable
    main_py = Path(__file__).parent.parent / "__main__.py"
    return f'"{sys.executable}" "{main_py}"'


def setup_auto_start(enable: bool):
    """设置开机自启（Windows）"""
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_id = APP_NAME.replace(" ", "")
        
        if enable:
            exe_path = _auto_start_exe_path()
            
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key, app_id, 0, winreg.REG_SZ, exe_path)
            winreg.CloseKey(key)
            return True
        else:
            try:
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
                winreg.DeleteValue(key, app_id)
                winreg.CloseKey(key)
            except FileNotFoundError:
                pass
            return True
    except Exception as e:
        log_error(f"设置开机自启失败: {e}")
        return False


def sync_auto_start_path():
    """开机自启自愈：auto_start 开启时，若注册表中的启动命令与当前
    不一致（用户替换/移动了 exe，或键值缺失），重写为当前路径，
    保证更换 exe 后开机自启不失效。"""
    try:
        if not get_config().get('startup.auto_start', False):
            return
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_id = APP_NAME.replace(" ", "")
        exe_path = _auto_start_exe_path()
        current = None
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                                 winreg.KEY_READ)
            try:
                current, _ = winreg.QueryValueEx(key, app_id)
            except FileNotFoundError:
                current = None
            winreg.CloseKey(key)
        except FileNotFoundError:
            current = None
        if current != exe_path:
            setup_auto_start(True)
    except Exception as e:
        log_error(f"开机自启自愈失败: {e}")


class _FitComboBox(QComboBox):
    """设置窗口专用下拉：封顶宽度 hint。

    QComboBox 默认 minimumSizeHint=最长选项宽度，英文选项很长时会把
    固定宽度的设置对话框撑爆（横向滚动条关闭→右侧裁切）。封顶后
    下拉仍随字段列伸展填充，中文观感不变。
    """
    _MIN_W = 220
    _HINT_W = 340

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        return QSize(min(s.width(), self._MIN_W), s.height())

    def sizeHint(self):
        s = super().sizeHint()
        return QSize(min(s.width(), self._HINT_W), s.height())


class _NoWheelComboBox(_FitComboBox):
    """服务商下拉：鼠标悬停滚轮不切换选项。

    滚设置页时指针常掠过下拉，QComboBox 默认会把滚轮当成换选项，
    极易误改服务商。关闭态忽略滚轮并向上冒泡（设置页继续滚动）；
    弹出列表打开时滚轮仍交给列表正常滚动。
    """

    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsDialog(QWidget):
    """设置对话框（无边框风格）"""

    def __init__(self):
        super().__init__()

        # 设置窗口对象名称，用于识别
        self.setObjectName("SettingsDialog")

        # 拖动状态
        self._is_dragging = False
        self._drag_start_pos: Optional[QPoint] = None
        self._drag_window_start_pos: Optional[QPoint] = None

        # 主题
        self._theme = get_theme()

        # 主题切换时立即刷新（否则切主题后设置窗口仍是旧样式）
        try:
            from .utils.theme import get_theme_manager
        except ImportError:
            from src.utils.theme import get_theme_manager
        get_theme_manager().theme_changed.connect(self.update_theme)

        # 语言切换：即时重设本窗口文案
        try:
            from .utils.i18n import get_i18n_manager
        except ImportError:
            from src.utils.i18n import get_i18n_manager
        get_i18n_manager().language_changed.connect(self.retranslate_ui)

        # 设置无边框窗口属性
        # 不常驻置顶：「始终置顶」设置只控制翻译窗口
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        # 用时置顶、切走降级：「始终置顶」设置只控制翻译窗口
        try:
            from .utils.window_front import install_activation_topmost
        except ImportError:
            from src.utils.window_front import install_activation_topmost
        install_activation_topmost(self)
        self._enable_windows_window_management()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(480, 620)
        self.resize(500, 680)

        # 任务栏图标
        self._set_window_icon()

        self._config = get_config()
        self._applied_theme_signature = None
        self._setup_ui()
        self._load_settings()

        # 应用主题
        self._apply_theme()
        # 居中显示

        self._center_window()


    def _enable_windows_window_management(self):
        """Windows Win32 样式：确保任务栏图标 + 系统快捷键"""
        try:
            if not __import__("sys").platform.startswith("win"):
                return
            import ctypes
            hwnd = int(self.winId())
            GWL_STYLE = -16
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
            WS_THICKFRAME = 0x00040000
            WS_MINIMIZEBOX = 0x00020000
            WS_MAXIMIZEBOX = 0x00010000
            WS_SYSMENU = 0x00080000
            new_style = style | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)
            SWP_NOSIZE = 0x0001
            SWP_NOMOVE = 0x0002
            SWP_NOZORDER = 0x0004
            SWP_NOACTIVATE = 0x0010
            SWP_FRAMECHANGED = 0x0020
            ctypes.windll.user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
            )
        except Exception:
            pass

    def _set_window_icon(self):
        """设置窗口图标（任务栏图标），Win32 API 兜底确保打包后可用"""
        import sys
        # 解析资源路径（兼容打包环境）
        if getattr(sys, 'frozen', False):
            base = Path(sys._MEIPASS)
        else:
            base = Path(__file__).parent.parent
        icon_png = base / "assets" / "icon.png"
        icon_ico = base / "assets" / "icon.ico"
        # Qt 层设置（开发模式通常够用）
        if icon_png.exists():
            from PyQt6.QtGui import QIcon
            self.setWindowIcon(QIcon(str(icon_png)))
        # Win32 API 兜底：直接加载 ICO 并设置 WM_SETICON
        try:
            import ctypes
            hwnd = int(self.winId())
            LR_LOADFROMFILE = 0x0010
            IMAGE_ICON = 1
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1
            hicon = None
            # 优先加载 ICO（包含多尺寸，任务栏效果最好）
            if icon_ico.exists():
                hicon = ctypes.windll.user32.LoadImageW(
                    None, str(icon_ico), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            # 回退到 PNG
            if not hicon and icon_png.exists():
                hicon = ctypes.windll.user32.LoadImageW(
                    None, str(icon_png), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            if hicon:
                ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
                ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)
        except Exception:
            pass


    def _center_window(self):
        """窗口居中显示"""
        screen = QApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            x = (screen_geo.width() - self.width()) // 2 + screen_geo.x()
            y = (screen_geo.height() - self.height()) // 2 + screen_geo.y()
            self.move(x, y)

    def _setup_ui(self):
        """设置UI（无边框风格）- 只创建控件，样式由 _apply_theme 设置"""
        # 主布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 内容容器
        self._content_frame = QFrame()
        self._content_frame.setObjectName("contentFrame")
        layout.addWidget(self._content_frame)

        # 添加阴影效果（统一 elevation 代币，颜色走主题）
        _T.apply_shadow(self._content_frame, _T.get_theme(), 'mid')

        # 内容布局
        content_layout = QVBoxLayout(self._content_frame)
        content_layout.setContentsMargins(12, 8, 12, 12)
        content_layout.setSpacing(12)

        # 标题栏
        self._title_bar = QFrame()
        self._title_bar.setObjectName("titleBar")
        self._title_bar.setFixedHeight(28)
        # 不设置整体光标，在 mouseMoveEvent 中动态控制

        title_layout = QHBoxLayout(self._title_bar)
        title_layout.setContentsMargins(8, 0, 8, 0)

        # 标题文字
        self._title_label = QLabel(t('设置'))
        self._title_label.setObjectName("titleLabel")
        title_layout.addWidget(self._title_label)
        title_layout.addStretch()

        # 关闭按钮
        self._close_btn = AnimatedButton("×")
        self._close_btn.setObjectName("closeBtn")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.clicked.connect(self.hide)
        title_layout.addWidget(self._close_btn)

        content_layout.addWidget(self._title_bar)

        # 分类 tab 栏（滑动指示条动画；页面切换动画见 AnimatedStackedWidget）
        self._tab_bar = SettingsTabBar()
        self._tab_label_keys = ['API', '外观', '快捷键', '划词', '功能', '通用']
        for _key in self._tab_label_keys:
            self._tab_bar.add_tab(t(_key))
        content_layout.addWidget(self._tab_bar)

        # 临时容器：各分组先在此构建，_setup_ui 末尾再按分类重父级到各自分页
        self._scroll_content = QWidget()
        scroll_layout = QVBoxLayout(self._scroll_content)
        scroll_layout.setSpacing(16)
        scroll_layout.setContentsMargins(8, 8, 8, 16)

        # 翻译 API 组（API 页第一类）
        self._api_group = QGroupBox(t('翻译 API'))
        api_layout = QFormLayout(self._api_group)
        api_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # 协议格式说明：此前界面无任何提示，用户易把 /chat/completions 全路径填进 Base URL
        self._api_format_hint_label = QLabel(t(_API_FORMAT_HINT))
        self._api_format_hint_label.setProperty("class", "hint")
        self._api_format_hint_label.setWordWrap(True)
        api_layout.addRow("", self._api_format_hint_label)

        # 服务商一键填入（只填 Base URL；Model 为空时才填推荐模型，不覆盖用户已填）
        self._provider_label = QLabel(t('服务商:'))
        self._provider_combo = _NoWheelComboBox()
        self._provider_combo.setMinimumHeight(32)
        self._provider_combo.setToolTip(t('选择后自动填入 Base URL；Model 为空时一并填入推荐模型'))
        self._fill_provider_combo()
        self._provider_combo.currentIndexChanged.connect(self._on_provider_picked)
        api_layout.addRow(self._provider_label, self._provider_combo)

        self._api_url_edit = QLineEdit()
        self._api_url_edit.setMinimumHeight(32)
        self._api_url_edit.setPlaceholderText("https://api.openai.com/v1")
        self._api_url_edit.setToolTip(t('OpenAI 兼容接口地址：填到 /v1 为止（智谱为 /api/paas/v4），不要带 /chat/completions'))
        self._api_url_label = QLabel("Base URL:")
        api_layout.addRow(self._api_url_label, self._api_url_edit)

        self._api_key_edit = QLineEdit()
        self._api_key_edit.setMinimumHeight(32)
        self._api_key_edit.setPlaceholderText("sk-...")
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setToolTip(t('服务商控制台申请的 API Key，仅保存在本地配置文件'))
        # 设置右侧边距，为眼睛按钮留出空间
        self._api_key_edit.setTextMargins(0, 0, 32, 0)
        self._api_key_label = QLabel("API Key:")
        
        # 创建眼睛按钮（作为 QAction 添加到输入框内部）
        self._api_key_toggle_action = QAction(self._api_key_edit)
        self._api_key_toggle_action.setIcon(self._get_eye_icon(False))  # 默认显示闭眼图标
        self._api_key_toggle_action.setToolTip(t('显示/隐藏 API Key'))
        self._api_key_toggle_action.triggered.connect(self._toggle_api_key_visibility)
        self._api_key_edit.addAction(self._api_key_toggle_action, QLineEdit.ActionPosition.TrailingPosition)
        
        api_layout.addRow(self._api_key_label, self._api_key_edit)

        self._model_edit = QLineEdit()
        self._model_edit.setMinimumHeight(32)
        self._model_edit.setPlaceholderText("gpt-4o-mini")
        self._model_edit.setToolTip(t('服务端模型名，如 gpt-4o-mini / deepseek-chat / qwen-plus；推荐 Instruct 模型'))
        self._model_label = QLabel("Model:")
        api_layout.addRow(self._model_label, self._model_edit)

        # 添加说明文字
        self._model_hint_label = QLabel(t('推荐使用Instruct模型，Thinking模型响应会比较慢'))
        self._model_hint_label.setProperty("class", "hint")
        self._model_hint_label.setWordWrap(True)
        api_layout.addRow("", self._model_hint_label)

        # 连接测试（翻译 API）：用当前表单值发最小请求，无需先保存
        self._api_test_btn = AnimatedButton(t('测试连接'))
        self._api_test_btn.setObjectName("apiTestBtn")
        self._api_test_btn.setMinimumHeight(32)
        self._api_test_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._api_test_btn.setToolTip(t('用当前填写的 Base URL / API Key / Model 发一条最小请求，验证翻译 API 是否可用（无需先保存）'))
        self._api_test_btn.clicked.connect(self._on_test_translate_api)
        self._api_test_label = QLabel(t('连接测试:'))
        api_layout.addRow(self._api_test_label, self._api_test_btn)
        self._api_test_worker = None
        self._api_test_base = ''

        # 识图翻译 API 组（API 页第二类）
        self._vision_group = QGroupBox(t('识图翻译 API'))
        vision_layout = QFormLayout(self._vision_group)
        vision_layout.setSpacing(10)
        vision_layout.setContentsMargins(12, 20, 12, 12)
        vision_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # 识图模型设置
        self._vision_shared_check = QCheckBox(t('识图模型与翻译模型相同'))
        self._vision_shared_check.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._vision_shared_check.toggled.connect(self._on_vision_shared_toggled)
        vision_layout.addRow(self._vision_shared_check)
        self._vision_provider_label = QLabel(t('识图服务商:'))
        self._vision_provider_combo = _NoWheelComboBox()
        self._vision_provider_combo.setMinimumHeight(32)
        self._vision_provider_combo.setToolTip(t('选择后自动填入识图 Base URL；识图模型为空时填入推荐多模态模型'))
        self._fill_vision_provider_combo()
        self._vision_provider_combo.currentIndexChanged.connect(self._on_vision_provider_picked)
        vision_layout.addRow(self._vision_provider_label, self._vision_provider_combo)

        self._vision_hint_label = QLabel(
            t('取消勾选后可独立配置识图模型的 Base URL、API Key 与 Model；在翻译窗口原文框粘贴图片后，点「翻译/润色/总结」会先识别图片文字。')
        )
        self._vision_hint_label.setProperty("class", "hint")
        self._vision_hint_label.setWordWrap(True)
        vision_layout.addRow("", self._vision_hint_label)

        self._vision_api_url_edit = QLineEdit()
        self._vision_api_url_edit.setMinimumHeight(32)
        self._vision_api_url_edit.setPlaceholderText("https://api.openai.com/v1")
        self._vision_api_url_label = QLabel(t('识图 Base URL:'))
        vision_layout.addRow(self._vision_api_url_label, self._vision_api_url_edit)

        self._vision_api_key_edit = QLineEdit()
        self._vision_api_key_edit.setMinimumHeight(32)
        self._vision_api_key_edit.setPlaceholderText("sk-...")
        self._vision_api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._vision_api_key_toggle_action = self._attach_key_eye(self._vision_api_key_edit)
        self._vision_api_key_label = QLabel(t('识图 API Key:'))
        vision_layout.addRow(self._vision_api_key_label, self._vision_api_key_edit)

        self._vision_model_edit = QLineEdit()
        self._vision_model_edit.setMinimumHeight(32)
        self._vision_model_edit.setPlaceholderText(t('如 qwen-vl-plus'))
        self._vision_model_label = QLabel(t('识图模型:'))
        self._vision_api_url_edit.setToolTip(t('识图接口同为 OpenAI 兼容格式，且模型必须支持图片输入（image_url）'))
        self._vision_model_edit.setToolTip(t('需为多模态模型，如 qwen-vl-plus / glm-4v-flash / gpt-4o'))
        vision_layout.addRow(self._vision_model_label, self._vision_model_edit)

        # 识图连接测试：共用勾选时测翻译配置的多模态能力，否则测独立识图配置
        self._vision_test_btn = AnimatedButton(t('测试连接'))
        self._vision_test_btn.setObjectName("visionApiTestBtn")
        self._vision_test_btn.setMinimumHeight(32)
        self._vision_test_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._vision_test_btn.setToolTip(t('用当前识图配置（勾选共用时为翻译配置）发一条带 1×1 图片的最小请求，验证端点与模型是否支持识图（无需先保存）'))
        self._vision_test_btn.clicked.connect(self._on_test_vision_api)
        self._vision_test_label = QLabel(t('识图连接测试:'))
        vision_layout.addRow(self._vision_test_label, self._vision_test_btn)
        self._vision_test_worker = None
        self._vision_test_base = ''
        self._vision_test_model = ''

        self._no_proxy_edit = QLineEdit()
        self._no_proxy_edit.setMinimumHeight(32)
        self._no_proxy_edit.setPlaceholderText("localhost,127.0.0.1")
        self._no_proxy_label = QLabel("No Proxy:")
        api_layout.addRow(self._no_proxy_label, self._no_proxy_edit)

        # 语种检测组（功能页）
        self._lang_detect_group = QGroupBox(t('语种检测'))
        ld_layout = QFormLayout(self._lang_detect_group)
        ld_layout.setSpacing(10)
        ld_layout.setContentsMargins(12, 20, 12, 12)
        ld_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._lang_detect_combo = _FitComboBox()
        self._lang_detect_combo.setMinimumHeight(32)
        _lang_items = (
            (t('百度'), "baidu"),
            ("Google", "google"),
            ("Bing", "bing"),
            (t('本地'), "local"),
        )
        for lab, val in _lang_items:
            self._lang_detect_combo.addItem(lab, val)
        self._lang_detect_label = QLabel(t('语种检测:'))
        ld_layout.addRow(self._lang_detect_label, self._lang_detect_combo)

        self._lang_detect_hint_label = QLabel(
            t('任一网关请求失败或解析不到语言时，会自动回退使用本地检测。')
        )
        self._lang_detect_hint_label.setProperty("class", "hint")
        self._lang_detect_hint_label.setWordWrap(True)
        ld_layout.addRow("", self._lang_detect_hint_label)

        scroll_layout.addWidget(self._api_group)
        scroll_layout.addWidget(self._vision_group)
        scroll_layout.addWidget(self._lang_detect_group)

        # 外观设置组
        self._theme_group = QGroupBox(t('外观设置'))
        theme_layout = QFormLayout(self._theme_group)
        theme_layout.setSpacing(10)
        theme_layout.setContentsMargins(12, 20, 12, 12)
        theme_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # 主题选择下拉框（使用 THEME_DISPLAY_NAMES 填充）
        self._theme_keys = list(THEME_DISPLAY_NAMES.keys())
        self._popup_style_combo = _FitComboBox()
        self._popup_style_combo.addItems([t(v) for v in THEME_DISPLAY_NAMES.values()])
        self._popup_style_combo.setMinimumHeight(32)
        self._popup_style_label = QLabel(t('窗口样式:'))
        theme_layout.addRow(self._popup_style_label, self._popup_style_combo)

        # 界面语言（即时生效）：跟随系统 / 中文 / English
        # 中文/English 以各自母语显示（不翻译），仅「跟随系统」走 t()
        self._language_combo = _FitComboBox()
        self._language_combo.addItem(t('跟随系统'), 'system')
        self._language_combo.addItem('中文', 'zh')
        self._language_combo.addItem('English', 'en')
        self._language_combo.setMinimumHeight(32)
        self._language_label = QLabel(t('界面语言:'))
        theme_layout.addRow(self._language_label, self._language_combo)
        self._language_combo.currentIndexChanged.connect(self._on_language_combo_changed)

        # 自定义主题：强调色选择器
        self._custom_accent = '#007AFF'
        self._accent_color_btn = AnimatedButton()
        self._accent_color_btn.setFixedSize(80, 32)
        self._accent_color_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._accent_color_btn.clicked.connect(self._pick_accent_color)
        self._accent_color_label = QLabel(t('强调色:'))
        theme_layout.addRow(self._accent_color_label, self._accent_color_btn)

        # 自定义主题：背景色选择器
        self._custom_bg = '#2d2d2d'
        self._bg_color_btn = AnimatedButton()
        self._bg_color_btn.setFixedSize(80, 32)
        self._bg_color_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._bg_color_btn.clicked.connect(self._pick_bg_color)
        self._bg_color_label = QLabel(t('背景色:'))
        theme_layout.addRow(self._bg_color_label, self._bg_color_btn)

        # 根据当前选择控制颜色选择器可见性
        self._popup_style_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        self._update_custom_color_visibility()

        scroll_layout.addWidget(self._theme_group)

        # 字体设置组
        self._font_group = QGroupBox(t('字体设置'))
        font_layout = QFormLayout(self._font_group)
        font_layout.setSpacing(10)
        font_layout.setContentsMargins(12, 20, 12, 12)
        font_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._font_size_spin = StyledSpinBox()
        self._font_size_spin.setRange(10, 24)
        self._font_size_spin.setValue(14)
        self._font_size_spin.setMinimumHeight(32)
        self._font_size_spin.setSuffix(" px")
        self._font_size_label = QLabel(t('字体大小:'))
        font_layout.addRow(self._font_size_label, self._font_size_spin)

        # 行距（原文/译文框）：1.0 密排 ~ 1.8 宽松，默认 1.4 舒适档
        self._line_height_combo = QComboBox()
        self._line_height_combo.setMinimumHeight(32)
        self._line_height_combo.setToolTip(t('原文/译文框的行距倍数'))
        self._fill_line_height_combo()
        self._line_height_label = QLabel(t('行距:'))
        font_layout.addRow(self._line_height_label, self._line_height_combo)

        scroll_layout.addWidget(self._font_group)

        # 快捷键设置组
        self._hotkey_group = QGroupBox(t('快捷键设置'))
        hotkey_layout = QFormLayout(self._hotkey_group)
        hotkey_layout.setSpacing(10)
        hotkey_layout.setContentsMargins(12, 20, 12, 12)
        hotkey_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # 翻译窗口快捷键按钮
        self._hotkey_btn = AnimatedButton("Ctrl+O")
        self._hotkey_btn.setObjectName("hotkeyBtn")
        self._hotkey_btn.setMinimumHeight(32)
        self._hotkey_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._hotkey_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._hotkey_btn.setAutoDefault(False)
        self._hotkey_btn.setDefault(False)
        self._hotkey_label = QLabel(t('唤醒翻译窗口:'))
        self._hotkey_row, self._hotkey_clear_btn = self._create_hotkey_row(self._hotkey_btn)
        hotkey_layout.addRow(self._hotkey_label, self._hotkey_row)

        # 写作快捷键按钮
        self._writing_hotkey_btn = AnimatedButton("Ctrl+I")
        self._writing_hotkey_btn.setObjectName("hotkeyBtn2")
        self._writing_hotkey_btn.setMinimumHeight(32)
        self._writing_hotkey_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._writing_hotkey_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._writing_hotkey_btn.setAutoDefault(False)
        self._writing_hotkey_btn.setDefault(False)
        self._writing_hotkey_label = QLabel(t('划词写作:'))
        self._writing_hotkey_row, self._writing_hotkey_clear_btn = self._create_hotkey_row(
            self._writing_hotkey_btn
        )
        hotkey_layout.addRow(self._writing_hotkey_label, self._writing_hotkey_row)

        self._selection_translate_hotkey_btn = AnimatedButton("Ctrl+`")
        self._selection_translate_hotkey_btn.setObjectName("hotkeyBtn3")
        self._selection_translate_hotkey_btn.setMinimumHeight(32)
        self._selection_translate_hotkey_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._selection_translate_hotkey_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._selection_translate_hotkey_btn.setAutoDefault(False)
        self._selection_translate_hotkey_btn.setDefault(False)
        self._selection_translate_hotkey_label = QLabel(t('选中翻译:'))
        self._selection_translate_hotkey_row, self._selection_translate_hotkey_clear_btn = (
            self._create_hotkey_row(self._selection_translate_hotkey_btn)
        )
        hotkey_layout.addRow(self._selection_translate_hotkey_label, self._selection_translate_hotkey_row)

        self._ai_chat_hotkey_btn = AnimatedButton("Ctrl+Shift+P")
        self._ai_chat_hotkey_btn.setObjectName("hotkeyBtn4")
        self._ai_chat_hotkey_btn.setMinimumHeight(32)
        self._ai_chat_hotkey_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._ai_chat_hotkey_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ai_chat_hotkey_btn.setAutoDefault(False)
        self._ai_chat_hotkey_btn.setDefault(False)
        self._ai_chat_hotkey_label = QLabel(t('AI 对话:'))
        self._ai_chat_hotkey_row, self._ai_chat_hotkey_clear_btn = (
            self._create_hotkey_row(self._ai_chat_hotkey_btn)
        )
        hotkey_layout.addRow(self._ai_chat_hotkey_label, self._ai_chat_hotkey_row)

        # 快捷键提示文字
        self._hotkey_hint_label = QLabel(t('点击按钮后按下新的快捷键组合，点击 × 可清除'))
        self._hotkey_hint_label.setProperty("class", "hint")
        self._hotkey_hint_label.setWordWrap(True)
        hotkey_layout.addRow("", self._hotkey_hint_label)

        # 存储当前快捷键值
        self._hotkey_value = "Ctrl+O"
        self._writing_hotkey_value = "Ctrl+I"
        self._selection_translate_hotkey_value = "Ctrl+`"
        self._ai_chat_hotkey_value = "Ctrl+Shift+P"

        # 监听按钮点击
        self._hotkey_btn.clicked.connect(lambda: self._start_hotkey_capture("translator"))
        self._writing_hotkey_btn.clicked.connect(lambda: self._start_hotkey_capture("writing"))
        self._selection_translate_hotkey_btn.clicked.connect(
            lambda: self._start_hotkey_capture("selection_translate")
        )
        self._ai_chat_hotkey_btn.clicked.connect(
            lambda: self._start_hotkey_capture("ai_chat")
        )
        self._hotkey_clear_btn.clicked.connect(lambda: self._clear_hotkey("translator"))
        self._writing_hotkey_clear_btn.clicked.connect(lambda: self._clear_hotkey("writing"))
        self._selection_translate_hotkey_clear_btn.clicked.connect(
            lambda: self._clear_hotkey("selection_translate")
        )
        self._ai_chat_hotkey_clear_btn.clicked.connect(
            lambda: self._clear_hotkey("ai_chat")
        )

        scroll_layout.addWidget(self._hotkey_group)

        # 划词黑名单
        self._blacklist_group = QGroupBox(t('划词黑名单'))
        blacklist_outer = QVBoxLayout(self._blacklist_group)
        blacklist_outer.setSpacing(8)
        blacklist_outer.setContentsMargins(12, 20, 12, 12)

        self._blacklist_hint_label = QLabel(
            t('左侧为划词黑名单（这些程序中不显示划词图标）；点击 → 移出后出现在右侧，可从右侧点击 ← 重新加入黑名单。进程名可在任务管理器「详细信息」中查看。')
        )
        self._blacklist_hint_label.setProperty("class", "hint")
        self._blacklist_hint_label.setWordWrap(True)
        blacklist_outer.addWidget(self._blacklist_hint_label)

        panels_row = QHBoxLayout()
        panels_row.setSpacing(12)

        # 左侧：黑名单
        left_panel = QVBoxLayout()
        left_panel.setSpacing(6)
        self._blacklist_left_title = QLabel(t('黑名单'))
        self._blacklist_left_title.setProperty("class", "blacklistPanelTitle")
        left_panel.addWidget(self._blacklist_left_title)

        self._blacklist_active_host = QWidget()
        self._blacklist_active_layout = QVBoxLayout(self._blacklist_active_host)
        self._blacklist_active_layout.setContentsMargins(0, 0, 0, 0)
        self._blacklist_active_layout.setSpacing(4)

        self._blacklist_active_scroll = QScrollArea()
        attach_scroll_fade(self._blacklist_active_scroll)
        self._blacklist_active_scroll.setWidgetResizable(True)
        self._blacklist_active_scroll.setFrameShape(QFrame.Shape.StyledPanel)
        self._blacklist_active_scroll.setMinimumHeight(160)
        self._blacklist_active_scroll.setMaximumHeight(200)
        self._blacklist_active_scroll.setWidget(self._blacklist_active_host)
        left_panel.addWidget(self._blacklist_active_scroll)

        # 右侧：已移出
        right_panel = QVBoxLayout()
        right_panel.setSpacing(6)
        self._blacklist_right_title = QLabel(t('已移出黑名单'))
        self._blacklist_right_title.setProperty("class", "blacklistPanelTitle")
        right_panel.addWidget(self._blacklist_right_title)

        self._blacklist_inactive_host = QWidget()
        self._blacklist_inactive_layout = QVBoxLayout(self._blacklist_inactive_host)
        self._blacklist_inactive_layout.setContentsMargins(0, 0, 0, 0)
        self._blacklist_inactive_layout.setSpacing(4)

        self._blacklist_inactive_scroll = QScrollArea()
        attach_scroll_fade(self._blacklist_inactive_scroll)
        self._blacklist_inactive_scroll.setWidgetResizable(True)
        self._blacklist_inactive_scroll.setFrameShape(QFrame.Shape.StyledPanel)
        self._blacklist_inactive_scroll.setMinimumHeight(160)
        self._blacklist_inactive_scroll.setMaximumHeight(200)
        self._blacklist_inactive_scroll.setWidget(self._blacklist_inactive_host)
        right_panel.addWidget(self._blacklist_inactive_scroll)

        panels_row.addLayout(left_panel, 1)
        panels_row.addLayout(right_panel, 1)
        blacklist_outer.addLayout(panels_row)

        add_row = QWidget()
        add_layout = QHBoxLayout(add_row)
        add_layout.setContentsMargins(0, 0, 0, 0)
        add_layout.setSpacing(8)
        self._blacklist_app_edit = QLineEdit()
        self._blacklist_app_edit.setPlaceholderText(t('应用名称'))
        self._blacklist_app_edit.setMinimumHeight(32)
        self._blacklist_exe_edit = QLineEdit()
        self._blacklist_exe_edit.setPlaceholderText(t('进程名，如 notepad.exe'))
        self._blacklist_exe_edit.setMinimumHeight(32)
        self._blacklist_add_btn = AnimatedButton(t('添加'))
        self._blacklist_add_btn.setObjectName("blacklistAddBtn")
        self._blacklist_add_btn.setMinimumHeight(32)
        self._blacklist_add_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._blacklist_add_btn.clicked.connect(self._on_add_blacklist_entry)
        add_layout.addWidget(self._blacklist_app_edit, 2)
        add_layout.addWidget(self._blacklist_exe_edit, 2)
        add_layout.addWidget(self._blacklist_add_btn, 0)
        blacklist_outer.addWidget(add_row)

        self._blacklist_entries = []
        scroll_layout.addWidget(self._blacklist_group)

        # 划词工具栏设置组
        self._toolbar_group = QGroupBox(t('划词工具栏'))
        toolbar_layout = QFormLayout(self._toolbar_group)
        toolbar_layout.setSpacing(10)
        toolbar_layout.setContentsMargins(12, 20, 12, 12)
        toolbar_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._trigger_mode_combo = _FitComboBox()
        self._trigger_mode_combo.setMinimumHeight(32)
        self._trigger_mode_combo.addItem(t('悬浮工具栏（翻译/润色/总结/AI对话/自定义）'), "toolbar")
        self._trigger_mode_combo.addItem(t('翻译图标按钮（经典模式）'), "button")
        self._trigger_mode_label = QLabel(t('划词触发方式:'))
        toolbar_layout.addRow(self._trigger_mode_label, self._trigger_mode_combo)

        ext_btn_row = QHBoxLayout()
        ext_btn_row.setSpacing(4)
        self._open_actions_dir_btn = AnimatedButton(t('打开自定义功能目录'))
        self._open_actions_dir_btn.setMinimumHeight(30)
        self._open_actions_dir_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._open_actions_dir_btn.clicked.connect(self._on_open_actions_dir)
        ext_btn_row.addWidget(self._open_actions_dir_btn)

        self._open_skills_dir_btn = AnimatedButton(t('打开技能目录'))
        self._open_skills_dir_btn.setMinimumHeight(30)
        self._open_skills_dir_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._open_skills_dir_btn.clicked.connect(self._on_open_skills_dir)
        ext_btn_row.addWidget(self._open_skills_dir_btn)

        self._open_mcp_cfg_btn = AnimatedButton(t('打开 MCP 配置'))
        self._open_mcp_cfg_btn.setMinimumHeight(30)
        self._open_mcp_cfg_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._open_mcp_cfg_btn.clicked.connect(self._on_open_mcp_config)
        ext_btn_row.addWidget(self._open_mcp_cfg_btn)
        ext_btn_row.addStretch()
        toolbar_layout.addRow(ext_btn_row)

        # 高级：actions/ 目录 .py 扩展勾选区（_load_settings 中根据目录动态重建）
        self._action_checks_box = QWidget()
        self._action_checks_layout = QVBoxLayout(self._action_checks_box)
        self._action_checks_layout.setContentsMargins(0, 0, 0, 0)
        self._action_checks_layout.setSpacing(4)
        toolbar_layout.addRow("", self._action_checks_box)

        scroll_layout.addWidget(self._toolbar_group)

        # AI 对话设置组
        self._chat_group = QGroupBox(t('AI 对话'))
        chat_layout = QVBoxLayout(self._chat_group)
        chat_layout.setSpacing(8)
        chat_layout.setContentsMargins(12, 20, 12, 12)

        # 共用 API 勾选框（全宽，与其他设置组风格一致）
        self._chat_shared_api_check = QCheckBox(t('与翻译共用 API 配置'))
        self._chat_shared_api_check.setChecked(True)
        self._chat_shared_api_check.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._chat_shared_api_check.toggled.connect(self._on_chat_shared_api_toggled)
        chat_layout.addWidget(self._chat_shared_api_check)

        self._chat_shared_api_hint_label = QLabel(
            t('取消后可使用独立于翻译功能的 API Key、Base URL、Model 和 Timeout')
        )
        self._chat_shared_api_hint_label.setProperty("class", "checkbox-hint")
        self._chat_shared_api_hint_label.setWordWrap(True)
        chat_layout.addWidget(self._chat_shared_api_hint_label)

        # 模型上下文长度（行内标签 + 输入框）
        ctx_row = QHBoxLayout()
        ctx_row.setSpacing(8)
        ctx_label = QLabel(t('模型上下文长度:'))
        self._ctx_label = ctx_label
        self._ctx_limit_spin = StyledSpinBox()
        self._ctx_limit_spin.setMinimumHeight(32)
        self._ctx_limit_spin.setRange(4096, 1048576)
        self._ctx_limit_spin.setSingleStep(1024)
        self._ctx_limit_spin.setSuffix(" tokens")
        ctx_row.addWidget(ctx_label)
        ctx_row.addWidget(self._ctx_limit_spin, 1)
        ctx_row.addStretch(3)
        chat_layout.addLayout(ctx_row)

        # 上下文长度说明
        self._chat_hint_label = QLabel(
            t('对话历史不限条数；超过约 70% 上下文窗口时，自动按开源摘要缓冲策略\n（LangChain ConversationSummaryBufferMemory 模式）压缩较早对话为摘要，最近消息原文保留。')
        )
        self._chat_hint_label.setProperty("class", "hint")
        self._chat_hint_label.setWordWrap(True)
        chat_layout.addWidget(self._chat_hint_label)

        # --- AI 对话独立 API 字段（勾选"共用"时隐藏） ---
        self._chat_api_form_widget = QWidget()
        self._chat_api_form_widget.setObjectName("chatApiFormWidget")
        self._chat_api_form_widget.setAutoFillBackground(False)
        # 必须带 ID 选择器：无选择器 QSS 在样式链合并时会误匹配
        # 兄弟/后代控件（如弹层气泡），把背景覆盖成 transparent
        self._chat_api_form_widget.setStyleSheet(
            "#chatApiFormWidget { background: transparent; }")
        chat_api_form = QFormLayout(self._chat_api_form_widget)
        chat_api_form.setSpacing(10)
        chat_api_form.setContentsMargins(0, 4, 0, 0)
        chat_api_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._chat_provider_label = QLabel(t('服务商:'))
        self._chat_provider_combo = _NoWheelComboBox()
        self._chat_provider_combo.setMinimumHeight(32)
        self._chat_provider_combo.setToolTip(t('选择后自动填入 Base URL；Model 为空时一并填入推荐模型'))
        self._fill_chat_provider_combo()
        self._chat_provider_combo.currentIndexChanged.connect(self._on_chat_provider_picked)
        chat_api_form.addRow(self._chat_provider_label, self._chat_provider_combo)

        self._chat_api_key_edit = QLineEdit()
        self._chat_api_key_edit.setMinimumHeight(32)
        self._chat_api_key_edit.setPlaceholderText("sk-...")
        self._chat_api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._chat_api_key_edit.setTextMargins(0, 0, 32, 0)
        self._chat_api_key_toggle_action = self._attach_key_eye(self._chat_api_key_edit)
        self._chat_api_key_label = QLabel("API Key:")
        chat_api_form.addRow(self._chat_api_key_label, self._chat_api_key_edit)

        self._chat_api_url_edit = QLineEdit()
        self._chat_api_url_edit.setMinimumHeight(32)
        self._chat_api_url_edit.setPlaceholderText("https://api.openai.com/v1")
        self._chat_api_url_label = QLabel("Base URL:")
        chat_api_form.addRow(self._chat_api_url_label, self._chat_api_url_edit)

        self._chat_model_edit = QLineEdit()
        self._chat_model_edit.setMinimumHeight(32)
        self._chat_model_edit.setPlaceholderText("gpt-4o-mini")
        self._chat_model_label = QLabel("Model:")
        chat_api_form.addRow(self._chat_model_label, self._chat_model_edit)

        self._chat_timeout_spin = StyledSpinBox()
        self._chat_timeout_spin.setMinimumHeight(32)
        self._chat_timeout_spin.setRange(10, 600)
        self._chat_timeout_spin.setValue(60)
        self._chat_timeout_spin.setSuffix(t(' 秒'))
        self._chat_timeout_label = QLabel("Timeout:")
        chat_api_form.addRow(self._chat_timeout_label, self._chat_timeout_spin)

        self._chat_api_test_btn = AnimatedButton(t('测试连接'))
        self._chat_api_test_btn.setObjectName("chatApiTestBtn")
        self._chat_api_test_btn.setMinimumHeight(32)
        self._chat_api_test_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._chat_api_test_btn.setToolTip(t('发送一条最小请求验证此 API 是否可用，通过后自动更新模型上下文长度'))
        self._chat_api_test_btn.clicked.connect(self._on_test_chat_api)
        chat_api_form.addRow(t('连接测试:'), self._chat_api_test_btn)
        self._chat_api_test_worker = None

        chat_layout.addWidget(self._chat_api_form_widget)
        self._on_chat_shared_api_toggled(True)

        scroll_layout.addWidget(self._chat_group)

        # 写作设置组
        self._writing_group = QGroupBox(t('写作设置'))
        writing_layout = QVBoxLayout(self._writing_group)
        writing_layout.setSpacing(8)
        writing_layout.setContentsMargins(12, 20, 12, 12)

        self._keep_original_check = QCheckBox(t('保留原文'))
        self._keep_original_check.toggled.connect(self._on_checkbox_toggled)
        writing_layout.addWidget(self._keep_original_check)

        # 添加说明文字
        self._writing_hint_label = QLabel(t('勾选后，写作时会在原文下方另起一行插入翻译结果'))
        self._writing_hint_label.setProperty("class", "checkbox-hint")
        self._writing_hint_label.setWordWrap(True)
        writing_layout.addWidget(self._writing_hint_label)

        # 换行快捷键选择
        newline_layout = QHBoxLayout()
        newline_layout.setContentsMargins(28, 0, 0, 0)
        self._newline_hotkey_label = QLabel(t('换行快捷键:'))
        self._newline_hotkey_combo = _FitComboBox()
        self._newline_hotkey_combo.addItems(["enter", "shift+enter", "ctrl+enter"])
        self._newline_hotkey_combo.setMinimumHeight(32)
        newline_layout.addWidget(self._newline_hotkey_label)
        newline_layout.addWidget(self._newline_hotkey_combo)
        newline_layout.addStretch()
        writing_layout.addLayout(newline_layout)

        # 动画输入勾选
        self._animation_check = QCheckBox(t('动画输入（逐字输入效果）'))
        self._animation_check.toggled.connect(self._on_checkbox_toggled)
        writing_layout.addWidget(self._animation_check)

        scroll_layout.addWidget(self._writing_group)

        # 润色设置组
        self._polishing_group = QGroupBox(t('润色设置'))
        polishing_layout = QVBoxLayout(self._polishing_group)
        polishing_layout.setSpacing(8)
        polishing_layout.setContentsMargins(12, 20, 12, 12)

        self._polishing_show_diff_check = QCheckBox(t('显示润色差异'))
        self._polishing_show_diff_check.toggled.connect(self._on_checkbox_toggled)
        polishing_layout.addWidget(self._polishing_show_diff_check)

        # 添加说明文字
        self._polishing_show_diff_hint_label = QLabel(t('勾选后，润色完成时将对原文与结果做词/短语级比对：浅红为删除片段，浅绿为新增片段'))
        self._polishing_show_diff_hint_label.setProperty("class", "checkbox-hint")
        self._polishing_show_diff_hint_label.setWordWrap(True)
        polishing_layout.addWidget(self._polishing_show_diff_hint_label)

        scroll_layout.addWidget(self._polishing_group)

        # 翻译窗口设置组
        self._translator_window_group = QGroupBox(t('翻译窗口设置'))
        translator_window_layout = QVBoxLayout(self._translator_window_group)
        translator_window_layout.setSpacing(8)
        translator_window_layout.setContentsMargins(12, 20, 12, 12)

        self._fixed_height_check = QCheckBox(t('固定窗口高度'))
        self._fixed_height_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._fixed_height_check)

        # 添加说明文字
        self._fixed_height_hint_label = QLabel(t('勾选后，原文框固定180px，译文框固定360px，不随内容自动调整'))
        self._fixed_height_hint_label.setProperty("class", "checkbox-hint")
        self._fixed_height_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._fixed_height_hint_label)

        # 记忆窗口大小勾选框
        self._remember_size_check = QCheckBox(t('固定窗口大小（上一次调整的大小）'))
        self._remember_size_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._remember_size_check)

        # 添加说明文字
        self._remember_size_hint_label = QLabel(t('勾选后，翻译窗口会记住用户最后一次手动调整的大小，下次唤醒时恢复'))
        self._remember_size_hint_label.setProperty("class", "checkbox-hint")
        self._remember_size_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._remember_size_hint_label)

        # 记忆窗口位置勾选框
        self._remember_position_check = QCheckBox(t('记忆窗口位置'))
        self._remember_position_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._remember_position_check)

        # 添加说明文字
        self._remember_position_hint_label = QLabel(t('勾选后，翻译窗口会记住上次关闭时的位置。程序重启后位置重置'))
        self._remember_position_hint_label.setProperty("class", "checkbox-hint")
        self._remember_position_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._remember_position_hint_label)

        # 始终置顶勾选框
        self._always_on_top_check = QCheckBox(t('始终置顶'))
        self._always_on_top_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._always_on_top_check)

        # 添加说明文字
        self._always_on_top_hint_label = QLabel(t('勾选后，翻译窗口始终显示在所有窗口最上层。不勾选时，窗口可被其他窗口覆盖，通过快捷键、双击托盘图标或点击任务栏图标可重新唤醒'))
        self._always_on_top_hint_label.setProperty("class", "checkbox-hint")
        self._always_on_top_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._always_on_top_hint_label)

        # 划词查词勾选框（应用内：翻译窗口原文/译文框）
        self._word_popup_check = QCheckBox(t('启用划词查词（应用内）'))
        self._word_popup_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._word_popup_check)

        self._word_popup_hint_label = QLabel(t('勾选后，在原文框或译文框中选中单个英文单词时，自动弹出单词释义和发音弹窗'))
        self._word_popup_hint_label.setProperty("class", "checkbox-hint")
        self._word_popup_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._word_popup_hint_label)

        # 划词查词勾选框（应用外：桌面任意位置）
        self._word_popup_global_check = QCheckBox(t('启用划词查词（应用外）'))
        self._word_popup_global_check.toggled.connect(self._on_checkbox_toggled)
        translator_window_layout.addWidget(self._word_popup_global_check)

        self._word_popup_global_hint_label = QLabel(t('勾选后，在翻译窗口外的桌面任意位置（如浏览器、文档）选中单个英文单词时，自动弹出单词释义和发音弹窗'))
        self._word_popup_global_hint_label.setProperty("class", "checkbox-hint")
        self._word_popup_global_hint_label.setWordWrap(True)
        translator_window_layout.addWidget(self._word_popup_global_hint_label)

        scroll_layout.addWidget(self._translator_window_group)

        # 朗读 TTS 设置
        self._tts_group = QGroupBox(t('朗读 (TTS)'))
        tts_layout = QFormLayout(self._tts_group)
        tts_layout.setSpacing(10)
        tts_layout.setContentsMargins(12, 20, 12, 12)
        tts_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self._tts_provider_combo = _FitComboBox()
        self._tts_provider_combo.addItems([t('系统语音 (离线)'), t('Microsoft Edge 在线')])
        self._tts_provider_combo.setMinimumHeight(32)
        self._tts_provider_combo.currentIndexChanged.connect(
            lambda _i: self._update_tts_edge_controls_enabled()
        )

        self._tts_edge_voice_combo = _FitComboBox()
        self._tts_edge_voice_combo.setMinimumHeight(32)

        self._tts_rate_slider = QSlider(Qt.Orientation.Horizontal)
        self._tts_rate_slider.setRange(EDGE_TTS_RATE_SLIDER_MIN, EDGE_TTS_RATE_SLIDER_MAX)
        self._tts_rate_slider.setSingleStep(5)
        self._tts_rate_slider.setPageStep(10)
        self._tts_rate_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._tts_rate_slider.setTickInterval(25)
        self._tts_rate_value_label = QLabel("+0%")
        self._tts_rate_value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._tts_rate_value_label.setFixedWidth(46)
        self._tts_rate_slider.valueChanged.connect(self._on_tts_rate_slider_changed)
        _rate_row = QWidget()
        _rate_layout = QHBoxLayout(_rate_row)
        _rate_layout.setContentsMargins(0, 2, 0, 2)
        _rate_layout.setSpacing(8)
        _rate_layout.addWidget(self._tts_rate_slider, 1)
        _rate_layout.addWidget(self._tts_rate_value_label)

        self._tts_volume_slider = QSlider(Qt.Orientation.Horizontal)
        self._tts_volume_slider.setRange(EDGE_TTS_VOLUME_SLIDER_MIN, EDGE_TTS_VOLUME_SLIDER_MAX)
        self._tts_volume_slider.setSingleStep(5)
        self._tts_volume_slider.setPageStep(10)
        self._tts_volume_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._tts_volume_slider.setTickInterval(25)
        self._tts_volume_value_label = QLabel("+0%")
        self._tts_volume_value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._tts_volume_value_label.setFixedWidth(46)
        self._tts_volume_slider.valueChanged.connect(self._on_tts_volume_slider_changed)
        _vol_row = QWidget()
        _vol_layout = QHBoxLayout(_vol_row)
        _vol_layout.setContentsMargins(0, 2, 0, 2)
        _vol_layout.setSpacing(8)
        _vol_layout.addWidget(self._tts_volume_slider, 1)
        _vol_layout.addWidget(self._tts_volume_value_label)

        self._tts_engine_label = QLabel(t('引擎:'))
        self._tts_voice_label = QLabel(t('Edge 音色:'))
        self._tts_rate_label = QLabel(t('语速:'))
        self._tts_volume_label = QLabel(t('音量:'))
        tts_layout.addRow(self._tts_engine_label, self._tts_provider_combo)
        tts_layout.addRow(self._tts_voice_label, self._tts_edge_voice_combo)
        tts_layout.addRow(self._tts_rate_label, _rate_row)
        tts_layout.addRow(self._tts_volume_label, _vol_row)
        self._tts_hint_label = QLabel(
            t('Edge tts需联网，使用神经网络朗读；合成或播放失败时会自动改用系统语音。')
        )
        self._tts_hint_label.setProperty("class", "checkbox-hint")
        self._tts_hint_label.setWordWrap(True)
        tts_layout.addRow("", self._tts_hint_label)
        self._update_tts_edge_controls_enabled()
        scroll_layout.addWidget(self._tts_group)

        # 系统设置组
        self._sys_group = QGroupBox(t('系统设置'))
        sys_layout = QVBoxLayout(self._sys_group)
        sys_layout.setSpacing(8)
        sys_layout.setContentsMargins(12, 20, 12, 12)

        self._auto_start_check = QCheckBox(t('开机自动启动'))
        self._auto_start_check.toggled.connect(self._on_checkbox_toggled)
        sys_layout.addWidget(self._auto_start_check)

        self._disable_update_check = QCheckBox(t('禁用更新检查'))
        self._disable_update_check.toggled.connect(self._on_checkbox_toggled)
        sys_layout.addWidget(self._disable_update_check)

        scroll_layout.addWidget(self._sys_group)

        # ── 分类分页：12 个分组按 6 类重父级到各自可滚动页 ──
        # 垂直滚动条常显：避免内容高度变化时滚动条出现/消失导致视口宽度变化
        # → 所有控件横向重排 → 界面闪烁
        self._pages_stack = AnimatedStackedWidget()
        # 不透明底：页滑入动画移动子控件时父级重绘要能擦掉旧像素，防残影
        self._pages_stack.setObjectName("settingsPagesStack")
        self._category_pages = []
        _categories = [
            [self._api_group, self._vision_group, self._chat_group],  # API（翻译/识图/对话）
            [self._theme_group, self._font_group],                # 外观
            [self._hotkey_group],                                 # 快捷键
            [self._blacklist_group, self._toolbar_group],         # 划词
            [self._lang_detect_group, self._writing_group,
             self._polishing_group, self._tts_group],             # 功能
            [self._translator_window_group, self._sys_group],     # 通用
        ]
        for _groups in _categories:
            _page = QScrollArea()
            _page.setWidgetResizable(True)
            _page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            _page.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            _content = QWidget()
            _lay = QVBoxLayout(_content)
            _lay.setSpacing(16)
            _lay.setContentsMargins(8, 8, 8, 16)  # 底部增加边距避免视觉截断
            for _g in _groups:
                _lay.addWidget(_g)  # 自动从临时容器重父级到分页
            _lay.addStretch(1)  # 分组少的页不被拉伸变形
            _page.setWidget(_content)
            self._pages_stack.addWidget(_page)
            self._category_pages.append(_page)
            attach_scroll_fade(_page)
        self._tab_bar.current_changed.connect(self._pages_stack.switch_to)
        # 分数 DPI + 分层窗口：脏区 flush 取整会漏像素，在指示条旧边缘 /
        # 滚动区顶缘留下残影细条。动画每 tick 重绘 tab 带区擦除（整窗重绘
        # 太贵会掉帧），动画结束与滚动停止后再整窗兜底。
        self._tab_bar._driver.ticked.connect(self._repaint_tab_band)
        self._tab_bar._driver.finished.connect(self.update)
        self._scroll_repaint_timer = QTimer(self)
        self._scroll_repaint_timer.setSingleShot(True)
        self._scroll_repaint_timer.setInterval(80)
        self._scroll_repaint_timer.timeout.connect(self.update)
        for _page in self._category_pages:
            _page.verticalScrollBar().valueChanged.connect(
                self._on_page_scrolled)
        content_layout.addWidget(self._pages_stack, 1)

        # 丢弃临时容器（分组已全部移入分页）
        self._scroll_content.deleteLater()
        self._scroll_content = None

        # 底部按钮栏
        self._btn_bar = QFrame()
        self._btn_bar.setObjectName("btnBar")
        btn_layout = QHBoxLayout(self._btn_bar)
        btn_layout.setContentsMargins(0, 8, 0, 0)
        btn_layout.setSpacing(12)
        btn_layout.addStretch()

        self._cancel_btn = AnimatedButton(t('取消'))
        self._cancel_btn.setObjectName("cancelBtn")
        self._cancel_btn.setFixedHeight(32)
        self._cancel_btn.clicked.connect(self.hide)
        btn_layout.addWidget(self._cancel_btn)

        self._save_btn = AnimatedButton(t('保存'))
        self._save_btn.setObjectName("saveBtn")
        self._save_btn.setFixedHeight(32)
        self._save_btn.clicked.connect(self._save_settings)
        btn_layout.addWidget(self._save_btn)

        content_layout.addWidget(self._btn_bar)

    def _create_uncheck_icon(self) -> QIcon:
        """创建未勾选图标（圆角方框，顶部留1px微调对齐）"""
        pixmap = QPixmap(16, 17)
        pixmap.fill(QColor(0, 0, 0, 0))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 顶部偏移1px，让勾选框与文字垂直居中对齐
        painter.setBrush(QColor(self._theme['input_bg']))
        painter.setPen(QPen(QColor(self._theme['scrollbar_handle']), 1.2))
        painter.drawRoundedRect(1, 2, 14, 14, 4, 4)

        painter.end()

        return QIcon(pixmap)


    def _create_check_icon(self) -> QIcon:
        """创建勾选图标（圆角填充 + 小对勾，顶部留1px微调对齐）"""
        pixmap = QPixmap(16, 17)
        pixmap.fill(QColor(0, 0, 0, 0))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 顶部偏移1px，让勾选框与文字垂直居中对齐
        painter.setBrush(QColor(self._theme['accent_color']))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(1, 2, 14, 14, 4, 4)

        # 绘制白色小对勾 ✓
        painter.setPen(QPen(QColor(255, 255, 255), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(4, 9, 6, 12)   # 短竖
        painter.drawLine(6, 12, 12, 6)  # 长斜

        painter.end()

        return QIcon(pixmap)

    def _apply_theme(self):
        """应用主题样式 - 使用单一合并样式表，避免逐控件 setStyleSheet 的性能开销"""
        t = self._theme
        # 占位符颜色代币接进全局 palette（init/show/主题切换三条路径都经过这里）
        _T.apply_placeholder_palette(t)

        # 计算 disabled 输入框背景色（比 input_bg 略暗，用于置灰态）
        _disabled_c = QColor(t['input_bg'])
        t['input_disabled_bg'] = _disabled_c.darker(108).name()

        # 构建合并样式表，一次性应用到 contentFrame 及其所有子控件
        consolidated_style = f"""
            /* 内容容器 */
            QFrame#contentFrame {{
                background-color: {t['bg_color']};
                border-radius: {_T.R_CARD}px;
                border: 1px solid {t['border_color']};
            }}

            /* 标题栏 */
            QFrame#titleBar {{
                background-color: transparent;
                border-bottom: 1px solid {t['border_color']};
            }}
            QFrame#titleBar:hover {{
                background-color: {t['border_color']};
            }}

            /* 标题文字 */
            QLabel#titleLabel {{
                color: {t['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}

            /* 关闭按钮 */
            QPushButton#closeBtn {{
                background-color: transparent;
                color: {t['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                padding-bottom: 1px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: {t['close_hover']};
                color: #ffffff;
            }}

            /* 分类 tab 栏：不透明底（与 contentFrame 同色）。
               transparent 会让父级重绘不填底，指示条滑动后旧像素
               留在 backing store 里形成蓝色残影条 */
            QWidget#settingsTabBar {{
                background-color: {t['bg_color']};
                border-bottom: 1px solid {t['border_color']};
            }}
            QPushButton#settingsTabBtn {{
                background-color: transparent;
                color: {t['text_secondary']};
                border: none;
                border-radius: {_T.R_CTRL}px;
                padding: 0 12px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton#settingsTabBtn:hover {{
                background-color: {t['button_hover']};
                color: {t['text_primary']};
            }}
            QPushButton#settingsTabBtn:checked {{
                color: {t['accent_color']};
            }}
            QStackedWidget#settingsPagesStack {{
                background-color: {t['bg_color']};
            }}
            QFrame#settingsTabIndicator {{
                background-color: {t['accent_color']};
                border: none;
                border-radius: {_T.R_IND}px;
            }}

            /* 滚动区域 */
            QScrollArea {{
                background-color: transparent;
                border: none;
            }}

            /* 滚动条 */
            {get_scrollbar_style(t)}

            /* 滚动内容容器 */
            QScrollArea > QWidget > QWidget {{
                background-color: transparent;
            }}

            /* 分组框 */
            QGroupBox {{
                color: {t['group_title']};
                font-family: "Microsoft YaHei", "Malgun Gothic", "Yu Gothic UI", "Noto Sans CJK SC", sans-serif;
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                border: 1px solid {t['border_color']};
                border-radius: {_T.R_WIN}px;
                margin-top: 20px;
                padding: 12px 8px 8px 8px;
                background-color: {t['bg_secondary']};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                /* 标题坐在卡片上方的页面底色上：用页面色而非卡片色，
                   避免浅色主题下标题背后出现白色块（用户反馈） */
                background-color: {t['bg_color']};
                border-radius: {_T.R_SMALL}px;
            }}

            /* 表单标签（默认） */
            QGroupBox QLabel {{
                color: {t['text_secondary']};
                font-size: {_T.TYPE_BODY}px;
            }}

            /* 提示标签 */
            QLabel[class="hint"] {{
                color: {t['text_muted']};
                font-size: {_T.TYPE_MICRO}px;
            }}

            /* 勾选框下方提示标签（与勾选文字对齐） */
            QLabel[class="checkbox-hint"] {{
                color: {t['text_muted']};
                font-size: {_T.TYPE_MICRO}px;
                margin-left: 26px;
            }}

            /* 输入框 */
            QLineEdit {{
                background-color: {t['input_bg']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                padding: 6px 12px;
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
            }}
            QLineEdit:focus {{
                border-color: {t['input_focus']};
            }}
            QLineEdit:disabled {{
                color: {t['text_muted']};
                background-color: {t['input_disabled_bg']};
            }}

            /* 下拉框 */
            QComboBox {{
                background-color: {t['input_bg']};
                color: {t['text_primary']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                padding: 6px 12px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QComboBox:hover {{
                border-color: {t['accent_color']};
            }}
            QComboBox:focus {{
                outline: none;
                border-color: {t['accent_color']};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 20px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {t['bg_color']};
                color: {t['text_primary']};
                selection-background-color: {t['accent_color']};
                selection-color: {_T.contrast_text_on(t['accent_color'])};
                border: 1px solid {t['border_color']};
                border-radius: {_T.R_CTRL}px;
                outline: none;
            }}
            QComboBox QAbstractItemView::item {{
                border: none;
                padding: 2px;
            }}
            QComboBox QAbstractItemView::item:hover {{
                background-color: {t['button_hover']};
                color: {t['text_primary']};
            }}
            QComboBox QAbstractItemView::item:selected {{
                background-color: {t['accent_color']};
                color: {_T.contrast_text_on(t['accent_color'])};
            }}

            /* 数字输入框 */
            QSpinBox {{
                background-color: {t['input_bg']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                padding: 4px 8px;
                padding-right: 26px;
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
            }}
            QSpinBox:focus {{
                border-color: {t['accent_color']};
            }}
            QSpinBox:disabled {{
                color: {t['text_muted']};
                background-color: {t['input_disabled_bg']};
            }}
            QSpinBox::up-button {{
                subcontrol-origin: border;
                subcontrol-position: right top;
                width: 18px;
                border: none;
                border-top-right-radius: 5px;
                border-left: 1px solid {t['input_border']};
                background-color: transparent;
            }}
            QSpinBox::up-button:hover {{
                background-color: {t['button_hover']};
            }}
            QSpinBox::up-button:pressed {{
                background-color: {t['accent_color']};
            }}
            QSpinBox::down-button {{
                subcontrol-origin: border;
                subcontrol-position: right bottom;
                width: 18px;
                border: none;
                border-bottom-right-radius: 5px;
                border-left: 1px solid {t['input_border']};
                background-color: transparent;
            }}
            QSpinBox::down-button:hover {{
                background-color: {t['button_hover']};
            }}
            QSpinBox::down-button:pressed {{
                background-color: {t['accent_color']};
            }}

            /* 快捷键按钮 */
            QPushButton#hotkeyBtn, QPushButton#hotkeyBtn2, QPushButton#hotkeyBtn3, QPushButton#hotkeyBtn4 {{
                background-color: {t['input_bg']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                padding: 4px 12px;
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                text-align: left;
            }}
            QPushButton#hotkeyBtn:hover, QPushButton#hotkeyBtn2:hover, QPushButton#hotkeyBtn3:hover, QPushButton#hotkeyBtn4:hover {{
                border-color: {t['accent_color']};
            }}
            QPushButton#hotkeyBtn:focus, QPushButton#hotkeyBtn2:focus, QPushButton#hotkeyBtn3:focus, QPushButton#hotkeyBtn4:focus {{
                outline: none;
                border: 1px solid {t['input_border']};
                background-color: {t['input_bg']};
                color: {t['text_primary']};
            }}
            QLabel#hotkeyClearBtn {{
                background-color: transparent;
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                color: {t['text_muted']};
                font-size: {_T.TYPE_HEAD}px;
                font-weight: bold;
                padding: 0;
            }}
            QLabel#hotkeyClearBtn:hover {{
                border: 1px solid {t['input_border']};
                color: {t['text_primary']};
                background-color: {t['button_hover']};
            }}

            QWidget#blacklistRow {{
                background-color: transparent;
            }}
            QLabel[class="blacklistPanelTitle"] {{
                color: {t['group_title']};
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QLabel#blacklistAppLabel {{
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
            }}
            QLabel#blacklistExeLabel {{
                color: {t['text_muted']};
                font-size: {_T.TYPE_MICRO}px;
            }}
            QPushButton#blacklistMoveOutBtn, QPushButton#blacklistMoveInBtn {{
                background-color: transparent;
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                color: {t['text_muted']};
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                min-width: 28px;
                max-width: 28px;
                min-height: 28px;
                max-height: 28px;
                padding: 0;
            }}
            QPushButton#blacklistMoveOutBtn:hover {{
                border-color: {t['accent_color']};
                color: {t['accent_color']};
                background-color: {t['button_hover']};
            }}
            QPushButton#blacklistMoveInBtn:hover {{
                border-color: {t['accent_color']};
                color: {t['accent_color']};
                background-color: {t['button_hover']};
            }}
            QPushButton#blacklistAddBtn {{
                background-color: {t['input_bg']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                padding: 4px 12px;
            }}
            QPushButton#blacklistAddBtn:hover {{
                border-color: {t['accent_color']};
            }}

            /* AI 对话 API 测试按钮 */
            QPushButton#chatApiTestBtn {{
                background-color: {t['input_bg']};
                border: 1px solid {t['input_border']};
                border-radius: {_T.R_CTRL}px;
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                padding: 4px 12px;
            }}
            QPushButton#chatApiTestBtn:hover {{
                border-color: {t['accent_color']};
            }}
            QPushButton#chatApiTestBtn:disabled {{
                color: {t['text_muted']};
                background-color: {t['input_disabled_bg']};
            }}

            /* 复选框 */
            QCheckBox {{
                color: {t['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 0px;
                height: 0px;
                margin: 0px;
                padding: 0px;
                border: none;
            }}

            /* 底部按钮栏 */
            QFrame#btnBar {{
                background-color: transparent;
                border: none;
            }}

            /* 取消按钮 */
            QPushButton#cancelBtn {{
                background-color: {t['button_bg']};
                color: {t['text_primary']};
                border: none;
                border-radius: {_T.R_CTRL}px;
                padding: 0 20px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton#cancelBtn:hover {{
                background-color: {t['button_hover']};
            }}

            /* 保存按钮 */
            QPushButton#saveBtn {{
                background-color: {t['accent_color']};
                color: {_T.contrast_text_on(t['accent_color'])};
                border: none;
                border-radius: {_T.R_CTRL}px;
                padding: 0 20px;
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QPushButton#saveBtn:hover {{
                background-color: {t['accent_hover']};
            }}
        """

        # 一次性应用合并样式表
        self._content_frame.setStyleSheet(consolidated_style)

        # 动态样式：颜色选择器按钮（背景色随用户选择变化，需单独设置）
        self._update_color_btn_style(self._accent_color_btn, self._custom_accent)
        self._update_color_btn_style(self._bg_color_btn, self._custom_bg)

        # SpinBox 自定义箭头颜色
        self._font_size_spin.set_arrow_color(t['text_secondary'])
        self._ctx_limit_spin.set_arrow_color(t['text_secondary'])
        self._chat_timeout_spin.set_arrow_color(t['text_secondary'])

        # 缓存复选框图标并应用
        self._cached_check_icon = self._create_check_icon()
        self._cached_uncheck_icon = self._create_uncheck_icon()
        for cb in (self._auto_start_check, self._keep_original_check,
                   self._fixed_height_check, self._remember_size_check,
                   self._remember_position_check, self._always_on_top_check,
                   self._polishing_show_diff_check, self._animation_check,
                   self._word_popup_check, self._word_popup_global_check,
                   self._disable_update_check,
                   self._chat_shared_api_check,
                   self._vision_shared_check):
            cb.setIcon(self._cached_check_icon if cb.isChecked() else self._cached_uncheck_icon)
        self._applied_theme_signature = self._get_theme_signature()

    def _get_theme_signature(self):
        """获取影响设置窗口样式的主题签名。"""
        return (
            self._config.get('theme.popup_style', 'dark'),
            self._config.get('theme.custom_accent', '#007AFF'),
            self._config.get('theme.custom_bg', '#2d2d2d'),
        )

    def _create_hotkey_row(self, hotkey_btn: QPushButton):
        """创建「快捷键按钮 + 清除按钮」行布局"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        hotkey_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        clear_btn = ClickableLabel("×")
        clear_btn.setObjectName("hotkeyClearBtn")
        clear_btn.setFixedSize(32, 32)
        clear_btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        clear_btn.setToolTip(t('清除快捷键'))

        layout.addWidget(hotkey_btn)
        layout.addWidget(clear_btn)
        return row, clear_btn

    def _set_hotkey_btn_text(self, btn: QPushButton, value: str):
        """根据快捷键值更新按钮显示文本"""
        btn.setText(value if value else t('点击设置快捷键'))

    def _clear_blacklist_panel(self, layout: QVBoxLayout):
        """清空某一侧黑名单列表 UI。"""
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _create_blacklist_row_widget(
        self,
        entry: dict,
        *,
        side: str,
        target_layout: QVBoxLayout,
    ):
        """创建黑名单行：side 为 active（左）或 inactive（右）。"""
        row = QWidget()
        row.setObjectName("blacklistRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)

        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        app_label = QLabel(t(str(entry.get("app_name") or entry.get("exe", ""))))
        app_label.setObjectName("blacklistAppLabel")
        exe_label = QLabel(str(entry.get("exe", "")))
        exe_label.setObjectName("blacklistExeLabel")
        text_col.addWidget(app_label)
        text_col.addWidget(exe_label)

        exe_key = str(entry.get("exe", ""))
        if side == "active":
            action_btn = AnimatedButton("→")
            action_btn.setObjectName("blacklistMoveOutBtn")
            action_btn.setToolTip(t('移出黑名单'))
            action_btn.clicked.connect(lambda _checked=False, e=exe_key: self._on_move_blacklist_out(e))
        else:
            action_btn = AnimatedButton("←")
            action_btn.setObjectName("blacklistMoveInBtn")
            action_btn.setToolTip(t('加入黑名单'))
            action_btn.clicked.connect(lambda _checked=False, e=exe_key: self._on_move_blacklist_in(e))

        action_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        layout.addLayout(text_col, 1)
        layout.addWidget(action_btn, 0)
        target_layout.addWidget(row)

    def _reload_blacklist_ui(self, entries=None):
        """根据条目数据刷新左右两侧黑名单列表。"""
        if entries is None:
            entries = normalize_blacklist_entries(self._config.get('selection.blacklist'))
        self._blacklist_entries = normalize_blacklist_entries(entries)

        active_entries = [e for e in self._blacklist_entries if e.get("enabled", True)]
        inactive_entries = [e for e in self._blacklist_entries if not e.get("enabled", True)]

        self._clear_blacklist_panel(self._blacklist_active_layout)
        self._clear_blacklist_panel(self._blacklist_inactive_layout)

        for entry in active_entries:
            self._create_blacklist_row_widget(entry, side="active", target_layout=self._blacklist_active_layout)
        for entry in inactive_entries:
            self._create_blacklist_row_widget(entry, side="inactive", target_layout=self._blacklist_inactive_layout)

        self._blacklist_active_layout.addStretch(1)
        self._blacklist_inactive_layout.addStretch(1)

        self._blacklist_left_title.setText(t('黑名单 ({0})', len(active_entries)))
        self._blacklist_right_title.setText(t('已移出黑名单 ({0})', len(inactive_entries)))

    def _collect_blacklist_entries_from_ui(self):
        """收集当前黑名单配置（enabled=True 为左侧黑名单）。"""
        return entries_for_config(self._blacklist_entries)

    def _set_blacklist_entry_enabled(self, exe: str, enabled: bool):
        """切换条目在左/右列表间的归属。"""
        for item in self._blacklist_entries:
            if item.get("exe") == exe:
                item["enabled"] = enabled
                break
        self._reload_blacklist_ui(self._blacklist_entries)

    def _on_move_blacklist_out(self, exe: str):
        """从黑名单移出到右侧。"""
        self._set_blacklist_entry_enabled(exe, False)

    def _on_move_blacklist_in(self, exe: str):
        """从右侧重新加入黑名单。"""
        self._set_blacklist_entry_enabled(exe, True)

    def _on_add_blacklist_entry(self):
        """添加自定义条目到左侧黑名单。"""
        exe = normalize_exe(self._blacklist_exe_edit.text())
        app_name = self._blacklist_app_edit.text().strip()
        if not exe:
            self._show_message_dialog(t('提示'), t('请输入进程名，例如 notepad.exe'), "warning")
            return
        if not app_name:
            app_name = exe

        for entry in self._blacklist_entries:
            if entry.get("exe") == exe:
                if entry.get("enabled", True):
                    self._show_message_dialog(t('提示'), t('{0} 已在黑名单中', app_name), "warning")
                else:
                    entry["app_name"] = app_name
                    entry["enabled"] = True
                    self._blacklist_exe_edit.clear()
                    self._blacklist_app_edit.clear()
                    self._reload_blacklist_ui(self._blacklist_entries)
                return

        self._blacklist_entries.append({
            "exe": exe,
            "app_name": app_name,
            "enabled": True,
        })
        self._blacklist_exe_edit.clear()
        self._blacklist_app_edit.clear()
        self._reload_blacklist_ui(self._blacklist_entries)

    def _release_hotkey_focus(self):
        """清除快捷键按钮的焦点，避免出现主题色边框"""
        for btn in (
            self._hotkey_btn,
            self._writing_hotkey_btn,
            self._selection_translate_hotkey_btn,
            self._ai_chat_hotkey_btn,
        ):
            btn.clearFocus()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _clear_hotkey(self, target: str):
        """清除指定快捷键"""
        if getattr(self, '_capturing_hotkey_target', None) == target:
            self._capturing_hotkey_target = None

        if target == "translator":
            self._hotkey_value = ""
            self._set_hotkey_btn_text(self._hotkey_btn, "")
        elif target == "writing":
            self._writing_hotkey_value = ""
            self._set_hotkey_btn_text(self._writing_hotkey_btn, "")
        elif target == "selection_translate":
            self._selection_translate_hotkey_value = ""
            self._set_hotkey_btn_text(self._selection_translate_hotkey_btn, "")
        elif target == "ai_chat":
            self._ai_chat_hotkey_value = ""
            self._set_hotkey_btn_text(self._ai_chat_hotkey_btn, "")

        # 延迟到事件处理结束后再释放焦点，避免点击 × 后左侧按钮残留高亮
        QTimer.singleShot(0, self._release_hotkey_focus)

    def _start_hotkey_capture(self, target: str):
        """开始捕获快捷键"""
        if target == "translator":
            self._hotkey_btn.setText(t('请按下快捷键...'))
            self._capturing_hotkey_target = "translator"
        elif target == "writing":
            self._writing_hotkey_btn.setText(t('请按下快捷键...'))
            self._capturing_hotkey_target = "writing"
        elif target == "selection_translate":
            self._selection_translate_hotkey_btn.setText(t('请按下快捷键...'))
            self._capturing_hotkey_target = "selection_translate"
        elif target == "ai_chat":
            self._ai_chat_hotkey_btn.setText(t('请按下快捷键...'))
            self._capturing_hotkey_target = "ai_chat"
        # 焦点放在对话框上接收按键，避免快捷键按钮出现主题色边框
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event):
        """键盘事件处理 - 用于捕获快捷键"""
        if hasattr(self, '_capturing_hotkey_target') and self._capturing_hotkey_target:
            key = event.key()
            modifiers = event.modifiers()

            # 忽略单独的功能键
            if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
                return

            # 构建快捷键字符串
            key_sequence_parts = []
            if modifiers & Qt.KeyboardModifier.ControlModifier:
                key_sequence_parts.append("Ctrl")
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                key_sequence_parts.append("Shift")
            if modifiers & Qt.KeyboardModifier.AltModifier:
                key_sequence_parts.append("Alt")
            if modifiers & Qt.KeyboardModifier.MetaModifier:
                key_sequence_parts.append("Meta")

            # 获取按键名称
            key_name = QKeySequence(key).toString()
            key_sequence_parts.append(key_name)

            hotkey = "+".join(key_sequence_parts)

            # 冲突检测：与其他功能的快捷键重复时拒绝。
            # 重复组合在 pynput 注册字典中会同 key 覆盖，先设置的功能会静默失效
            _target = self._capturing_hotkey_target
            _all_hotkeys = {
                "translator": (self._hotkey_value, self._hotkey_btn, t('唤醒翻译窗口')),
                "writing": (self._writing_hotkey_value, self._writing_hotkey_btn, t('划词写作')),
                "selection_translate": (self._selection_translate_hotkey_value,
                                        self._selection_translate_hotkey_btn, t('选中翻译')),
                "ai_chat": (self._ai_chat_hotkey_value, self._ai_chat_hotkey_btn, t('AI 对话')),
            }
            _dup_label = next(
                (label for name, (val, _b, label) in _all_hotkeys.items()
                 if name != _target and val and val == hotkey),
                None,
            )
            if _dup_label:
                self._show_modal_message_box(
                    QMessageBox.Icon.Warning, t('快捷键冲突'),
                    t('「{0}」已被「{1}」使用，请换一个组合。', hotkey, _dup_label))
                _orig_value, _orig_btn, _ = _all_hotkeys[_target]
                self._set_hotkey_btn_text(_orig_btn, _orig_value)
                self._capturing_hotkey_target = None
                QTimer.singleShot(0, self._release_hotkey_focus)
                return

            # 更新对应的快捷键
            if self._capturing_hotkey_target == "translator":
                self._hotkey_value = hotkey
                self._set_hotkey_btn_text(self._hotkey_btn, hotkey)
            elif self._capturing_hotkey_target == "writing":
                self._writing_hotkey_value = hotkey
                self._set_hotkey_btn_text(self._writing_hotkey_btn, hotkey)
            elif self._capturing_hotkey_target == "selection_translate":
                self._selection_translate_hotkey_value = hotkey
                self._set_hotkey_btn_text(self._selection_translate_hotkey_btn, hotkey)
            elif self._capturing_hotkey_target == "ai_chat":
                self._ai_chat_hotkey_value = hotkey
                self._set_hotkey_btn_text(self._ai_chat_hotkey_btn, hotkey)

            self._capturing_hotkey_target = None
            QTimer.singleShot(0, self._release_hotkey_focus)
            return

        super().keyPressEvent(event)

    def _fade_check_icon(self, cb, checked: bool):
        """勾选图标 120ms 交叉淡入（三个 toggled handler 统一入口，
        含 API 页两个共用配置勾选——此前它们瞬时 setIcon 漏了动画）。"""
        try:
            from .ui.icon_flash import crossfade_icon
        except ImportError:
            from src.ui.icon_flash import crossfade_icon
        crossfade_icon(cb, cb.icon(),
                       self._cached_check_icon if checked else self._cached_uncheck_icon)

    def _on_checkbox_toggled(self, checked: bool):
        """复选框状态改变时更新图标（使用缓存图标）并处理互斥逻辑"""
        sender = self.sender()
        if sender and hasattr(self, '_cached_check_icon'):
            self._fade_check_icon(sender, checked)
        
        # 处理固定窗口高度和固定窗口大小的互斥逻辑
        if sender == self._fixed_height_check and checked:
            # 如果勾选了固定窗口高度，取消固定窗口大小
            self._remember_size_check.setChecked(False)
        elif sender == self._remember_size_check and checked:
            # 如果勾选了固定窗口大小，取消固定窗口高度
            self._fixed_height_check.setChecked(False)

    def update_theme(self):
        """更新主题"""
        self._theme = get_theme()
        self._apply_theme()
        # 更新眼睛按钮图标
        if hasattr(self, '_api_key_toggle_action'):
            current_mode = self._api_key_edit.echoMode()
            self._api_key_toggle_action.setIcon(self._get_eye_icon(current_mode == QLineEdit.EchoMode.Normal))
        for _act, _edit in (
                (getattr(self, '_vision_api_key_toggle_action', None),
                 getattr(self, '_vision_api_key_edit', None)),
                (getattr(self, '_chat_api_key_toggle_action', None),
                 getattr(self, '_chat_api_key_edit', None))):
            if _act is not None and _edit is not None:
                _act.setIcon(self._get_eye_icon(
                    _edit.echoMode() == QLineEdit.EchoMode.Normal))
        # 服务商标识随主题单色化刷新
        if hasattr(self, '_provider_combo'):
            self._apply_provider_icons(self._provider_combo,
                                       [n for n, _u, _m, _v in _API_PROVIDERS])
        if hasattr(self, '_vision_provider_combo'):
            self._apply_provider_icons(self._vision_provider_combo,
                                       [n for n, _u, _m, v in _API_PROVIDERS if v])
        if hasattr(self, '_chat_provider_combo'):
            self._apply_provider_icons(self._chat_provider_combo,
                                       [n for n, _u, _m, _v in _API_PROVIDERS])

    def _title_bar_rect_in_window(self) -> QRect:
        """标题栏在窗口坐标系下的矩形（含 content_layout 上边距，勿用 pos.y()<=28）。"""
        top_left = self._title_bar.mapTo(self, QPoint(0, 0))
        return QRect(top_left, self._title_bar.size())

    def _is_over_title_bar_button(self, pos: QPoint) -> bool:
        """判断鼠标是否在标题栏按钮区域内"""
        if not self._title_bar_rect_in_window().contains(pos):
            return False

        # 关闭按钮在标题栏右侧，按钮大小 20x20
        button_width = 20
        right_margin = 8

        # 按钮区域的左边界
        window_width = self.width()
        button_left = window_width - right_margin - button_width - 4  # 额外4px余量

        # 检查鼠标是否在按钮区域内
        return pos.x() >= button_left

    def mousePressEvent(self, event: QMouseEvent):
        """鼠标按下事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            # 只有在标题栏的非按钮区域才开始拖动
            if self._title_bar_rect_in_window().contains(pos) and not self._is_over_title_bar_button(pos):
                self._is_dragging = True
                self._drag_start_pos = event.globalPosition().toPoint()
                self._drag_window_start_pos = self.pos()

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        """鼠标移动事件"""
        pos = event.position().toPoint()

        if self._is_dragging and self._drag_start_pos:
            delta = event.globalPosition().toPoint() - self._drag_start_pos
            new_pos = self._drag_window_start_pos + delta
            self.move(new_pos)
        else:
            # 智能光标控制
            # 检查是否在标题栏非按钮区域（显示拖动光标）
            if self._title_bar_rect_in_window().contains(pos) and not self._is_over_title_bar_button(pos):
                self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
            # 其他区域显示默认箭头光标
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        """鼠标释放事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            self._drag_start_pos = None

        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        """鼠标离开事件"""
        # 鼠标离开窗口时恢复默认光标
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().leaveEvent(event)

    def _fill_line_height_combo(self):
        """按当前语言重填行距档位（保留已选值）。"""
        try:
            from .utils.line_height import LINE_HEIGHT_CHOICES, get_line_height
        except ImportError:
            from src.utils.line_height import LINE_HEIGHT_CHOICES, get_line_height
        cur = self._line_height_combo.currentData()
        if cur is None:
            cur = get_line_height()
        labels = {1.0: t('紧凑 (1.0)'), 1.2: t('偏密 (1.2)'), 1.4: t('舒适 (1.4)'),
                  1.6: t('偏疏 (1.6)'), 1.8: t('宽松 (1.8)')}
        self._line_height_combo.blockSignals(True)
        self._line_height_combo.clear()
        for v in LINE_HEIGHT_CHOICES:
            self._line_height_combo.addItem(labels[v], v)
        idx = self._line_height_combo.findData(cur)
        self._line_height_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._line_height_combo.blockSignals(False)

    def _load_settings(self):
        """加载设置"""
        # API 配置
        self._api_url_edit.setText(self._config.get('translator.base_url', ''))
        self._api_key_edit.setText(self._config.get('translator.api_key', ''))
        self._model_edit.setText(self._config.get('translator.model', ''))
        self._no_proxy_edit.setText(self._config.get('translator.no_proxy', '109.105.120.122'))

        # 识图模型配置
        use_shared_vision = self._config.get('vision.use_shared_model', False)
        self._vision_shared_check.setChecked(use_shared_vision)
        self._vision_api_url_edit.setText(self._config.get('vision.base_url', ''))
        self._vision_api_key_edit.setText(self._config.get('vision.api_key', ''))
        self._vision_model_edit.setText(self._config.get('vision.model', ''))
        self._on_vision_shared_toggled(use_shared_vision)

        ld_eng = self._config.get('language_detection.engine', 'local') or 'local'
        _ldi = self._lang_detect_combo.findData(ld_eng)
        _lfallback = self._lang_detect_combo.findData('local')
        self._lang_detect_combo.setCurrentIndex(_ldi if _ldi >= 0 else max(0, _lfallback))

        popup_style = self._config.get('theme.popup_style', 'dark')
        if popup_style in self._theme_keys:
            self._popup_style_combo.setCurrentIndex(self._theme_keys.index(popup_style))
        else:
            self._popup_style_combo.setCurrentIndex(0)

        # 界面语言回填（不触发切换信号）
        _lang_setting = self._config.get('ui.language', 'system') or 'system'
        self._language_combo.blockSignals(True)
        for _i in range(self._language_combo.count()):
            if self._language_combo.itemData(_i) == _lang_setting:
                self._language_combo.setCurrentIndex(_i)
                break
        self._language_combo.blockSignals(False)

        # 加载自定义颜色
        self._custom_accent = self._config.get('theme.custom_accent', '#007AFF')
        self._custom_bg = self._config.get('theme.custom_bg', '#2d2d2d')
        self._update_color_btn_style(self._accent_color_btn, self._custom_accent)
        self._update_color_btn_style(self._bg_color_btn, self._custom_bg)
        self._update_custom_color_visibility()

        # 字体大小
        font_size = self._config.get('font.size', 14)
        self._font_size_spin.setValue(font_size)

        # 行距（原文/译文框）
        self._fill_line_height_combo()

        # 快捷键
        hotkey = self._config.get('hotkey.translator_window', 'Ctrl+O') or ''
        self._hotkey_value = hotkey
        self._set_hotkey_btn_text(self._hotkey_btn, hotkey)

        # 写作快捷键
        writing_hotkey = self._config.get('hotkey.writing', 'Ctrl+I') or ''
        self._writing_hotkey_value = writing_hotkey
        self._set_hotkey_btn_text(self._writing_hotkey_btn, writing_hotkey)

        sel_tr_hotkey = self._config.get('hotkey.selection_translate', 'Ctrl+`') or ''
        self._selection_translate_hotkey_value = sel_tr_hotkey
        self._set_hotkey_btn_text(self._selection_translate_hotkey_btn, sel_tr_hotkey)

        # AI 对话默认快捷键改为 Ctrl+Shift+P：配置仍是旧默认值视为未自定义，自动迁移
        if (self._config.get('hotkey.ai_chat', 'Ctrl+Shift+P') or '') in ('Ctrl+Shift+A', 'Ctrl+U'):
            self._config.set('hotkey.ai_chat', 'Ctrl+Shift+P')
        ai_chat_hotkey = self._config.get('hotkey.ai_chat', 'Ctrl+Shift+P') or ''
        self._ai_chat_hotkey_value = ai_chat_hotkey
        self._set_hotkey_btn_text(self._ai_chat_hotkey_btn, ai_chat_hotkey)

        # 划词触发方式（悬浮工具栏 / 图标按钮）
        trigger_mode = self._config.get('selection.trigger_mode', 'toolbar') or 'toolbar'
        _tmi = self._trigger_mode_combo.findData(trigger_mode)
        self._trigger_mode_combo.setCurrentIndex(_tmi if _tmi >= 0 else 0)

        # AI 对话模型上下文长度
        try:
            ctx_limit = int(self._config.get('chat.model_context_limit', 32768))
        except (TypeError, ValueError):
            ctx_limit = 32768
        self._ctx_limit_spin.setValue(min(max(ctx_limit, 4096), 1048576))

        # AI 对话独立 API 配置
        use_shared = self._config.get('chat.use_shared_api', True)
        self._chat_shared_api_check.setChecked(use_shared)
        self._chat_api_key_edit.setText(self._config.get('chat.api_key', ''))
        self._chat_api_url_edit.setText(self._config.get('chat.base_url', ''))
        self._chat_model_edit.setText(self._config.get('chat.model', ''))
        try:
            chat_timeout = int(self._config.get('chat.timeout', 60))
        except (TypeError, ValueError):
            chat_timeout = 60
        self._chat_timeout_spin.setValue(max(10, min(chat_timeout, 600)))
        self._on_chat_shared_api_toggled(use_shared)

        # actions/ 目录 .py 扩展勾选列表
        _enabled_actions = self._config.get('selection.custom_actions', {}) or {}
        while self._action_checks_layout.count():
            item = self._action_checks_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._action_check_items = []
        try:
            _all_actions = get_custom_action_manager().load_actions()
        except Exception:
            _all_actions = []
        for _action in _all_actions:
            _fname = os.path.basename(_action.file_path)
            _cb = QCheckBox(t('显示 {0}', (_action.icon + ' ' + _action.name).strip()))
            _cb.setToolTip(_action.file_path)
            _cb.setChecked(bool(_enabled_actions.get(_fname)))
            _cb.toggled.connect(self._on_checkbox_toggled)
            self._action_checks_layout.addWidget(_cb)
            self._action_check_items.append((_fname, _cb))

        # 保留原文选项
        keep_original = self._config.get('writing.keep_original', False)
        self._keep_original_check.setChecked(keep_original)

        # 换行快捷键选项
        newline_hotkey = self._config.get('writing.newline_hotkey', 'enter')
        index = self._newline_hotkey_combo.findText(newline_hotkey)
        if index >= 0:
            self._newline_hotkey_combo.setCurrentIndex(index)

        tts_prov = self._config.get('tts.provider', 'system')
        self._tts_provider_combo.setCurrentIndex(0 if tts_prov != 'edge' else 1)
        self._reload_tts_edge_voice_combo(self._config.get('tts.edge_voice', '') or '')
        rate_val = parse_edge_percent_for_slider(
            self._config.get('tts.edge_rate', '+0%'),
            default=0,
            min_v=EDGE_TTS_RATE_SLIDER_MIN,
            max_v=EDGE_TTS_RATE_SLIDER_MAX,
        )
        self._tts_rate_slider.blockSignals(True)
        self._tts_rate_slider.setValue(rate_val)
        self._tts_rate_slider.blockSignals(False)
        self._on_tts_rate_slider_changed(rate_val)
        vol_val = parse_edge_percent_for_slider(
            self._config.get('tts.edge_volume', '+0%'),
            default=0,
            min_v=EDGE_TTS_VOLUME_SLIDER_MIN,
            max_v=EDGE_TTS_VOLUME_SLIDER_MAX,
        )
        self._tts_volume_slider.blockSignals(True)
        self._tts_volume_slider.setValue(vol_val)
        self._tts_volume_slider.blockSignals(False)
        self._on_tts_volume_slider_changed(vol_val)

        # 动画输入选项
        animation = self._config.get('writing.animation', True)
        self._animation_check.setChecked(animation)

        # 显示润色差异选项
        polishing_show_diff = self._config.get('polishing.show_diff', False)
        self._polishing_show_diff_check.setChecked(polishing_show_diff)

        # 固定高度模式选项
        fixed_height_mode = self._config.get('translator_window.fixed_height_mode', False)
        self._fixed_height_check.setChecked(fixed_height_mode)

        # 记忆窗口位置选项
        remember_position = self._config.get('translator_window.remember_window_position', False)
        self._remember_position_check.setChecked(remember_position)
        
        # 记忆窗口大小选项
        remember_size = self._config.get('translator_window.remember_window_size', False)
        self._remember_size_check.setChecked(remember_size)

        # 始终置顶选项
        always_on_top = self._config.get('translator_window.always_on_top', False)
        self._always_on_top_check.setChecked(always_on_top)

        # 划词查词选项（应用内 / 应用外分开）
        word_popup_enabled = self._config.get('word_popup.enabled', True)
        self._word_popup_check.setChecked(word_popup_enabled)
        word_popup_global_enabled = self._config.get('word_popup.global_enabled', True)
        self._word_popup_global_check.setChecked(word_popup_global_enabled)

        self._auto_start_check.setChecked(self._config.get('startup.auto_start', False))

        self._disable_update_check.setChecked(
            not self._config.get('updater.enabled', True)
        )

        self._reload_blacklist_ui()

        # 禁用滚轮事件，避免误触
        self._disable_wheel_event(self._language_combo)
        self._disable_wheel_event(self._popup_style_combo)
        self._disable_wheel_event(self._trigger_mode_combo)
        self._disable_wheel_event(self._lang_detect_combo)
        self._disable_wheel_event(self._font_size_spin)
        self._disable_wheel_event(self._line_height_combo)
        self._disable_wheel_event(self._ctx_limit_spin)
        self._disable_wheel_event(self._chat_timeout_spin)

        # 用户填写 API 后自动探测模型上下文窗口并回填（防抖 800ms，后台线程）
        self._ctx_probe_seq = 0
        self._ctx_probe_emitter = _CtxProbeEmitter()
        self._ctx_probe_emitter.done.connect(self._on_context_probed)
        self._ctx_probe_timer = QTimer(self)
        self._ctx_probe_timer.setSingleShot(True)
        self._ctx_probe_timer.setInterval(800)
        self._ctx_probe_timer.timeout.connect(self._probe_context_limit)
        for _ed in (self._api_url_edit, self._api_key_edit, self._model_edit,
                    self._chat_api_url_edit, self._chat_api_key_edit,
                    self._chat_model_edit):
            _ed.textChanged.connect(self._schedule_context_probe)
        self._chat_shared_api_check.toggled.connect(self._schedule_context_probe)
        QTimer.singleShot(600, self._probe_context_limit)  # 按现有配置先探测一次
        self._disable_wheel_event(self._newline_hotkey_combo)
        self._disable_wheel_event(self._tts_provider_combo)
        self._disable_wheel_event(self._tts_edge_voice_combo)
        self._disable_wheel_event(self._tts_rate_slider)
        self._disable_wheel_event(self._tts_volume_slider)

        # 预初始化 ComboBox 下拉视图，避免首次点击卡顿
        self._popup_style_combo.view()
        self._newline_hotkey_combo.view()
        self._lang_detect_combo.view()
        self._tts_provider_combo.view()
        self._tts_edge_voice_combo.view()

        self._update_tts_edge_controls_enabled()

    def _schedule_context_probe(self, *_args):
        """API 相关输入变化后防抖，避免每次按键都发请求"""
        self._ctx_probe_timer.start()

    def _probe_context_limit(self):
        """探测模型最大上下文：优先 /models 端点，查不到退回内置表，回填"""
        if self._chat_shared_api_check.isChecked():
            base = self._api_url_edit.text().strip()
            key = self._api_key_edit.text().strip()
            model = self._model_edit.text().strip()
        else:
            base = self._chat_api_url_edit.text().strip()
            key = self._chat_api_key_edit.text().strip()
            model = self._chat_model_edit.text().strip()
        if not model:
            return
        self._ctx_probe_seq += 1
        seq = self._ctx_probe_seq

        def _work():
            val = probe_context_limit(base, key, model) if base else None
            source = 'api'
            if not val:
                val = guess_context_limit(model)
                source = 'guess'
            self._ctx_probe_emitter.done.emit(seq, int(val or 0), source)

        threading.Thread(target=_work, daemon=True).start()

    def _on_context_probed(self, seq: int, tokens: int, source: str):
        """探测结果回填上下文长度输入框（过期序号丢弃）"""
        if seq != self._ctx_probe_seq or tokens < 4096:
            return
        self._ctx_limit_spin.setValue(min(max(tokens, 4096), 1048576))
        self._ctx_limit_spin.setToolTip(
            t('自动回填: ') + (t('查询 /models 端点获得') if source == 'api'
                                else t('端点无上下文字段，按内置已知模型表推断')))

    def _disable_wheel_event(self, widget):
        """禁用控件的鼠标滚轮事件，防止误触"""
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        """事件过滤器，用于禁用控件的滚轮事件并转发给滚动区域"""
        if event.type() == event.Type.Wheel:
            # 将滚轮事件转发给当前分类页的滚动区域，而不是直接吞掉
            if hasattr(self, '_pages_stack') and self._pages_stack:
                _page = self._pages_stack.currentWidget()
                if _page is not None:
                    QApplication.sendEvent(_page.verticalScrollBar(), event)
            return True
        return super().eventFilter(obj, event)

    def _tts_combo_voice_id_at(self, row: int) -> str:
        d = self._tts_edge_voice_combo.itemData(row)
        if d is None:
            return ""
        return str(d).strip()

    def _reload_tts_edge_voice_combo(self, configured_voice_id: str):
        combo = self._tts_edge_voice_combo
        cfg = (configured_voice_id or "").strip()
        combo.blockSignals(True)
        combo.clear()
        for label, vid in EDGE_TTS_VOICE_PRESETS:
            combo.addItem(t(label), vid)
        match_i = -1
        for i in range(combo.count()):
            if self._tts_combo_voice_id_at(i) == cfg:
                match_i = i
                break
        if match_i < 0:
            if cfg:
                combo.insertItem(1, t('自定义 ({0})', cfg), cfg)
                match_i = 1
            else:
                match_i = 0
        combo.setCurrentIndex(match_i)
        combo.blockSignals(False)

    def _on_tts_rate_slider_changed(self, value: int):
        self._tts_rate_value_label.setText(f"{int(value):+d}%")

    def _on_tts_volume_slider_changed(self, value: int):
        self._tts_volume_value_label.setText(f"{int(value):+d}%")

    def _update_tts_edge_controls_enabled(self):
        edge = self._tts_provider_combo.currentIndex() == 1
        self._tts_edge_voice_combo.setEnabled(edge)
        self._tts_rate_slider.setEnabled(edge)
        self._tts_volume_slider.setEnabled(edge)
        self._tts_rate_value_label.setEnabled(edge)
        self._tts_volume_value_label.setEnabled(edge)

    def _on_vision_shared_toggled(self, checked: bool):
        """勾选「识图模型与翻译模型相同」时置灰识图独立配置字段"""
        if hasattr(self, '_cached_check_icon'):
            cb = self._vision_shared_check
            self._fade_check_icon(cb, checked)
        enabled = not checked
        self._vision_api_url_edit.setEnabled(enabled)
        self._vision_api_url_label.setEnabled(enabled)
        self._vision_api_key_edit.setEnabled(enabled)
        self._vision_api_key_label.setEnabled(enabled)
        self._vision_model_edit.setEnabled(enabled)
        self._vision_model_label.setEnabled(enabled)
        self._vision_provider_combo.setEnabled(enabled)
        self._vision_provider_label.setEnabled(enabled)

    def _on_chat_shared_api_toggled(self, checked: bool):
        """勾选'与翻译共用 API'时置灰 AI 对话独立 API 字段"""
        if hasattr(self, '_cached_check_icon'):
            cb = self._chat_shared_api_check
            self._fade_check_icon(cb, checked)
        enabled = not checked
        self._chat_api_key_edit.setEnabled(enabled)
        self._chat_api_url_edit.setEnabled(enabled)
        self._chat_model_edit.setEnabled(enabled)
        self._chat_timeout_spin.setEnabled(enabled)
        self._chat_api_test_btn.setEnabled(enabled)
        self._chat_provider_combo.setEnabled(enabled)
        self._chat_provider_label.setEnabled(enabled)

    def _on_test_chat_api(self):
        """测试 AI 对话独立 API 连通性：后台线程发最小请求，
        通过则回填探测到的上下文长度，失败则提示回退共用翻译 API"""
        base = self._chat_api_url_edit.text().strip()
        key = self._chat_api_key_edit.text().strip()
        model = self._chat_model_edit.text().strip()
        log_info(f"[settings] _on_test_chat_api 点击 base={base!r} model={model!r}")
        if not base or not model:
            self._show_modal_message_box(
                QMessageBox.Icon.Warning, t('测试失败'), t('请先填写 Base URL 和 Model。'))
            return
        if self._chat_api_test_worker is not None \
                and self._chat_api_test_worker.isRunning():
            return
        self._chat_api_test_btn.setEnabled(False)
        try:
            from .ui.busy import start_busy_dots
        except ImportError:
            from src.ui.busy import start_busy_dots
        start_busy_dots(self._chat_api_test_btn, t('测试中'))
        self._chat_api_test_worker = _ChatApiTestWorker(
            key, base, model, int(self._chat_timeout_spin.value()), self)
        self._chat_api_test_worker.ok.connect(self._on_chat_api_test_ok)
        self._chat_api_test_worker.fail.connect(self._on_chat_api_test_fail)
        self._chat_api_test_worker.finished.connect(self._on_chat_api_test_done)
        self._chat_api_test_worker.start()
        log_info("[settings] _on_test_chat_api worker 已启动")

    def _on_chat_api_test_ok(self, tokens: int):
        """测试通过：更新最大上下文 token（随设置保存生效）"""
        log_info(f"[settings] _on_chat_api_test_ok tokens={tokens}")
        if tokens >= 4096:
            self._ctx_limit_spin.setValue(min(max(tokens, 4096), 1048576))
            self._show_modal_message_box(
                QMessageBox.Icon.Information, t('测试通过'),
                t('API 连接正常，模型上下文长度已更新为 {0} tokens。\n点击保存后生效。', tokens))
        else:
            self._show_modal_message_box(
                QMessageBox.Icon.Information, t('测试通过'),
                t('API 连接正常。未能自动探测到该模型的上下文长度，\n将沿用当前上下文长度设置。'))

    def _on_chat_api_test_fail(self, error: str):
        """测试不通：提示用户，回退继续用和翻译一样的模型配置"""
        log_info(f"[settings] _on_chat_api_test_fail error={error!r}")
        hint = _diagnose_api_error(error, self._chat_api_url_edit.text().strip())
        self._show_modal_message_box(
            QMessageBox.Icon.Warning, t('测试失败'),
            t('无法连接该 API：\n{0}\n\n{1}\n\n对话将继续使用与翻译相同的模型配置。', error, hint))
        # 回退到"与翻译共用 API"（toggled 会自动置灰独立 API 字段）
        self._chat_shared_api_check.setChecked(True)

    def _on_chat_api_test_done(self):
        """测试收尾：恢复按钮文案与启用态"""
        _stop = getattr(self._chat_api_test_btn, '_busy_dots_stop', None)
        if _stop:
            _stop()
        self._chat_api_test_btn.setText(t('测试连接'))
        self._chat_api_test_btn.setEnabled(
            not self._chat_shared_api_check.isChecked())

    def _apply_provider_icons(self, combo, names):
        """给服务商下拉逐行挂品牌标识（主题色单色化；占位行不挂）。"""
        try:
            from .ui.provider_icons import provider_icon
        except ImportError:
            from src.ui.provider_icons import provider_icon
        combo.setIconSize(QSize(16, 16))
        th = get_theme()
        for i, nm in enumerate(names, start=1):
            combo.setItemData(i, provider_icon(nm, th), Qt.ItemDataRole.DecorationRole)

    # ---- 翻译 API：服务商一键填入 / 连接测试 ----
    def _fill_provider_combo(self):
        """重建服务商下拉（语言切换时复用；itemData 为 (base_url, model)）"""
        combo = self._provider_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(t('快速填入服务商…'), None)
        for name, url, model, _vision in _API_PROVIDERS:
            combo.addItem(t(name), (url, model))
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        self._apply_provider_icons(combo, [n for n, _u, _m, _v in _API_PROVIDERS])

    def _fill_vision_provider_combo(self):
        """识图服务商下拉：只列出有多模态模型的服务商"""
        combo = self._vision_provider_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(t('快速填入服务商…'), None)
        for name, url, _model, vision in _API_PROVIDERS:
            if vision:
                combo.addItem(t(name), (url, vision))
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        self._apply_provider_icons(
            combo, [n for n, _u, _m, v in _API_PROVIDERS if v])

    def _on_provider_picked(self, index):
        data = self._provider_combo.itemData(index)
        if not data:
            return
        url, model = data
        self._api_url_edit.setText(url)
        if not self._model_edit.text().strip():
            self._model_edit.setText(model)
        log_info(f"[settings] 服务商一键填入 base={url!r} model={model!r}")

    def _on_vision_provider_picked(self, index):
        data = self._vision_provider_combo.itemData(index)
        if not data:
            return
        url, model = data
        self._vision_api_url_edit.setText(url)
        if not self._vision_model_edit.text().strip():
            self._vision_model_edit.setText(model)
        log_info(f"[settings] 识图服务商一键填入 base={url!r} model={model!r}")

    def _fill_chat_provider_combo(self):
        """重建对话服务商下拉（语言切换时复用；itemData 为 (base_url, model)）"""
        combo = self._chat_provider_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(t('快速填入服务商…'), None)
        for name, url, model, _vision in _API_PROVIDERS:
            combo.addItem(t(name), (url, model))
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        self._apply_provider_icons(combo, [n for n, _u, _m, _v in _API_PROVIDERS])

    def _on_chat_provider_picked(self, index):
        data = self._chat_provider_combo.itemData(index)
        if not data:
            return
        url, model = data
        self._chat_api_url_edit.setText(url)
        if not self._chat_model_edit.text().strip():
            self._chat_model_edit.setText(model)
        log_info(f"[settings] 对话服务商一键填入 base={url!r} model={model!r}")

    def _on_test_translate_api(self):
        """测试翻译 API 连通性：后台线程发最小请求，失败给可操作排查建议"""
        base = self._api_url_edit.text().strip()
        key = self._api_key_edit.text().strip()
        model = self._model_edit.text().strip()
        log_info(f"[settings] _on_test_translate_api 点击 base={base!r} model={model!r}")
        if not base or not model:
            self._show_modal_message_box(
                QMessageBox.Icon.Warning, t('测试失败'), t('请先填写 Base URL 和 Model。'))
            return
        if self._api_test_worker is not None and self._api_test_worker.isRunning():
            return
        self._api_test_base = base
        self._api_test_btn.setEnabled(False)
        try:
            from .ui.busy import start_busy_dots
        except ImportError:
            from src.ui.busy import start_busy_dots
        start_busy_dots(self._api_test_btn, t('测试中'))
        timeout = int(self._config.get('translator.timeout', 60) or 60)
        self._api_test_worker = _ChatApiTestWorker(key, base, model, timeout, self)
        self._api_test_worker.ok.connect(self._on_translate_api_test_ok)
        self._api_test_worker.fail.connect(self._on_translate_api_test_fail)
        self._api_test_worker.finished.connect(self._on_translate_api_test_done)
        self._api_test_worker.start()

    def _on_translate_api_test_ok(self, tokens: int):
        log_info(f"[settings] _on_translate_api_test_ok tokens={tokens}")
        self._show_modal_message_box(
            QMessageBox.Icon.Information, t('测试通过'),
            t('API 连接正常，翻译功能可直接使用。\n当前模型：{0}\n点击保存后配置生效。', self._model_edit.text().strip()))

    def _on_translate_api_test_fail(self, error: str):
        log_info(f"[settings] _on_translate_api_test_fail error={error!r}")
        hint = _diagnose_api_error(error, self._api_test_base)
        self._show_modal_message_box(
            QMessageBox.Icon.Warning, t('测试失败'), t('无法连接该 API：\n{0}\n\n{1}', error, hint))

    def _on_translate_api_test_done(self):
        _stop = getattr(self._api_test_btn, '_busy_dots_stop', None)
        if _stop:
            _stop()
        self._api_test_btn.setText(t('测试连接'))
        self._api_test_btn.setEnabled(True)

    def _on_test_vision_api(self):
        """测试识图通路：共用勾选时用翻译配置，否则用独立识图配置（均取未保存表单值）"""
        if self._vision_shared_check.isChecked():
            base = self._api_url_edit.text().strip()
            key = self._api_key_edit.text().strip()
            model = self._model_edit.text().strip()
            timeout = int(self._config.get('translator.timeout', 60) or 60)
        else:
            base = self._vision_api_url_edit.text().strip()
            key = self._vision_api_key_edit.text().strip()
            model = self._vision_model_edit.text().strip()
            timeout = int(self._config.get('vision.timeout', 60) or 60)
        log_info(f"[settings] _on_test_vision_api 点击 shared={self._vision_shared_check.isChecked()} base={base!r} model={model!r}")
        if not base or not model:
            self._show_modal_message_box(
                QMessageBox.Icon.Warning, t('测试失败'), t('请先填写 Base URL 和 Model。'))
            return
        if self._vision_test_worker is not None and self._vision_test_worker.isRunning():
            return
        self._vision_test_base = base
        self._vision_test_model = model
        self._vision_test_btn.setEnabled(False)
        try:
            from .ui.busy import start_busy_dots
        except ImportError:
            from src.ui.busy import start_busy_dots
        start_busy_dots(self._vision_test_btn, t('测试中'))
        self._vision_test_worker = _VisionApiTestWorker(key, base, model, timeout, self)
        self._vision_test_worker.ok.connect(self._on_vision_api_test_ok)
        self._vision_test_worker.fail.connect(self._on_vision_api_test_fail)
        self._vision_test_worker.finished.connect(self._on_vision_api_test_done)
        self._vision_test_worker.start()

    def _on_vision_api_test_ok(self):
        log_info("[settings] _on_vision_api_test_ok")
        self._show_modal_message_box(
            QMessageBox.Icon.Information, t('测试通过'),
            t('识图 API 连接正常，模型支持图片输入。\n当前识图模型：{0}', self._vision_test_model))

    def _on_vision_api_test_fail(self, error: str):
        log_info(f"[settings] _on_vision_api_test_fail error={error!r}")
        hint = _diagnose_vision_error(error, self._vision_test_base)
        self._show_modal_message_box(
            QMessageBox.Icon.Warning, t('测试失败'),
            t('无法连接该 API：\n{0}\n\n{1}', error, hint))

    def _on_vision_api_test_done(self):
        _stop = getattr(self._vision_test_btn, '_busy_dots_stop', None)
        if _stop:
            _stop()
        self._vision_test_btn.setText(t('测试连接'))
        self._vision_test_btn.setEnabled(True)

    def _repaint_tab_band(self, full: bool = False):
        """擦除分数 DPI 下脏区取整漏像素留下的残影细条。

        动画每 tick 只重绘「指示条上一帧∪当前帧」的扫掠矩形（加几像素余量
        覆盖取整误差与滚动区顶缘）——整条带区每 tick 重绘太贵，实测会把
        指示条压到 ~118fps，达不到 120fps 下限。滚动/动画结束仍整带区兜底。
        """
        bar = self._tab_bar
        drv = getattr(bar, '_driver', None)
        if not full and drv is not None and drv.is_running():
            cur = QRect(bar._indicator.geometry())
            prev = getattr(self, '_tab_band_prev', None)
            r = QRect(cur)
            if prev is not None:
                r = r.united(prev)
            r.adjust(-4, -4, 4, 14)
            self._tab_band_prev = cur
            origin = bar.mapTo(self, QPoint(0, 0))
            self.update(QRect(origin.x() + r.x(), origin.y() + r.y(),
                              r.width(), r.height()))
            return
        self._tab_band_prev = None
        top = bar.mapTo(self, QPoint(0, -2))
        self.update(QRect(top.x(), top.y(), bar.width(), bar.height() + 12))

    def _on_page_scrolled(self, _value):
        self._repaint_tab_band(True)
        self._scroll_repaint_timer.start()

    def _on_theme_combo_changed(self, index):
        # 主题下拉框选项变更时，控制自定义颜色选择器的可见性
        self._update_custom_color_visibility()

    def _on_language_combo_changed(self, index):
        """界面语言切换：即时生效（持久化 + 广播信号，各窗口 retranslate）"""
        setting = self._language_combo.itemData(index)
        if setting:
            try:
                from .utils.i18n import set_language
            except ImportError:
                from src.utils.i18n import set_language
            set_language(setting)

    def retranslate_ui(self):
        """语言切换：重设设置窗口全部静态文案（窗口尺寸不变）。

        下拉框只重译显示文案，功能值（itemData/索引）保持不变；
        瞬态状态（测试中、录制快捷键）不在此重设。
        """
        if not hasattr(self, '_save_btn'):
            return
        self._title_label.setText(t('设置'))
        self._tab_bar.set_tab_texts([t(k) for k in self._tab_label_keys])
        self._api_group.setTitle(t('翻译 API'))
        self._vision_group.setTitle(t('识图翻译 API'))
        self._api_format_hint_label.setText(t(_API_FORMAT_HINT))
        self._provider_label.setText(t('服务商:'))
        self._provider_combo.setToolTip(t('选择后自动填入 Base URL；Model 为空时一并填入推荐模型'))
        self._fill_provider_combo()
        self._api_url_edit.setToolTip(t('OpenAI 兼容接口地址：填到 /v1 为止（智谱为 /api/paas/v4），不要带 /chat/completions'))
        self._api_key_edit.setToolTip(t('服务商控制台申请的 API Key，仅保存在本地配置文件'))
        self._model_edit.setToolTip(t('服务端模型名，如 gpt-4o-mini / deepseek-chat / qwen-plus；推荐 Instruct 模型'))
        self._api_test_label.setText(t('连接测试:'))
        self._api_test_btn.setToolTip(t('用当前填写的 Base URL / API Key / Model 发一条最小请求，验证翻译 API 是否可用（无需先保存）'))
        if self._api_test_worker is None or not self._api_test_worker.isRunning():
            self._api_test_btn.setText(t('测试连接'))
        self._vision_provider_label.setText(t('识图服务商:'))
        self._vision_provider_combo.setToolTip(t('选择后自动填入识图 Base URL；识图模型为空时填入推荐多模态模型'))
        self._fill_vision_provider_combo()
        self._vision_api_url_edit.setToolTip(t('识图接口同为 OpenAI 兼容格式，且模型必须支持图片输入（image_url）'))
        self._vision_model_edit.setToolTip(t('需为多模态模型，如 qwen-vl-plus / glm-4v-flash / gpt-4o'))
        self._chat_provider_label.setText(t('服务商:'))
        self._chat_provider_combo.setToolTip(t('选择后自动填入 Base URL；Model 为空时一并填入推荐模型'))
        self._fill_chat_provider_combo()
        self._vision_test_label.setText(t('识图连接测试:'))
        self._vision_test_btn.setToolTip(t('用当前识图配置（勾选共用时为翻译配置）发一条带 1×1 图片的最小请求，验证端点与模型是否支持识图（无需先保存）'))
        if self._vision_test_worker is None or not self._vision_test_worker.isRunning():
            self._vision_test_btn.setText(t('测试连接'))
        for _act in (getattr(self, '_api_key_toggle_action', None),
                     getattr(self, '_vision_api_key_toggle_action', None),
                     getattr(self, '_chat_api_key_toggle_action', None)):
            if _act is not None:
                _act.setToolTip(t('显示/隐藏 API Key'))
        self._model_hint_label.setText(t('推荐使用Instruct模型，Thinking模型响应会比较慢'))
        self._vision_shared_check.setText(t('识图模型与翻译模型相同'))
        self._vision_hint_label.setText(t('取消勾选后可独立配置识图模型的 Base URL、API Key 与 Model；在翻译窗口原文框粘贴图片后，点「翻译/润色/总结」会先识别图片文字。'))
        self._vision_api_url_label.setText(t('识图 Base URL:'))
        self._vision_api_key_label.setText(t('识图 API Key:'))
        self._vision_model_edit.setPlaceholderText(t('如 qwen-vl-plus'))
        self._vision_model_label.setText(t('识图模型:'))
        self._lang_detect_group.setTitle(t('语种检测'))
        self._lang_detect_label.setText(t('语种检测:'))
        self._lang_detect_hint_label.setText(t('任一网关请求失败或解析不到语言时，会自动回退使用本地检测。'))
        self._theme_group.setTitle(t('外观设置'))
        self._popup_style_label.setText(t('窗口样式:'))
        self._language_label.setText(t('界面语言:'))
        self._accent_color_label.setText(t('强调色:'))
        self._bg_color_label.setText(t('背景色:'))
        self._font_group.setTitle(t('字体设置'))
        self._font_size_label.setText(t('字体大小:'))
        self._line_height_label.setText(t('行距:'))
        self._line_height_combo.setToolTip(t('原文/译文框的行距倍数'))
        self._fill_line_height_combo()
        self._hotkey_group.setTitle(t('快捷键设置'))
        self._hotkey_label.setText(t('唤醒翻译窗口:'))
        self._writing_hotkey_label.setText(t('划词写作:'))
        self._selection_translate_hotkey_label.setText(t('选中翻译:'))
        self._ai_chat_hotkey_label.setText(t('AI 对话:'))
        self._hotkey_hint_label.setText(t('点击按钮后按下新的快捷键组合，点击 × 可清除'))
        self._blacklist_group.setTitle(t('划词黑名单'))
        self._blacklist_hint_label.setText(t('左侧为划词黑名单（这些程序中不显示划词图标）；点击 → 移出后出现在右侧，可从右侧点击 ← 重新加入黑名单。进程名可在任务管理器「详细信息」中查看。'))
        self._blacklist_app_edit.setPlaceholderText(t('应用名称'))
        self._blacklist_exe_edit.setPlaceholderText(t('进程名，如 notepad.exe'))
        self._blacklist_add_btn.setText(t('添加'))
        self._toolbar_group.setTitle(t('划词工具栏'))
        self._trigger_mode_label.setText(t('划词触发方式:'))
        self._open_actions_dir_btn.setText(t('打开自定义功能目录'))
        self._open_skills_dir_btn.setText(t('打开技能目录'))
        self._open_mcp_cfg_btn.setText(t('打开 MCP 配置'))
        self._chat_group.setTitle(t('AI 对话'))
        self._chat_shared_api_check.setText(t('与翻译共用 API 配置'))
        self._chat_shared_api_hint_label.setText(t('取消后可使用独立于翻译功能的 API Key、Base URL、Model 和 Timeout'))
        self._chat_hint_label.setText(t('对话历史不限条数；超过约 70% 上下文窗口时，自动按开源摘要缓冲策略\n（LangChain ConversationSummaryBufferMemory 模式）压缩较早对话为摘要，最近消息原文保留。'))
        self._ctx_label.setText(t('模型上下文长度:'))
        self._chat_timeout_spin.setSuffix(t(' 秒'))
        self._chat_api_test_btn.setText(t('测试连接'))
        self._chat_api_test_btn.setToolTip(t('发送一条最小请求验证此 API 是否可用，通过后自动更新模型上下文长度'))
        self._writing_group.setTitle(t('写作设置'))
        self._keep_original_check.setText(t('保留原文'))
        self._writing_hint_label.setText(t('勾选后，写作时会在原文下方另起一行插入翻译结果'))
        self._newline_hotkey_label.setText(t('换行快捷键:'))
        self._animation_check.setText(t('动画输入（逐字输入效果）'))
        self._polishing_group.setTitle(t('润色设置'))
        self._polishing_show_diff_check.setText(t('显示润色差异'))
        self._polishing_show_diff_hint_label.setText(t('勾选后，润色完成时将对原文与结果做词/短语级比对：浅红为删除片段，浅绿为新增片段'))
        self._translator_window_group.setTitle(t('翻译窗口设置'))
        self._fixed_height_check.setText(t('固定窗口高度'))
        self._fixed_height_hint_label.setText(t('勾选后，原文框固定180px，译文框固定360px，不随内容自动调整'))
        self._remember_size_check.setText(t('固定窗口大小（上一次调整的大小）'))
        self._remember_size_hint_label.setText(t('勾选后，翻译窗口会记住用户最后一次手动调整的大小，下次唤醒时恢复'))
        self._remember_position_check.setText(t('记忆窗口位置'))
        self._remember_position_hint_label.setText(t('勾选后，翻译窗口会记住上次关闭时的位置。程序重启后位置重置'))
        self._always_on_top_check.setText(t('始终置顶'))
        self._always_on_top_hint_label.setText(t('勾选后，翻译窗口始终显示在所有窗口最上层。不勾选时，窗口可被其他窗口覆盖，通过快捷键、双击托盘图标或点击任务栏图标可重新唤醒'))
        self._word_popup_check.setText(t('启用划词查词（应用内）'))
        self._word_popup_hint_label.setText(t('勾选后，在原文框或译文框中选中单个英文单词时，自动弹出单词释义和发音弹窗'))
        self._word_popup_global_check.setText(t('启用划词查词（应用外）'))
        self._word_popup_global_hint_label.setText(t('勾选后，在翻译窗口外的桌面任意位置（如浏览器、文档）选中单个英文单词时，自动弹出单词释义和发音弹窗'))
        self._tts_group.setTitle(t('朗读 (TTS)'))
        self._tts_hint_label.setText(t('Edge tts需联网，使用神经网络朗读；合成或播放失败时会自动改用系统语音。'))
        self._tts_engine_label.setText(t('引擎:'))
        self._tts_voice_label.setText(t('Edge 音色:'))
        self._tts_rate_label.setText(t('语速:'))
        self._tts_volume_label.setText(t('音量:'))
        self._sys_group.setTitle(t('系统设置'))
        self._auto_start_check.setText(t('开机自动启动'))
        self._disable_update_check.setText(t('禁用更新检查'))
        self._cancel_btn.setText(t('取消'))
        self._save_btn.setText(t('保存'))

        # ── 下拉框：只重译显示，功能值不变 ──
        # 语言下拉（仅「跟随系统」项需翻译），保留当前选择且不触发切换
        self._language_combo.blockSignals(True)
        _lang_data = self._language_combo.currentData()
        self._language_combo.setItemText(0, t('跟随系统'))
        for _i in range(self._language_combo.count()):
            if self._language_combo.itemData(_i) == _lang_data:
                self._language_combo.setCurrentIndex(_i)
                break
        self._language_combo.blockSignals(False)
        # 主题下拉：按索引重设显示（功能键 _theme_keys 不变）
        for _i, _key in enumerate(self._theme_keys):
            self._popup_style_combo.setItemText(_i, t(THEME_DISPLAY_NAMES[_key]))
        # 语种检测下拉：按 itemData 重译
        _ld_map = {'baidu': '百度', 'google': 'Google', 'bing': 'Bing', 'local': '本地'}
        for _i in range(self._lang_detect_combo.count()):
            _d = self._lang_detect_combo.itemData(_i)
            if _d in _ld_map:
                self._lang_detect_combo.setItemText(_i, t(_ld_map[_d]))
        # TTS 引擎下拉：按索引（0=系统 1=Edge）
        self._tts_provider_combo.setItemText(0, t('系统语音 (离线)'))
        self._tts_provider_combo.setItemText(1, t('Microsoft Edge 在线'))
        # TTS 音色下拉：重建并保留选中
        _cur_voice = self._tts_edge_voice_combo.currentData()
        self._reload_tts_edge_voice_combo(str(_cur_voice) if _cur_voice else '')
        # 划词触发方式下拉：按 itemData 重译
        _tm_map = {'toolbar': '悬浮工具栏（翻译/润色/总结/AI对话/自定义）', 'button': '翻译图标按钮（经典模式）'}
        for _i in range(self._trigger_mode_combo.count()):
            _d = self._trigger_mode_combo.itemData(_i)
            if _d in _tm_map:
                self._trigger_mode_combo.setItemText(_i, t(_tm_map[_d]))
        # 黑名单列表（含计数标题与行内提示）
        self._reload_blacklist_ui()

    def _update_custom_color_visibility(self):
        """根据当前主题选择更新颜色选择器的可见性"""
        is_custom = self._theme_keys[self._popup_style_combo.currentIndex()] == 'custom'
        self._accent_color_label.setVisible(is_custom)
        self._accent_color_btn.setVisible(is_custom)
        self._bg_color_label.setVisible(is_custom)
        self._bg_color_btn.setVisible(is_custom)

    def _update_color_btn_style(self, btn, hex_color):
        """色块选中标识（清单 19）：2px 外圈 ring + 内部 ✓，✓ 按亮度自动黑白。"""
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
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {hex_color};
                border: 2px solid {self._theme.get('accent_color', '#007AFF')};
                border-radius: {_T.R_CTRL}px;
            }}
            QPushButton:hover {{
                border-color: {fg};
            }}
        """)

    def _attach_key_eye(self, edit):
        """给 API Key 输入框挂睁眼/闭眼明文切换按钮（与翻译 API Key 同款）"""
        edit.setTextMargins(0, 0, 32, 0)
        action = QAction(edit)
        action.setIcon(self._get_eye_icon(False))
        action.setToolTip(t('显示/隐藏 API Key'))
        action.triggered.connect(
            lambda _checked=False, e=edit, a=action: self._toggle_key_visibility(e, a))
        edit.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
        return action

    def _toggle_key_visibility(self, edit, action):
        """通用明文切换：翻译/识图/对话三个 Key 共用"""
        if edit.echoMode() == QLineEdit.EchoMode.Password:
            edit.setEchoMode(QLineEdit.EchoMode.Normal)
            action.setIcon(self._get_eye_icon(True))
        else:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            action.setIcon(self._get_eye_icon(False))

    def _toggle_api_key_visibility(self):
        """切换 API Key 显示/隐藏"""
        current_mode = self._api_key_edit.echoMode()
        if current_mode == QLineEdit.EchoMode.Password:
            # 显示密码
            self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self._api_key_toggle_action.setIcon(self._get_eye_icon(True))
        else:
            # 隐藏密码
            self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self._api_key_toggle_action.setIcon(self._get_eye_icon(False))

    def _get_eye_icon(self, visible: bool) -> QIcon:
        """获取眼睛图标
        
        Args:
            visible: True 表示显示睁眼图标，False 表示显示闭眼图标
        """
        if visible:
            # 睁眼图标
            svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
                <path fill="''' + self._theme['text_secondary'] + '''" d="M12 4.5C7 4.5 2.73 7.61 1 12c1.73 4.39 6 7.5 11 7.5s9.27-3.11 11-7.5c-1.73-4.39-6-7.5-11-7.5zM12 17c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5zm0-8c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3z"/>
            </svg>'''
        else:
            # 闭眼图标（带斜线）
            svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
                <path fill="''' + self._theme['text_secondary'] + '''" d="M12 7c2.76 0 5 2.24 5 5 0 .65-.13 1.26-.36 1.83l2.92 2.92c1.51-1.26 2.7-2.89 3.43-4.75-1.73-4.39-6-7.5-11-7.5-1.4 0-2.74.25-3.98.7l2.16 2.16C10.74 7.13 11.35 7 12 7zM2 4.27l2.28 2.28.46.46C3.08 8.3 1.78 10.02 1 12c1.73 4.39 6 7.5 11 7.5 1.55 0 3.03-.3 4.38-.84l.42.42L19.73 22 21 20.73 3.27 3 2 4.27zM7.53 9.8l1.55 1.55c-.05.21-.08.43-.08.65 0 1.66 1.34 3 3 3 .22 0 .44-.03.65-.08l1.55 1.55c-.67.33-1.41.53-2.2.53-2.76 0-5-2.24-5-5 0-.79.2-1.53.53-2.2zm4.31-.78l3.15 3.15.02-.16c0-1.66-1.34-3-3-3l-.17.01z"/>
            </svg>'''
        
        # 使用 QSvgRenderer 渲染高清图标
        renderer = QSvgRenderer(svg.encode('utf-8'))
        pixmap = QPixmap(24, 24)  # 使用更大的尺寸确保清晰度
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        
        return QIcon(pixmap)

    def _pick_themed_color(self, initial: str, title: str) -> QColor:
        """取色对话框：非原生 + 白底 + 模态置顶，返回无效 QColor 表示取消。

        原生 Windows 取色窗无法置顶；而非原生窗若只加 Qt 置顶标志仍会被盖：
        owned window 跟随 owner 的 z 序，设置窗失焦降级会把取色窗一并拖出
        置顶带。故走 exec_topmost_dialog（豁免降级 + Win32 双重置顶）。
        背景按用户要求保持白色（标准浅 palette），不随主题变深。
        """
        try:
            from .utils.window_front import exec_topmost_dialog
        except ImportError:
            from src.utils.window_front import exec_topmost_dialog
        dlg = QColorDialog(QColor(initial), self)
        dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dlg.setWindowTitle(title)
        dlg.setPalette(QApplication.style().standardPalette())
        if exec_topmost_dialog(dlg, self) == QDialog.DialogCode.Accepted:
            return dlg.selectedColor()
        return QColor()

    def _pick_accent_color(self):
        """弹出颜色对话框选择强调色"""
        color = self._pick_themed_color(self._custom_accent, t('选择强调色'))
        if color.isValid():
            self._custom_accent = color.name()
            self._update_color_btn_style(self._accent_color_btn, self._custom_accent)

    def _pick_bg_color(self):
        """弹出颜色对话框选择背景色"""
        color = self._pick_themed_color(self._custom_bg, t('选择背景色'))
        if color.isValid():
            self._custom_bg = color.name()
            self._update_color_btn_style(self._bg_color_btn, self._custom_bg)

    def _save_settings(self):
        """保存设置"""
        try:
            selection_detector = get_selection_detector()
            selection_detector.pause()
        except Exception:
            pass

        try:
            # 快捷键 - 先获取旧的热键，用于判断是否需要重新注册
            old_hotkey = self._config.get('hotkey.translator_window', 'Ctrl+O')
            new_hotkey = self._hotkey_value

            # 写作快捷键
            old_writing_hotkey = self._config.get('hotkey.writing', 'Ctrl+I')
            new_writing_hotkey = self._writing_hotkey_value

            old_sel_tr_hotkey = self._config.get('hotkey.selection_translate', 'Ctrl+`')
            new_sel_tr_hotkey = self._selection_translate_hotkey_value

            old_ai_chat_hotkey = self._config.get('hotkey.ai_chat', 'Ctrl+Shift+P')
            new_ai_chat_hotkey = self._ai_chat_hotkey_value

            old_blacklist_exes = get_active_blacklist_exes(self._config.get('selection.blacklist'))
            new_blacklist_entries = self._collect_blacklist_entries_from_ui()
            new_blacklist_exes = get_active_blacklist_exes(new_blacklist_entries)

            # API 配置
            self._config.set('translator.base_url', self._api_url_edit.text().strip())
            self._config.set('translator.api_key', self._api_key_edit.text().strip())
            self._config.set('translator.model', self._model_edit.text().strip())
            self._config.set('translator.no_proxy', self._no_proxy_edit.text().strip())
            self._config.set('vision.use_shared_model', bool(self._vision_shared_check.isChecked()))
            self._config.set('vision.base_url', self._vision_api_url_edit.text().strip())
            self._config.set('vision.api_key', self._vision_api_key_edit.text().strip())
            self._config.set('vision.model', self._vision_model_edit.text().strip())
            _lde = self._lang_detect_combo.currentData()
            self._config.set('language_detection.engine', str(_lde or 'local'))

            selected_key = self._theme_keys[self._popup_style_combo.currentIndex()]
            self._config.set('theme.popup_style', selected_key)
            if selected_key == 'custom':
                self._config.set('theme.custom_accent', self._custom_accent)
                self._config.set('theme.custom_bg', self._custom_bg)

            # 字体大小
            self._config.set('font.size', self._font_size_spin.value())

            # 行距：写配置并广播，已打开的翻译窗立即重刷
            try:
                from .utils.line_height import line_height_manager
            except ImportError:
                from src.utils.line_height import line_height_manager
            line_height_manager().set_value(self._line_height_combo.currentData())

            # 快捷键
            self._config.set('hotkey.translator_window', new_hotkey)
            self._config.set('hotkey.writing', new_writing_hotkey)
            self._config.set('hotkey.selection_translate', new_sel_tr_hotkey)
            self._config.set('hotkey.ai_chat', new_ai_chat_hotkey)
            self._config.set('selection.blacklist', new_blacklist_entries)

            # 划词触发方式（悬浮工具栏 / 图标按钮）
            _trigger_mode = str(self._trigger_mode_combo.currentData() or 'toolbar')
            self._config.set('selection.trigger_mode', _trigger_mode)

            # AI 对话模型上下文长度
            self._config.set('chat.model_context_limit', int(self._ctx_limit_spin.value()))

            # AI 对话独立 API 配置
            self._config.set('chat.use_shared_api', bool(self._chat_shared_api_check.isChecked()))
            self._config.set('chat.api_key', self._chat_api_key_edit.text().strip())
            self._config.set('chat.base_url', self._chat_api_url_edit.text().strip())
            self._config.set('chat.model', self._chat_model_edit.text().strip())
            self._config.set('chat.timeout', int(self._chat_timeout_spin.value()))

            # 工具栏按钮自定义：actions/ 目录 .py 扩展显示开关
            _action_map = {
                _fname: bool(_cb.isChecked())
                for _fname, _cb in getattr(self, '_action_check_items', [])
            }
            self._config.set('selection.custom_actions', _action_map)

            # 写作设置
            keep_original = self._keep_original_check.isChecked()
            self._config.set('writing.keep_original', keep_original)
            self._config.set('writing.newline_hotkey', self._newline_hotkey_combo.currentText())
            self._config.set('writing.animation', self._animation_check.isChecked())

            self._config.set('tts.provider', 'edge' if self._tts_provider_combo.currentIndex() == 1 else 'system')
            _vd = self._tts_edge_voice_combo.currentData()
            _voice = "" if _vd is None else str(_vd).strip()
            self._config.set('tts.edge_voice', _voice)
            self._config.set('tts.edge_rate', edge_percent_from_slider(self._tts_rate_slider.value()))
            self._config.set('tts.edge_volume', edge_percent_from_slider(self._tts_volume_slider.value()))

            # 润色设置
            polishing_show_diff = self._polishing_show_diff_check.isChecked()
            self._config.set('polishing.show_diff', polishing_show_diff)

            # 翻译窗口固定高度模式
            fixed_height_mode = self._fixed_height_check.isChecked()
            self._config.set('translator_window.fixed_height_mode', fixed_height_mode)

            # 翻译窗口记忆位置
            remember_position = self._remember_position_check.isChecked()
            self._config.set('translator_window.remember_window_position', remember_position)
            
            # 翻译窗口记忆大小
            remember_size = self._remember_size_check.isChecked()
            self._config.set('translator_window.remember_window_size', remember_size)

            # 翻译窗口始终置顶
            always_on_top = self._always_on_top_check.isChecked()
            self._config.set('translator_window.always_on_top', always_on_top)

            # 划词查词（应用内 / 应用外分开）
            word_popup_enabled = self._word_popup_check.isChecked()
            self._config.set('word_popup.enabled', word_popup_enabled)
            word_popup_global_enabled = self._word_popup_global_check.isChecked()
            self._config.set('word_popup.global_enabled', word_popup_global_enabled)

            auto_start = self._auto_start_check.isChecked()
            self._config.set('startup.auto_start', auto_start)
            setup_auto_start(auto_start)

            disable_update = self._disable_update_check.isChecked()
            self._config.set('updater.enabled', not disable_update)

            self._config.save()

            # 重新初始化翻译器和写作服务（API 配置可能已变更）
            try:
                reinitialize_translator()
            except Exception:
                pass
            try:
                writing_service = get_writing_service()
                writing_service.reinitialize()
            except Exception:
                pass

            # 如果热键改变了，重新注册热键
            hotkey_manager = get_hotkey_manager()
            if old_hotkey != new_hotkey:
                try:
                    if hotkey_manager.update_hotkey(new_hotkey, "translator_window"):
                        log_info(f"翻译窗口热键已更新: {old_hotkey} -> {new_hotkey}")
                    else:
                        log_error(f"翻译窗口热键更新失败: {old_hotkey} -> {new_hotkey}")
                except Exception as e:
                    log_error(f"更新翻译窗口热键失败: {e}")

            if old_writing_hotkey != new_writing_hotkey:
                try:
                    if hotkey_manager.update_hotkey(new_writing_hotkey, "writing"):
                        log_info(f"写作热键已更新: {old_writing_hotkey} -> {new_writing_hotkey}")
                    else:
                        log_error(f"写作热键更新失败: {old_writing_hotkey} -> {new_writing_hotkey}")
                except Exception as e:
                    log_error(f"更新写作热键失败: {e}")

            if old_sel_tr_hotkey != new_sel_tr_hotkey:
                try:
                    if hotkey_manager.update_hotkey(new_sel_tr_hotkey, "selection_translate"):
                        log_info(f"选中翻译热键已更新: {old_sel_tr_hotkey} -> {new_sel_tr_hotkey}")
                    else:
                        log_error(f"选中翻译热键更新失败: {old_sel_tr_hotkey} -> {new_sel_tr_hotkey}")
                except Exception as e:
                    log_error(f"更新选中翻译热键失败: {e}")

            if old_ai_chat_hotkey != new_ai_chat_hotkey:
                try:
                    if hotkey_manager.update_hotkey(new_ai_chat_hotkey, "ai_chat"):
                        log_info(f"AI 对话热键已更新: {old_ai_chat_hotkey} -> {new_ai_chat_hotkey}")
                    else:
                        log_error(f"AI 对话热键更新失败: {old_ai_chat_hotkey} -> {new_ai_chat_hotkey}")
                except Exception as e:
                    log_error(f"更新 AI 对话热键失败: {e}")

            # 无论热键是否变化，都重装一次监听器：
            # 钩子可能被 Windows 静默卸载（快捷键失效但其他功能正常），
            # 用户重新保存设置时应能顺手修复，而不是因"组合没变"被跳过。
            try:
                if not hotkey_manager.reinstall_all():
                    log_error("保存设置后重装热键监听器失败")
            except Exception as e:
                log_error(f"保存设置后重装热键监听器失败: {e}")

            if old_blacklist_exes != new_blacklist_exes:
                try:
                    text_capture = get_text_capture()
                    if text_capture.is_ready():
                        text_capture.update_selection_blacklist(new_blacklist_exes)
                    log_info(f"划词黑名单已更新: {len(old_blacklist_exes)} -> {len(new_blacklist_exes)} 项")
                except Exception as e:
                    log_error(f"更新划词黑名单失败: {e}")

            # 更新所有窗口主题
            self._update_all_themes()

            # 使用简洁的保存成功提示
            self._show_save_success_toast()
        finally:
            try:
                selection_detector = get_selection_detector()
                selection_detector.resume()
            except Exception:
                pass

    def _update_all_themes(self):
        """通过信号广播通知所有窗口更新主题"""
        try:
            from .utils.theme import get_theme_manager
        except ImportError:
            from src.utils.theme import get_theme_manager
        get_theme_manager().notify_theme_changed()

    def _show_message_dialog(self, title: str, message: str, msg_type: str = "info"):
        """显示 toast 消息提示"""
        # 先关闭设置对话框
        self.hide()
        # 延迟显示 Toast（确保对话框已完全关闭）
        QTimer.singleShot(100, lambda: ToastWidget.show_message(title, message, msg_type))

    def _show_save_success_toast(self):
        """显示保存成功提示（简洁版：只显示绿色\"保存成功\"）"""
        # 先关闭设置对话框
        self.hide()
        # 延迟显示简洁 Toast
        QTimer.singleShot(100, lambda: SimpleToastWidget.show_message(t('保存成功')))

    # ── 扩展目录快捷入口 ──
    def _open_dir_safe(self, path):
        try:
            from pathlib import Path
            Path(path).mkdir(parents=True, exist_ok=True)
            os.startfile(str(path))
        except Exception as e:
            log_error(f"打开目录失败: {e}")

    def _on_open_actions_dir(self):
        try:
            self._open_dir_safe(get_custom_action_manager().actions_dir)
        except Exception as e:
            log_error(f"打开 actions 目录失败: {e}")

    def _on_open_skills_dir(self):
        try:
            from .core.skills import get_skill_manager
        except ImportError:
            from src.core.skills import get_skill_manager
        try:
            self._open_dir_safe(get_skill_manager().skills_dir)
        except Exception as e:
            log_error(f"打开 skills 目录失败: {e}")

    def _on_open_mcp_config(self):
        try:
            cfg_path = get_mcp_manager().config_path
            os.startfile(str(cfg_path))
            # 修改配置后需要重连，这里顺便触发一次延迟重连
            QTimer.singleShot(2000, lambda: get_mcp_manager().reconnect())
        except Exception as e:
            log_error(f"打开 MCP 配置失败: {e}")

    def show_window(self):
        """显示设置窗口；如果已打开则复用并唤醒。"""
        was_visible = self.isVisible()
        self._load_settings()
        if self._applied_theme_signature != self._get_theme_signature():
            self._theme = get_theme()
            self._apply_theme()

        if not self.isVisible():
            self._center_window()

        self.show()
        # 次级窗入场（与历史/词汇/帮助等同套）；只在隐藏→显示时播，
        # 已打开时的唤醒不重播；启动离屏预渲染走 show() 不经过这里
        if not was_visible:
            try:
                from .ui.entrance import play_window_entrance
            except ImportError:
                from src.ui.entrance import play_window_entrance
            play_window_entrance(self)
        # 唤醒时刻短暂置前一次
        try:
            from .utils.window_front import bring_to_front_once
        except ImportError:
            from src.utils.window_front import bring_to_front_once
        bring_to_front_once(self)

    def _show_modal_message_box(self, icon, title, text):
        """置顶显示模态消息框，避免被「始终置顶」的翻译窗口盖住导致应用锁死。"""
        log_info(f"[settings] _show_modal_message_box title={title!r}")
        try:
            from .utils.window_front import show_modal_message_box
        except ImportError:
            from src.utils.window_front import show_modal_message_box
        ret = show_modal_message_box(self, icon, title, text)
        log_info(f"[settings] _show_modal_message_box 返回 ret={ret}")
        return ret

    def closeEvent(self, event):
        """隐藏而非销毁，保持单例可用"""
        event.ignore()
        self.hide()


_settings_dialog_instance: Optional[SettingsDialog] = None


def get_settings_dialog() -> SettingsDialog:
    """获取设置对话框单例"""
    global _settings_dialog_instance
    if _settings_dialog_instance is None:
        _settings_dialog_instance = SettingsDialog()
    return _settings_dialog_instance


# Toast 组件已抽取到 ui/toast.py（主窗复制/收藏等反馈共用），re-export 保持兼容
try:
    from .ui.toast import FadeableToastBase, SimpleToastWidget, ToastWidget, UndoToastWidget
except ImportError:
    from src.ui.toast import FadeableToastBase, SimpleToastWidget, ToastWidget, UndoToastWidget


class CustomActionWorker(QThread):
    """自定义工具栏功能的后台执行线程（用户扩展 run(text) 可能耗时）"""

    done = pyqtSignal(object, str, str)   # (action, 选中文本, 结果)
    failed = pyqtSignal(object, str)      # (action, 错误信息)

    def __init__(self, action, text: str):
        super().__init__()
        self._action = action
        self._text = text

    def run(self):
        try:
            result = self._action.run(self._text)
            self.done.emit(self._action, self._text, str(result or ""))
        except Exception as e:
            self.failed.emit(self._action, str(e))


from PyQt6.QtCore import QAbstractNativeEventFilter as _QAbstractNativeEventFilter


class _WtsSessionEventFilter(_QAbstractNativeEventFilter):
    """原生事件过滤器：捕获 WM_WTSSESSION_CHANGE（锁屏/解锁即时通知）。

    配合 WTSRegisterSessionNotification 使用，弥补 10 秒轮询
    可能漏掉短锁屏/短 UAC 安全桌面切换的缺口。
    """

    WM_WTSSESSION_CHANGE = 0x02B1
    WTS_SESSION_LOCK = 0x7
    WTS_SESSION_UNLOCK = 0x8

    def __init__(self, controller):
        super().__init__()
        self._controller = controller

    def nativeEventFilter(self, eventType, message):
        try:
            if eventType == b'windows_generic_MSG':
                import ctypes
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == self.WM_WTSSESSION_CHANGE:
                    if msg.wParam == self.WTS_SESSION_LOCK:
                        self._controller._on_wts_session_lock()
                    elif msg.wParam == self.WTS_SESSION_UNLOCK:
                        self._controller._on_wts_session_unlock()
        except Exception:
            pass
        return False, 0


class MainController(QObject):
    """主控制器"""

    writing_completed = pyqtSignal(object)
    initialized = pyqtSignal()

    def __init__(self):
        super().__init__()
        import time as _t; _start = _t.time()
        def _lap(label):
            nonlocal _start
            now = _t.time(); dt = now - _start; _start = now
            _startup_log(f"{label}: {dt*1000:.0f}ms")

        self._config = get_config(); _lap("get_config")
        self._selection_detector = get_selection_detector(); _lap("selection_detector")
        self._translate_button = get_translate_button(); _lap("translate_button")
        self._tray_icon = get_tray_icon(); _lap("tray_icon")
        self._translator = get_translator(); _lap("translator")
        self._text_capture = get_text_capture(); _lap("text_capture")
        self._hotkey_manager = get_hotkey_manager(); _lap("hotkey_manager")
        self._writing_service = get_writing_service(); _lap("writing_service")

        # 提醒管理器：按配置恢复提醒列表
        self._reminder_manager = get_reminder_manager()
        self._reminder_manager.configure(self._config.get('reminder.items', []))
        # 划词悬浮工具栏（toolbar 模式下划词时弹出）
        self._selection_toolbar = get_selection_toolbar()
        self._action_worker: Optional[CustomActionWorker] = None

        # MCP 客户端管理器：延迟启动，避免拖慢启动速度
        QTimer.singleShot(3000, self._start_mcp_manager)

        # TextCapture 初始化时会自动启动 selection-hook；若用户上次关闭了划词，立即停掉
        if not self._config.get('selection.enabled', True):
            self._text_capture.stop_selection_hook()
            self._selection_detector.set_enabled(False)

        # 翻译窗口实例
        self._translator_window = get_translator_window()
        self._current_worker = None
        self._last_text: str = ""

        # 系统恢复检测
        self._last_health_check_time = time.time()
        self._session_was_locked = False
        self._system_health_timer = QTimer()
        self._system_health_timer.timeout.connect(self._on_system_health_check)
        self._system_health_timer.start(10000)

        # WTS 会话通知：锁屏/解锁即时感知（10 秒轮询保留作兜底）
        self._setup_session_notification()

        self._connect_signals(); _lap("connect_signals")
        self._check_config(); _lap("check_config")
        self._setup_hotkey(); _lap("setup_hotkey")
        _flush_startup_log()  # 将缓存计时写入日志文件
        try:
            try:
                from .utils.tts_media import ensure_tts_media_bridge
            except ImportError:
                from src.utils.tts_media import ensure_tts_media_bridge
            ensure_tts_media_bridge(); _lap("tts_media_bridge")
        except Exception:
            pass
        except Exception:
            pass

    def _connect_signals(self):
        self._selection_detector.selection_finished.connect(self._on_selection_finished)
        self._translate_button.clicked.connect(self._on_translate_button_clicked)
        self._selection_toolbar.translate_requested.connect(self._on_toolbar_translate)
        self._selection_toolbar.polish_requested.connect(self._on_toolbar_polish)
        self._selection_toolbar.summarize_requested.connect(self._on_toolbar_summarize)
        self._selection_toolbar.chat_requested.connect(self._on_toolbar_chat)
        self._selection_toolbar.action_requested.connect(self._on_toolbar_action)
        self._tray_icon.enabled_changed.connect(self._on_enabled_changed)
        self._tray_icon.settings_requested.connect(self._on_settings_requested)
        self._tray_icon.exit_requested.connect(self._on_exit_requested)
        self._tray_icon.translator_window_requested.connect(self._on_translator_window_requested)
        self._tray_icon.history_requested.connect(self._on_history_requested)
        self._tray_icon.vocabulary_requested.connect(self._on_vocabulary_requested)
        self._tray_icon.chat_requested.connect(self._on_chat_requested)
        self._tray_icon.help_requested.connect(self._on_help_requested)
        self._tray_icon.reminder_requested.connect(self._on_reminder_requested)
        # 翻译窗口关闭信号
        self._translator_window.closed.connect(self._on_translator_window_closed)
        self._translator_window.settings_requested.connect(self._on_settings_requested)
        self._hotkey_manager.hotkey_triggered.connect(self._on_hotkey_triggered)
        self._hotkey_manager.writing_hotkey_triggered.connect(self._on_writing_hotkey_triggered)
        self._hotkey_manager.selection_translate_hotkey_triggered.connect(
            self._on_selection_translate_hotkey_triggered
        )
        self._hotkey_manager.ai_chat_hotkey_triggered.connect(self._on_ai_chat_hotkey_triggered)
        self.writing_completed.connect(self._on_writing_completed)
        get_vocabulary_window().open_in_translator.connect(self._on_vocabulary_open_in_translator)

    def _start_mcp_manager(self):
        """延迟启动 MCP 客户端管理器（后台线程连接已配置的 MCP 服务器）"""
        try:
            get_mcp_manager().start()
        except Exception as e:
            log_error(f"启动 MCP 管理器失败: {e}")

    def _check_config(self):
        """检查配置（API 配置已硬编码，无需检查）"""
        pass

    def _setup_hotkey(self):
        """设置全局热键"""
        is_auto_start = self._config.get('startup.auto_start', False)
        self._hotkey_retry_count = 0

        if is_auto_start:
            # 开机自启时延迟注册热键，等待 Windows 桌面环境完全就绪
            log_info("开机自启模式，延迟 5 秒注册热键")
            QTimer.singleShot(5000, self._register_all_hotkeys)
        else:
            self._register_all_hotkeys()

    def _register_all_hotkeys(self):
        """注册所有热键（支持重试）"""
        # AI 对话默认快捷键改为 Ctrl+Shift+P：配置仍是旧默认值视为未自定义，自动迁移
        if (self._config.get('hotkey.ai_chat', 'Ctrl+Shift+P') or '') in ('Ctrl+Shift+A', 'Ctrl+U'):
            self._config.set('hotkey.ai_chat', 'Ctrl+Shift+P')
        hotkey = self._config.get('hotkey.translator_window', 'Ctrl+O') or ''
        if hotkey.strip():
            success1 = self._hotkey_manager.register_hotkey(hotkey, name="translator_window")
            log_debug(f"注册翻译窗口热键: {hotkey}, 结果: {success1}")
        else:
            self._hotkey_manager.unregister_hotkey("translator_window")
            success1 = True
            log_debug("翻译窗口热键未设置，已跳过注册")

        writing_hotkey = self._config.get('hotkey.writing', 'Ctrl+I') or ''
        if writing_hotkey.strip():
            success2 = self._hotkey_manager.register_hotkey(writing_hotkey, name="writing")
            log_debug(f"注册写作热键: {writing_hotkey}, 结果: {success2}")
        else:
            self._hotkey_manager.unregister_hotkey("writing")
            success2 = True
            log_debug("写作热键未设置，已跳过注册")

        sel_tr_hotkey = self._config.get('hotkey.selection_translate', 'Ctrl+`') or ''
        if sel_tr_hotkey.strip():
            success3 = self._hotkey_manager.register_hotkey(sel_tr_hotkey, name="selection_translate")
            log_debug(f"注册选中翻译热键: {sel_tr_hotkey}, 结果: {success3}")
        else:
            self._hotkey_manager.unregister_hotkey("selection_translate")
            success3 = True
            log_debug("选中翻译热键未设置，已跳过注册")

        ai_chat_hotkey = self._config.get('hotkey.ai_chat', 'Ctrl+Shift+P') or ''
        if ai_chat_hotkey.strip():
            success4 = self._hotkey_manager.register_hotkey(ai_chat_hotkey, name="ai_chat")
            log_debug(f"注册 AI 对话热键: {ai_chat_hotkey}, 结果: {success4}")
        else:
            self._hotkey_manager.unregister_hotkey("ai_chat")
            success4 = True
            log_debug("AI 对话热键未设置，已跳过注册")

        if not success1 or not success2 or not success3 or not success4:
            self._hotkey_retry_count += 1
            if self._hotkey_retry_count <= 3:
                delay = self._hotkey_retry_count * 5000  # 5s, 10s, 15s
                log_info(f"部分热键注册失败，第 {self._hotkey_retry_count} 次重试将在 {delay//1000} 秒后执行")
                QTimer.singleShot(delay, self._register_all_hotkeys)
            else:
                log_error("热键注册多次重试失败，请手动重启软件")

    def _on_system_health_check(self):
        """系统健康检查 - 检测休眠恢复和锁屏解锁

        两种场景：
        1. 系统休眠/睡眠恢复：进程被挂起，QTimer 不触发，通过定时器间隔检测
        2. 屏幕锁定/解锁：进程正常运行，QTimer 正常触发，通过 OpenInputDesktop API 检测

        两种场景下 pynput 的 WH_KEYBOARD_LL 钩子（热键）
        都可能被 Windows 系统移除，需要在恢复后重新注册。
        """
        current_time = time.time()
        gap = current_time - self._last_health_check_time
        self._last_health_check_time = current_time

        # 轻量检查：热键监听线程死亡（回调异常等）时立即重建，开销极小。
        # 钩子被静默卸载但线程仍活着的情况由 HotkeyManager 的 5 分钟看门狗兜底。
        try:
            self._hotkey_manager.check_liveness()
        except Exception:
            pass

        # 场景1：检测系统休眠/睡眠恢复（定时器间隔远超预期）
        if gap > 120:  # 超过 2 分钟
            log_info(f"检测到系统从休眠恢复（间隔 {gap:.0f} 秒）")
            self._session_was_locked = False
            QTimer.singleShot(2000, self._on_session_restored)
            return

        # 场景2：检测 Windows 锁屏/解锁（通过 OpenInputDesktop API）
        self._check_session_lock_state()

    def _check_session_lock_state(self):
        """检测 Windows 会话锁定状态变化

        使用 OpenInputDesktop API 判断当前桌面是否可访问：
        - 正常桌面：OpenInputDesktop 返回有效句柄
        - 锁屏/安全桌面：OpenInputDesktop 返回 NULL（无权访问 Winlogon 桌面）
        """
        try:
            import ctypes
            # DESKTOP_READOBJECTS = 0x0001
            hdesk = ctypes.windll.user32.OpenInputDesktop(0, False, 0x0001)
            is_unlocked = bool(hdesk)
            if hdesk:
                ctypes.windll.user32.CloseDesktop(hdesk)

            was_locked = self._session_was_locked
            self._session_was_locked = not is_unlocked

            # 检测到从锁屏 → 解锁的状态转换
            if was_locked and is_unlocked:
                log_info("检测到屏幕解锁，重新注册热键并重启鼠标监听")
                QTimer.singleShot(2000, self._on_session_restored)
        except Exception:
            pass

    def _on_session_restored(self):
        """会话恢复后的统一处理（休眠恢复/屏幕解锁共用）"""
        # 重建 pynput 热键监听器（stop + 新建 + start）
        # Windows 锁屏/休眠会静默卸载 WH_KEYBOARD_LL 钩子
        self._hotkey_retry_count = 0
        if not self._hotkey_manager.reinstall_all():
            log_error("会话恢复后重装热键监听器失败（5 分钟看门狗会继续重试）")

    # ── WTS 会话通知（锁屏/解锁即时感知）──────────────────────
    # 10 秒轮询可能漏掉两次轮询之间的短锁屏/短 UAC 安全桌面切换，
    # 改用 WTSRegisterSessionNotification 接收 WM_WTSSESSION_CHANGE，
    # 每次锁定/解锁都能即时触发钩子重装；轮询保留作兜底。

    def _setup_session_notification(self):
        """注册 WTS 会话通知（仅 Windows；失败时自动退回轮询兜底）"""
        self._wts_registered = False
        self._session_msg_window = None
        self._session_native_filter = None
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            from PyQt6.QtCore import QAbstractNativeEventFilter

            # 隐藏消息窗口：WTS 通知需要一个真实 HWND（无需可见）
            win = QWidget()
            win.setWindowTitle("QTranslatorSessionNotify")
            hwnd = int(win.winId())
            self._session_msg_window = win

            wtsapi32 = ctypes.windll.wtsapi32
            wtsapi32.WTSRegisterSessionNotification.argtypes = [
                ctypes.c_void_p, ctypes.c_uint32]
            wtsapi32.WTSRegisterSessionNotification.restype = ctypes.c_int
            # NOTIFY_FOR_THIS_SESSION = 1
            ok = wtsapi32.WTSRegisterSessionNotification(hwnd, 1)
            if not ok:
                log_warning("WTS 会话通知注册失败，锁屏检测退回 10 秒轮询")
                return

            self._session_native_filter = _WtsSessionEventFilter(self)
            QApplication.instance().installNativeEventFilter(self._session_native_filter)
            self._wts_registered = True
            log_debug("WTS 会话通知已注册（锁屏/解锁即时感知）")
        except Exception as e:
            log_warning(f"WTS 会话通知初始化失败，退回轮询检测: {e}")

    def _on_wts_session_lock(self):
        """WTS: 会话锁定（进入锁屏/安全桌面）"""
        self._session_was_locked = True
        log_debug("WTS: 会话已锁定")

    def _on_wts_session_unlock(self):
        """WTS: 会话解锁，延迟 2 秒待系统稳定后重装热键钩子"""
        log_info("WTS: 检测到屏幕解锁，重新注册热键")
        self._session_was_locked = False
        QTimer.singleShot(2000, self._on_session_restored)

    def _cleanup_session_notification(self):
        """注销 WTS 会话通知并清理消息窗口"""
        if getattr(self, '_wts_registered', False):
            try:
                import ctypes
                hwnd = int(self._session_msg_window.winId())
                ctypes.windll.wtsapi32.WTSUnregisterSessionNotification(hwnd)
            except Exception:
                pass
            self._wts_registered = False
        if getattr(self, '_session_native_filter', None) is not None:
            try:
                QApplication.instance().removeNativeEventFilter(self._session_native_filter)
            except Exception:
                pass
            self._session_native_filter = None
        if getattr(self, '_session_msg_window', None) is not None:
            try:
                self._session_msg_window.close()
                self._session_msg_window.deleteLater()
            except Exception:
                pass
            self._session_msg_window = None

    def _pre_render_windows(self):
        """预创建并预渲染所有窗口，消除首次显示延迟"""
        import threading
        import sys as _sys

        _all_start = time.time()
        def _lap(label):
            nonlocal _all_start
            now = time.time(); dt = now - _all_start; _all_start = now
            _startup_log(f"pre_render:{label}: {dt*1000:.0f}ms")

        # 两阶段完成标记：pre_render / warmup
        self._ready_flags = {'pre_render': False, 'warmup': False}

        try:
            windows_to_prerender = []

            # 翻译窗口（已在 __init__ 创建，但未渲染）
            windows_to_prerender.append(self._translator_window)

            # 历史窗口（懒加载单例，此处触发创建）
            try:
                from .ui.history_window import get_history_window
            except ImportError:
                from src.ui.history_window import get_history_window
            try:
                windows_to_prerender.append(get_history_window())
            except Exception as e:
                log_error(f"预创建历史窗口失败: {e}")
            _lap("history_window")

            # 帮助窗口（懒加载单例，此处触发创建）
            try:
                from .ui.help_window import get_help_window
            except ImportError:
                from src.ui.help_window import get_help_window
            try:
                windows_to_prerender.append(get_help_window())
            except Exception as e:
                log_error(f"预创建帮助窗口失败: {e}")
            _lap("help_window")

            # 设置对话框
            try:
                windows_to_prerender.append(get_settings_dialog())
            except Exception as e:
                log_error(f"预创建设置对话框失败: {e}")
            _lap("settings_dialog")

            try:
                windows_to_prerender.append(get_vocabulary_window())
            except Exception as e:
                log_error(f"预创建单词收藏窗口失败: {e}")
            _lap("vocabulary_window")

            # 离屏预渲染
            offscreen_pos = QPoint(-9999, -9999)
            for widget in windows_to_prerender:
                try:
                    original_pos = widget.pos()
                    if widget is self._translator_window:
                        try:
                            widget._splitter.setStretchFactor(0, 0)
                            widget._splitter.setStretchFactor(1, 1)
                            if widget._fixed_height_mode:
                                widget._splitter.setSizes([180, 360])
                            else:
                                widget._splitter.setSizes([120, 180])
                        except Exception:
                            pass
                    widget.move(offscreen_pos)
                    widget.show()
                    QApplication.processEvents()
                    widget.hide()
                    widget.move(original_pos)
                except Exception as e:
                    log_error(f"预渲染窗口失败: {type(widget).__name__}: {e}")
            _lap(f"offscreen_render ({len(windows_to_prerender)} windows)")

            log_info("窗口预渲染完成")

            # 预热翻译器（后台线程，不阻塞启动）
            threading.Thread(target=self._warmup_translator_in_thread, daemon=True).start()
            _lap("start_warmup_thread")
        finally:
            self._ready_flags['pre_render'] = True

        # pre_render 完成即发射 initialized（warmup 后台继续）
        print("[Startup] pre_render done, emitting initialized", file=sys.stderr, flush=True)
        self.initialized.emit()

    def _warmup_translator_in_thread(self):
        """后台线程：预热语言检测 + API 连接"""
        _w = time.time()
        try:
            try:
                try:
                    from .utils.language_detector import detect_language
                except ImportError:
                    from src.utils.language_detector import detect_language
                detect_language("Hello")
                _dt = (time.time() - _w) * 1000
                _startup_log(f"warmup:lang_detect: {_dt:.0f}ms")
                log_info("语言检测预热完成")
            except Exception as e:
                _startup_log(f"warmup:lang_detect failed: {e}")
            try:
                if self._translator and self._translator._client:
                    _w2 = time.time()
                    self._translator._client.chat.completions.create(
                        model=self._translator._model,
                        messages=[
                            {"role": "system", "content": "You are a connection warmup probe."},
                            {"role": "user", "content": "ping"},
                        ],
                        temperature=0,
                        max_tokens=1,
                        timeout=2,
                    )
                    _dt2 = (time.time() - _w2) * 1000
                    _startup_log(f"warmup:api_ping: {_dt2:.0f}ms")
                    log_info("API连接预热完成")
                else:
                    _startup_log("warmup:api_ping skipped (no client)")
            except Exception as e:
                log_info(f"API连接预热失败: {e}")
        finally:
            self._ready_flags['warmup'] = True

    def _check_all_ready(self):
        """检查所有预热是否完成，完成后发射 initialized 信号"""
        if all(self._ready_flags.values()):
            self._check_ready_timer.stop()
            self.initialized.emit()

    def start(self):
        selection_enabled = self._config.get('selection.enabled', True)
        self._selection_detector.set_enabled(selection_enabled)
        self._selection_detector.start()
        if not selection_enabled:
            self._text_capture.stop_selection_hook()
        self._tray_icon.show()
        log_info(f"{APP_NAME} 已启动（划词{'已启用' if selection_enabled else '已禁用'}）")
        # 延迟预渲染所有窗口，消除首次打开延迟
        QTimer.singleShot(800, self._pre_render_windows)

    def stop(self):
        # 停止系统健康检查
        self._system_health_timer.stop()

        # 注销 WTS 会话通知
        self._cleanup_session_notification()

        self._selection_detector.stop()
        self._selection_detector.cleanup()

        # 停止热键监听
        self._hotkey_manager.stop()

        # 停止写作服务
        if self._writing_service:
            self._writing_service.stop_writing()

        if self._current_worker:
            self._current_worker.cancel()
            self._current_worker.quit()
            self._current_worker = None

        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        # 隐藏翻译窗口
        self._translator_window.hide()
        self._tray_icon.hide()
        self._tray_icon.cleanup()
        self._text_capture.cleanup()

        # 停止提醒
        if getattr(self, '_reminder_manager', None) is not None:
            try:
                self._reminder_manager.stop()
            except Exception:
                pass

        # 关闭 MCP 客户端（断开子进程连接）
        try:
            get_mcp_manager().shutdown()
        except Exception:
            pass

        # 确保历史记录保存到磁盘
        try:
            from .utils.history import get_history
        except ImportError:
            from src.utils.history import get_history
        try:
            get_history().flush()
        except Exception:
            pass
        try:
            from .utils.vocabulary import get_vocabulary
        except ImportError:
            from src.utils.vocabulary import get_vocabulary
        try:
            get_vocabulary().flush()
        except Exception:
            pass

        log_info(f"{APP_NAME} 已停止")

    def _on_hotkey_triggered(self):
        """热键触发时显示/隐藏翻译窗口（实现切换功能）"""
        log_info("热键触发→显示/隐藏翻译窗")

        # 如果翻译窗口已经可见且未最小化
        if self._translator_window.isVisible() and not self._translator_window.is_minimized():
            # 非置顶模式下，窗口可能被其他窗口覆盖
            # 如果窗口不在前台（未激活），则唤醒到前台而非隐藏
            if not self._translator_window._always_on_top and not self._translator_window.is_foreground:
                log_debug("翻译窗口被覆盖，唤醒到前台")
                self._translator_window.bring_to_front()
                return
            log_debug("翻译窗口已可见，隐藏窗口")
            self._translator_window.hide()
            self._last_text = ""
            return

        # 先隐藏划词翻译相关窗口
        self._translate_button.hide()
        self._last_text = ""

        # 如果窗口最小化了，恢复窗口
        if self._translator_window.is_minimized():
            log_debug("翻译窗口最小化状态，恢复窗口")
            self._translator_window.restore_from_minimized()
        else:
            # 显示翻译窗口
            log_debug("显示翻译窗口")
            self._translator_window.show_window()

    def _on_selection_translate_hotkey_triggered(self):
        """选中内容翻译热键：主动取当前选区并打开翻译（适合 Excel / PowerPoint 等）。

        取词优先级：UIA → selection-hook（仅启用划词时）→ 剪贴板模拟 Ctrl+C。
        「启用划词」关闭时仍可用 UIA 与剪贴板路径，仅跳过 selection-hook。
        """
        # 冷却 400ms：连按/误触多次触发时只处理一次，避免剪贴板探测刷屏
        _now = time.monotonic()
        if _now - getattr(self, '_last_selection_trigger', 0.0) < 0.4:
            return
        self._last_selection_trigger = _now
        log_debug("选中翻译热键触发")

        cursor_pos = QCursor.pos()
        mouse_pos = (cursor_pos.x(), cursor_pos.y())

        # 取词链路全是阻塞等待：等修饰键释放 ≤0.8s + selection-hook ≤0.65s +
        # 剪贴板 Ctrl+C 探测 ~0.15s。以前整段跑在 GUI 线程：流式期间按一次热键
        # 就把事件循环卡死 ~1.5s（呼吸光标/长高/按钮全停），连按则反复卡死——
        # 正是「生成到一半卡住、过几秒才恢复」的根因。现整体放工作线程，只把
        # 展示结果 marshalled 回 GUI 线程。busy 闸防止取词重叠堆积。
        if getattr(self, '_selection_capture_busy', False):
            return
        self._selection_capture_busy = True
        threading.Thread(
            target=self._selection_capture_worker, args=(mouse_pos,),
            daemon=True, name='sel-capture',
        ).start()

    def _selection_capture_worker(self, mouse_pos):
        """工作线程：阻塞取词（不碰任何 QWidget）。"""
        text = ""
        try:
            import keyboard
            import pyperclip

            self._wait_for_modifier_release(keyboard)

            saved_clipboard = ""
            try:
                saved_clipboard = pyperclip.paste()
            except Exception:
                pass

            current_selection = self._text_capture.get_selected_text_direct()
            text = (current_selection.text or "").strip()
            log_debug(
                f"选中翻译: method={current_selection.method}, "
                f"len={len(text)}"
            )

            if not text and self._tray_icon._is_enabled:
                hook_sel = self._text_capture.get_current_selection(timeout=0.65)
                text = (hook_sel.text or "").strip()
                if text:
                    log_debug(
                        f"选中翻译: selection-hook 查询 method={hook_sel.method}, "
                        f"error={hook_sel.error}"
                    )
            elif not text:
                log_debug("划词未启用，跳过 selection-hook 取词")

            editor_selection_state = self._get_foreground_editor_selection_state()
            if not text and editor_selection_state is not False:
                text = (
                    self._probe_selected_text_by_clipboard(
                        keyboard, pyperclip, saved_clipboard
                    )
                    or ""
                ).strip()
        except Exception as e:
            log_error(f"选中翻译取词失败: {e}")
            text = ""
        self._selection_result = (mouse_pos, text)
        try:
            QMetaObject.invokeMethod(
                self, "_apply_selection_result",
                Qt.ConnectionType.QueuedConnection,
            )
        except Exception:
            self._selection_capture_busy = False

    @pyqtSlot()
    def _apply_selection_result(self):
        """GUI 线程：只做展示（hide/show/tray），不阻塞。"""
        self._selection_capture_busy = False
        mouse_pos, text = getattr(self, '_selection_result', (None, ""))
        try:
            self._translate_button.hide()
            self._selection_toolbar.hide_toolbar()

            if not text:
                self._tray_icon.show_message(
                    APP_NAME,
                    t('未能获取选中内容，可先复制后再试或检查焦点是否在编辑区域'),
                    "warning",
                )
                return

            if (
                text == self._last_text
                and self._translator_window.isVisible()
                and self._translator_window.is_auto_mode()
            ):
                self._translator_window.bring_to_front()
                return

            self._last_text = text
            self._translator_window.show_at_mouse(mouse_pos, self._last_text)
        except Exception as e:
            log_error(f"选中翻译热键处理失败: {e}")

    def _on_writing_hotkey_triggered(self):
        """写作热键触发时执行写作功能

        获取文本的方式（优先级从高到低）：
        1. 使用 selection-hook.getCurrentSelection() 主动查询当前真实选区
        2. 如果没有选中，则使用 ctrl+a + ctrl+a + ctrl+c 获取全文

        这样避免 Notepad++、VS Code、JetBrains 等编辑器在无选区时
        Ctrl+C 复制当前行/当前段，导致误判为用户选中了文本。
        """
        log_debug("写作热键触发")
        log_info(f"[写作诊断] 热键触发，前台窗口: {self._get_foreground_window_snapshot()}")

        # 检查是否已在写作中
        if self._writing_service.is_writing:
            log_debug("写作正在进行中，跳过")
            return

        try:
            import keyboard
            import pyperclip

            # 等待用户松开触发热键时按住的 Ctrl/Shift，避免后续模拟 Ctrl+C 退化成普通 c。
            self._wait_for_modifier_release(keyboard)

            # 保存当前剪贴板内容
            saved_clipboard = ""
            try:
                saved_clipboard = pyperclip.paste()
            except Exception:
                pass
            log_info(f"[写作诊断] 触发前剪贴板: {self._format_text_snapshot(saved_clipboard)}")

            current_selection = self._text_capture.get_selected_text_direct()
            selected_text = current_selection.text or ""
            log_info(f"[写作诊断] 选区查询: method={current_selection.method}, "
                     f"error={current_selection.error}, "
                     f"{self._format_text_snapshot(selected_text)}")
            editor_selection_state = self._get_foreground_editor_selection_state()
            log_info(f"[写作诊断] 前台编辑控件选区状态: {editor_selection_state}")

            has_current_selection = False
            if editor_selection_state is False:
                log_info("[写作诊断] 前台编辑控件确认无选区，按无选区处理")
            elif editor_selection_state is True:
                has_current_selection = bool(selected_text and selected_text.strip())
            else:
                # Scintilla/UIA 都是非剪贴板的真实选区查询，不会触发“复制当前行”。
                has_current_selection = bool(selected_text and selected_text.strip())

            if has_current_selection:
                log_info(f"检测到当前选中文本: {self._format_text_snapshot(selected_text)}")
                self._start_writing(selected_text, has_selection=True)
                return

            if editor_selection_state is not False:
                clipboard_selection = self._probe_selected_text_by_clipboard(
                    keyboard,
                    pyperclip,
                    saved_clipboard,
                )
                if clipboard_selection and clipboard_selection.strip():
                    log_info(f"通过剪贴板探测到选中文本: "
                             f"{self._format_text_snapshot(clipboard_selection)}")
                    self._start_writing(clipboard_selection, has_selection=True)
                    return

            # 没有选中内容，恢复剪贴板并获取全文
            log_info("[写作诊断] 当前无选中文本，进入全文获取流程")
            try:
                pyperclip.copy(saved_clipboard)
            except Exception:
                pass
            self._get_all_text_for_writing_async()

        except Exception as e:
            log_error(f"写作热键处理失败: {e}")

    def _probe_selected_text_by_clipboard(self, keyboard_module, pyperclip_module,
                                          saved_clipboard: str) -> str:
        """用剪贴板探测当前选区，并立即恢复剪贴板。"""
        try:
            import uuid

            marker = f"__QTRANSLATOR_NO_SELECTION_{uuid.uuid4().hex}__"
            pyperclip_module.copy(marker)
            time.sleep(0.03)

            self._send_hotkey_safely(keyboard_module, 'ctrl+c')
            time.sleep(0.12)

            copied_text = pyperclip_module.paste()
            log_debug(f"[写作诊断] 剪贴板选区探测: "
                      f"is_marker={copied_text == marker}, "
                      f"{self._format_text_snapshot(copied_text)}")

            if saved_clipboard is not None:
                try:
                    pyperclip_module.copy(saved_clipboard)
                except Exception:
                    pass

            if copied_text and copied_text != marker:
                return copied_text
        except Exception as e:
            log_debug(f"剪贴板选区探测失败: {e}")
            try:
                if saved_clipboard is not None:
                    pyperclip_module.copy(saved_clipboard)
            except Exception:
                pass

        return ""

    def _get_recent_selection_snapshot(self, max_age: float = 10.0) -> dict:
        """获取近期 selection-hook 选区摘要，用于验证 Ctrl+C 是否真的复制了选区。"""
        snapshot = {
            'text': '',
            'program': '',
            'age': float('inf'),
            'is_recent': False,
        }

        try:
            capture_time = self._text_capture.get_last_capture_time()
            if capture_time <= 0:
                return snapshot

            age = time.time() - capture_time
            text = capture_text_direct()
            try:
                from .core.text_capture import get_last_program_name
            except ImportError:
                from src.core.text_capture import get_last_program_name

            snapshot.update({
                'text': text or '',
                'program': get_last_program_name() or '',
                'age': age,
                'is_recent': age <= max_age,
            })
        except Exception:
            pass

        return snapshot

    def _matches_recent_selection(self, clipboard_text: str, selection_snapshot: dict) -> bool:
        """判断 Ctrl+C 内容是否与近期真实划词选区一致。"""
        if not selection_snapshot.get('is_recent'):
            return False

        selection_text = selection_snapshot.get('text') or ''
        if not clipboard_text or not selection_text:
            return False

        def normalize(value: str) -> str:
            return value.replace('\r\n', '\n').replace('\r', '\n').strip()

        return normalize(clipboard_text) == normalize(selection_text)

    def _get_foreground_editor_selection_state(self):
        """读取前台编辑控件是否有选区。

        返回 True/False 表示已确认有/无选区；返回 None 表示当前控件不支持直接读取。
        目前覆盖 Notepad++ 等基于 Scintilla 的编辑器，用来避开无选区 Ctrl+C 复制当前行。
        """
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None

            thread_id = user32.GetWindowThreadProcessId(hwnd, None)

            class GUITHREADINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("flags", wintypes.DWORD),
                    ("hwndActive", wintypes.HWND),
                    ("hwndFocus", wintypes.HWND),
                    ("hwndCapture", wintypes.HWND),
                    ("hwndMenuOwner", wintypes.HWND),
                    ("hwndMoveSize", wintypes.HWND),
                    ("hwndCaret", wintypes.HWND),
                    ("rcCaret", wintypes.RECT),
                ]

            gui_info = GUITHREADINFO()
            gui_info.cbSize = ctypes.sizeof(GUITHREADINFO)
            if not user32.GetGUIThreadInfo(thread_id, ctypes.byref(gui_info)):
                return None

            focus_hwnd = gui_info.hwndFocus
            if not focus_hwnd:
                return None

            class_name_buffer = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(focus_hwnd, class_name_buffer, 256)
            class_name = class_name_buffer.value

            if class_name == 'Scintilla':
                SCI_GETSELECTIONSTART = 2143
                SCI_GETSELECTIONEND = 2145
                start = user32.SendMessageW(focus_hwnd, SCI_GETSELECTIONSTART, 0, 0)
                end = user32.SendMessageW(focus_hwnd, SCI_GETSELECTIONEND, 0, 0)
                return start != end

            if (class_name == 'Edit'
                    or class_name.startswith('RichEdit')
                    or class_name.startswith('RICHEDIT')
                    or 'EDIT' in class_name.upper()):
                EM_GETSEL = 0x00B0
                start = wintypes.DWORD()
                end = wintypes.DWORD()
                user32.SendMessageW(
                    focus_hwnd,
                    EM_GETSEL,
                    ctypes.byref(start),
                    ctypes.byref(end),
                )
                return start.value != end.value

            return None
        except Exception as e:
            log_debug(f"读取前台编辑控件选区状态失败: {e}")
            return None

    def _format_text_snapshot(self, text: str, limit: int = 80) -> str:
        """格式化文本诊断信息，避免日志里输出大段正文。"""
        if text is None:
            return "text=None"

        normalized = text.replace('\r\n', '\n').replace('\r', '\n')
        preview = normalized.replace('\n', '\\n')
        head = preview[:limit]
        tail = preview[-limit:] if len(preview) > limit else preview
        return (f"len={len(text)}, stripped_len={len(text.strip())}, "
                f"lines={normalized.count(chr(10)) + 1 if normalized else 0}, "
                f"head='{head}', tail='{tail}'")

    def _get_foreground_window_snapshot(self) -> str:
        """获取前台窗口摘要，辅助分析不同编辑器的快捷键行为。"""
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return "hwnd=0"

            title_buffer = ctypes.create_unicode_buffer(256)
            class_buffer = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title_buffer, 256)
            user32.GetClassNameW(hwnd, class_buffer, 256)

            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return (f"hwnd={hwnd}, pid={pid.value}, "
                    f"class='{class_buffer.value}', title='{title_buffer.value[:120]}'")
        except Exception as e:
            return f"unknown ({e})"

    def _wait_for_modifier_release(self, keyboard_module, timeout: float = 0.8):
        """等待真实修饰键释放，避免物理松键事件打断模拟组合键。"""
        modifiers = ('ctrl', 'shift', 'alt')
        start = time.time()
        while time.time() - start < timeout:
            try:
                if not any(keyboard_module.is_pressed(key) for key in modifiers):
                    break
            except Exception:
                break
            time.sleep(0.02)

        # 清理 keyboard 库可能保留的模拟状态；真实按键若还未松开，上面的等待已尽量避开竞态。
        for key in modifiers:
            try:
                keyboard_module.release(key)
            except Exception:
                pass
        time.sleep(0.05)

    def _send_hotkey_safely(self, keyboard_module, hotkey: str):
        """安全发送组合键，优先避免组合键退化成普通字符输入。"""
        self._wait_for_modifier_release(keyboard_module)
        keyboard_module.press_and_release(hotkey)

    def _get_all_text_for_writing_async(self):
        """异步获取全文并开始写作

        通过在 ctrl+a + ctrl+a + ctrl+c 前设置唯一标记到剪贴板，
        操作后检测剪贴板是否被更新，避免因目标应用不支持
        ctrl+a 而误用旧剪贴板内容作为全文。
        """
        try:
            import keyboard
            import pyperclip
            import uuid

            # 保存当前剪贴板内容
            saved_clipboard = ""
            try:
                saved_clipboard = pyperclip.paste()
            except Exception:
                pass

            # 生成唯一标记，设置到剪贴板
            # 这样如果 ctrl+a + ctrl+c 失败（如目标应用不支持全选），
            # 剪贴板仍为此标记，我们可以检测到并报错
            clipboard_marker = f"__QTRANSLATOR_MARKER_{uuid.uuid4().hex}__"
            try:
                pyperclip.copy(clipboard_marker)
            except Exception:
                pass
            time.sleep(0.03)

            # 全选并复制。部分网页编辑器第一次 Ctrl+A 只选中当前行/段落，
            # 第二次才会扩展到整个编辑区域。每一步都复制并记录，便于确认编辑器行为。
            self._send_hotkey_safely(keyboard, 'ctrl+a')
            time.sleep(0.08)
            self._send_hotkey_safely(keyboard, 'ctrl+c')
            time.sleep(0.12)
            first_select_text = ""
            try:
                first_select_text = pyperclip.paste()
            except Exception:
                pass
            log_info(f"[写作诊断] 第一次 Ctrl+A 后复制: "
                     f"is_marker={first_select_text == clipboard_marker}, "
                     f"{self._format_text_snapshot(first_select_text)}")

            self._send_hotkey_safely(keyboard, 'ctrl+a')
            time.sleep(0.08)
            self._send_hotkey_safely(keyboard, 'ctrl+c')
            time.sleep(0.12)
            second_select_text = ""
            try:
                second_select_text = pyperclip.paste()
            except Exception:
                pass
            log_info(f"[写作诊断] 第二次 Ctrl+A 后复制: "
                     f"is_marker={second_select_text == clipboard_marker}, "
                     f"{self._format_text_snapshot(second_select_text)}")

            # 等待剪贴板更新
            QTimer.singleShot(200, lambda: self._process_full_text_for_writing(
                saved_clipboard, clipboard_marker))

        except Exception as e:
            log_error(f"获取全文失败: {e}")

    def _process_full_text_for_writing(self, saved_clipboard: str,
                                        clipboard_marker: str = ""):
        """处理全文获取结果并开始写作

        Args:
            saved_clipboard: 操作前的剪贴板内容，用于恢复
            clipboard_marker: 操作前设置的唯一标记，用于检测 ctrl+a+ctrl+c 是否成功
        """
        try:
            import pyperclip
            import keyboard

            text = pyperclip.paste()
            log_info(f"[写作诊断] 准备开始全文写作，剪贴板最终内容: "
                     f"is_marker={text == clipboard_marker}, {self._format_text_snapshot(text)}")

            # 检测 ctrl+a + ctrl+a + ctrl+c 是否成功
            # 如果剪贴板仍是标记值，说明目标应用不支持全选或复制失败
            if clipboard_marker and text == clipboard_marker:
                # 取消可能存在的选中状态
                keyboard.release('ctrl')
                keyboard.release('shift')
                time.sleep(0.03)
                keyboard.press_and_release('left')
                self._restore_clipboard(saved_clipboard)
                return

            log_info(f"全文内容: {self._format_text_snapshot(text)}")

            if text and text.strip():
                keyboard.release('ctrl')
                keyboard.release('shift')

                # 立即恢复剪贴板（不用定时器，避免与写作线程的剪贴板操作竞态）
                self._restore_clipboard(saved_clipboard)

                # 当前全文仍保持选中，直接按选区替换，避免写入阶段再次 Ctrl+A 只选中当前行。
                self._start_writing(text, has_selection=True)
            else:
                self._restore_clipboard(saved_clipboard)
                log_debug("没有可用的文本进行写作")

        except Exception as e:
            log_error(f"处理全文失败: {e}")
            self._restore_clipboard(saved_clipboard)

    def _restore_clipboard(self, saved_clipboard: str):
        """恢复剪贴板内容"""
        if saved_clipboard:
            try:
                import pyperclip
                pyperclip.copy(saved_clipboard)
                log_debug("剪贴板已恢复")
            except Exception:
                pass

    def _start_writing(self, text: str, has_selection: bool = True):
        """开始写作

        Args:
            text: 待写作的文本
            has_selection: 是否有选中文本（True=只替换选中，False=替换全部）
        """
        if not text or not text.strip():
            return

        log_info(f"开始写作 - 文本内容: '{text[:100]}...' (has_selection={has_selection})")

        # 获取保留原文设置
        keep_original = self._config.get('writing.keep_original', False)

        # 不显示 Toast 提示，避免获取焦点导致选中状态消失

        # 开始写作
        def on_complete(result: WritingResult):
            # writing_command 的 on_complete 在后台线程中触发，UI 交给 Qt 信号回到主线程处理。
            self.writing_completed.emit(result)

        self._writing_service.writing_command(
            text,
            has_selection=has_selection,
            keep_original=keep_original,
            on_complete=on_complete
        )

    def _on_writing_completed(self, result: WritingResult):
        """写作完成回调（运行在 Qt 主线程）。"""
        if result.error:
            ToastWidget.show_message(t('写作失败'), result.error, "error")
        else:
            SimpleToastWidget.show_message(t('写作完成'))
            log_info(f"写作完成: {result.source_language} -> {result.target_language}")

    def _on_selection_finished(self):
        """划词选择完成 - 根据设置显示悬浮工具栏或翻译图标按钮"""
        if not self._tray_icon._is_enabled:
            return

        text = capture_text_direct()
        try:
            from .core.text_capture import get_last_program_name
            program_name = get_last_program_name()
        except ImportError:
            from src.core.text_capture import get_last_program_name
            program_name = get_last_program_name()

        trigger_mode = self._config.get('selection.trigger_mode', 'toolbar')

        if not text or not text.strip():
            self._translate_button.hide()
            self._selection_toolbar.hide_toolbar()
            return

        # 获取鼠标位置
        mouse_pos = self._selection_detector.get_last_position()

        if mouse_pos is None:
            # 别名导入：避免遮蔽模块级 QCursor（下方查词分支使用全局 QCursor）
            from PyQt6.QtGui import QCursor as _QCursorFallback
            cursor = _QCursorFallback.pos()
            mouse_pos = (cursor.x(), cursor.y())

        selected_text = text.strip()

        # 查词优先：单个英文单词直接弹释义弹窗（与翻译窗口内划词查词一致），
        # 不再弹工具栏/图标按钮；由设置「启用划词查词（应用外）」开关控制。
        # 锚点取鼠标按下点（selection-hook 原生钩子非阻塞记录），取不到回退当前鼠标位置
        if self._config.get('word_popup.global_enabled', True) \
                and is_english_word(selected_text):
            self._translate_button.hide()
            self._selection_toolbar.hide_toolbar()
            anchor = None
            try:
                from .core.text_capture import get_last_press_position
                from .ui.word_popup import physical_to_logical
            except ImportError:
                from src.core.text_capture import get_last_press_position
                from src.ui.word_popup import physical_to_logical
            press = get_last_press_position()
            if press:
                try:
                    anchor = physical_to_logical(press[0], press[1])
                except Exception:
                    anchor = None
            show_word_popup(selected_text, anchor if anchor is not None else QCursor.pos(), None)
            return

        if trigger_mode == 'toolbar':
            # 悬浮工具栏模式（豆包 / Cherry Studio 风格）
            self._translate_button.hide()
            self._selection_toolbar.set_selected_text(selected_text)
            self._selection_toolbar.show_at_position(mouse_pos, selected_text)
            return

        # 图标按钮模式（原有行为）
        self._selection_toolbar.hide_toolbar()
        # 保存选中文本到翻译按钮（不更新 _last_text，它只记录最后一次发起翻译的文本）
        self._translate_button.set_selected_text(selected_text)

        # 显示翻译图标按钮（统一方式）
        self._translate_button.show_at_position(mouse_pos, selected_text, program_name)

    def _on_translate_button_clicked(self):
        """翻译按钮点击 - 使用 translator_window 进行翻译"""
        text = self._translate_button.get_selected_text()
        if not text or not text.strip():
            return

        # 检查是否已经有相同的文本正在翻译
        if text == self._last_text and self._translator_window.isVisible() and self._translator_window.is_auto_mode():
            return

        self._last_text = text.strip()

        # 使用用户实际点击时的鼠标位置，让翻译窗口出现在点击位置附近
        cursor_pos = QCursor.pos()
        mouse_pos = (cursor_pos.x(), cursor_pos.y())

        # 使用 translator_window 的自动翻译功能
        self._translator_window.show_at_mouse(mouse_pos, self._last_text)

    # ── 划词悬浮工具栏信号处理 ──
    def _toolbar_current_text(self) -> str:
        return (self._selection_toolbar.get_selected_text() or "").strip()

    def _on_toolbar_translate(self):
        """工具栏「翻译」- 与图标按钮点击行为一致"""
        text = self._toolbar_current_text()
        if not text:
            return
        if text == self._last_text and self._translator_window.isVisible() and self._translator_window.is_auto_mode():
            return
        self._last_text = text
        cursor_pos = QCursor.pos()
        self._translator_window.show_at_mouse((cursor_pos.x(), cursor_pos.y()), text)

    def _on_toolbar_polish(self):
        """工具栏「润色」- 翻译窗口润色模式"""
        self._toolbar_run_function('polishing')

    def _on_toolbar_summarize(self):
        """工具栏「总结」- 翻译窗口总结模式"""
        self._toolbar_run_function('summarize')

    def _toolbar_run_function(self, function: str):
        text = self._toolbar_current_text()
        if not text:
            return
        self._last_text = text
        cursor_pos = QCursor.pos()
        self._translator_window.show_at_mouse_with_function(
            (cursor_pos.x(), cursor_pos.y()), text, function
        )

    def _on_toolbar_chat(self, text: str):
        """工具栏「AI对话」- 打开独立对话窗口并预填选中文本"""
        self._translate_button.hide()
        get_chat_window().show_with_text(text or self._toolbar_current_text())

    def _on_toolbar_action(self, action):
        """工具栏自定义功能 - 后台执行用户扩展 run(text)，结果展示在 AI 对话窗口"""
        if self._action_worker and self._action_worker.isRunning():
            ToastWidget.show_message(t('自定义功能'), t('上一个功能还在执行中'), "info")
            return
        text = self._toolbar_current_text()
        self._action_worker = CustomActionWorker(action, text)
        self._action_worker.done.connect(self._on_action_done)
        self._action_worker.failed.connect(self._on_action_failed)
        self._action_worker.start()

    def _on_action_done(self, action, selected_text: str, result: str):
        get_chat_window().append_action_result(action.name, selected_text, result)
        if not result:
            SimpleToastWidget.show_message(t('{0} 已执行', action.name))

    def _on_action_failed(self, action, error: str):
        log_error(f"自定义功能 {action.name} 执行失败: {error}")
        ToastWidget.show_message(t('执行失败'), f"{action.name}: {error}", "error")

    def _on_translator_window_closed(self):
        """翻译窗口关闭"""
        self._last_text = ""

    def _on_enabled_changed(self, enabled: bool):
        # 关闭划词时停止 selection-hook 子进程与划词图标检测；快捷键仍可用 UIA/剪贴板取词。
        if enabled:
            self._text_capture.start_selection_hook()
            self._selection_detector.set_enabled(True)
            self._tray_icon.show_message(APP_NAME, t('划词监听已启用'), "info")
        else:
            self._selection_detector.set_enabled(False)
            self._translate_button.hide()
            self._selection_toolbar.hide_toolbar()
            self._text_capture.stop_selection_hook()
            self._tray_icon.show_message(APP_NAME, t('划词监听已禁用'), "info")

    def _on_settings_requested(self):
        dialog = get_settings_dialog()
        dialog.show_window()

    def _on_translator_window_requested(self):
        """双击托盘或点击菜单显示翻译窗口"""
        # 先隐藏划词翻译相关窗口
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        self._last_text = ""

        # 如果窗口已可见，唤醒到前台
        if self._translator_window.isVisible() and not self._translator_window.is_minimized():
            self._translator_window.bring_to_front()
        else:
            # 显示翻译窗口
            self._translator_window.show_window()

    def _on_history_requested(self):
        """显示翻译历史窗口"""
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        self._last_text = ""

        # 显示历史窗口
        history_window = get_history_window()
        history_window.show_window()

    def _on_vocabulary_requested(self):
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        get_vocabulary_window().show_window()

    def _on_chat_requested(self):
        """托盘菜单打开 AI 对话窗口"""
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        get_chat_window().show_window()

    def _on_reminder_requested(self):
        """托盘菜单打开提醒设置窗口"""
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        get_reminder_window().show_window()

    def _on_ai_chat_hotkey_triggered(self):
        """AI 对话快捷键：唤起/置顶 AI 对话窗口"""
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        get_chat_window().show_window()

    def _on_vocabulary_open_in_translator(self, word: str, translation: str):
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()
        self._translator_window.load_translation_pair(word, translation)
        self._translator_window.show_window()

    def _on_help_requested(self):
        """显示帮助窗口"""
        self._translate_button.hide()
        self._selection_toolbar.hide_toolbar()

        # 显示帮助窗口
        help_window = get_help_window()
        help_window.show_window()

    def _on_exit_requested(self):
        self.stop()
        QApplication.quit()


class SingleInstance:
    """单实例检查器（使用 Windows Mutex）"""

    def __init__(self, app_id: str):
        self._app_id = app_id
        self._mutex = None
        self._is_first_instance = False

    def try_lock(self) -> bool:
        """尝试获取实例锁，返回是否是第一个实例"""
        try:
            import ctypes
            # 创建命名 Mutex
            mutex_name = f"Global\\{self._app_id}"
            self._mutex = ctypes.windll.kernel32.CreateMutexW(
                None, False, mutex_name
            )
            last_error = ctypes.windll.kernel32.GetLastError()

            # ERROR_ALREADY_EXISTS = 183，表示 Mutex 已存在
            if last_error == 183:
                self._is_first_instance = False
                return False
            else:
                self._is_first_instance = True
                return True
        except Exception as e:
            log_error(f"创建 Mutex 失败: {e}")
            # 如果创建失败，允许程序继续运行
            return True

    def release(self):
        """释放实例锁"""
        if self._mutex:
            try:
                import ctypes
                ctypes.windll.kernel32.ReleaseMutex(self._mutex)
                ctypes.windll.kernel32.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None


class TranslatorApp(QApplication):
    """QApplication 子类：自定义 tooltip 实现 + 非激活窗口 tooltip 支持。

    Qt 6 原生 QToolTip 首帧按默认字体渲染、QSS 生效后才重算尺寸，
    首次显示会「先大后小」；其样式缓存也不随主题切换失效。
    因此在 notify 中拦截 QEvent.ToolTip，改用 CustomTooltip 显示
    （首次显示即最终大小，无尺寸动画）。
    Qt 6 默认只在激活窗口显示 tooltip（Qt 5 的 AA_AlwaysShowToolTips 已移除），
    而 QTranslator 常与其他应用并排使用（划词/对照场景），非激活窗口也需弹提示。
    Qt 6 保留的 WA_AlwaysShowToolTips 是 widget 级属性，在 Show 事件时设置，
    覆盖所有窗口与子控件。"""

    def __init__(self, argv):
        super().__init__(argv)

    def notify(self, receiver, event):
        if event.type() == QEvent.Type.ToolTip:
            # 用自定义 tooltip 替代原生 QToolTip。
            # Qt 6 中 ToolTip 事件文本不再随事件携带（QHelpEvent 无 tip()），
            # 需从触发控件的 toolTip() 属性读取；无文本的（如 QMenu 菜单项、
            # 列表项等由 Qt 内部直接取文本的场景）放行原生处理
            try:
                _tip = (receiver.toolTip()
                        if isinstance(receiver, QWidget) else "")
                if _tip:
                    CustomTooltip.show_text(_tip, event.globalPos(), receiver)
                    return True
            except Exception:
                pass
        if event.type() == QEvent.Type.ToolTipChange:
            # tooltip 文本变化时收起旧气泡，等下一次悬停重新显示
            CustomTooltip.hide_tip()
        elif event.type() == QEvent.Type.MouseButtonPress:
            CustomTooltip.hide_tip()
        elif event.type() == QEvent.Type.WindowDeactivate:
            CustomTooltip.hide_tip()
        elif (event.type() == QEvent.Type.Hide
                and isinstance(receiver, QWidget)
                and CustomTooltip.is_shown_for(receiver)):
            # 触发控件隐藏（如窗口关闭）时收起气泡
            CustomTooltip.hide_tip()
        elif event.type() == QEvent.Type.Show and isinstance(receiver, QWidget):
            try:
                receiver.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
            except Exception:
                pass
        return super().notify(receiver, event)


def _repaint_focus_border_on_change(old, new):
    """非整数 DPI(如125%)下 QSS :focus 边框切换易留残影：焦点离开时只异步局部重绘旧控件边框一圈。

    安全版：① 旧窗已最小化则直接跳过，不在正在消失的窗口上重绘（旧版同步 repaint + 整窗
    update 会卡住最小化、并在半透明+阴影窗上触发整屏重合成）；② 只异步 update 控件边框一圈
    + 父容器外扩 1px，不用同步 repaint、不整窗 update。
    """
    if old is None:
        return
    try:
        win = old.window()
    except RuntimeError:
        return
    if win is None or win.isMinimized():
        return
    from PyQt6.QtWidgets import (
        QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox, QAbstractButton,
    )
    if isinstance(old, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox,
                        QComboBox, QAbstractButton)):
        target = old
        # QSpinBox/QDateTimeEdit/可编辑下拉的焦点实际落在内部 QLineEdit 上，
        # 而 :focus 边框画在外层 frame → 需重绘外层容器而非内部编辑区
        parent = old.parent()
        if isinstance(old, (QLineEdit, QTextEdit)) and isinstance(parent, (QAbstractSpinBox, QComboBox)):
            target = parent
        try:
            # 异步标脏"控件在顶层窗口里的那块矩形(外扩2px)"，交事件循环下一帧画：不同步
            # repaint→不阻塞/不重入(避免卡死+连带的误触发最大化)；区域级覆盖父容器/分隔条擦残影。
            from PyQt6.QtCore import QRect, QPoint
            r = QRect(target.mapTo(win, QPoint(0, 0)), target.size()).adjusted(-2, -2, 2, 2)
            win.update(r)
        except RuntimeError:
            pass  # 控件已销毁


def main():
    """主入口。"""
    _startup_timing('main() 入口')

    # Windows 任务栏图标：必须在 QApplication 创建前设 AppUserModelID，
    # 否则进程任务栏图标用 python.exe 默认图标而非应用图标
    if sys.platform.startswith('win'):
        try:
            import ctypes
            try:
                from .config import APP_ID
            except ImportError:
                from src.config import APP_ID
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass

    app = TranslatorApp(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.focusChanged.connect(_repaint_focus_border_on_change)

    # 界面语言初始化（system/zh/en），须在创建任何窗口之前
    try:
        from .utils.i18n import init_i18n
    except ImportError:
        from src.utils.i18n import init_i18n
    init_i18n()

    # 首次运行（第一次下载后第一次启动）弹小窗选界面语言；之后不再弹
    try:
        from .ui.first_run_language import run_first_run_language_check
    except ImportError:
        from src.ui.first_run_language import run_first_run_language_check
    try:
        run_first_run_language_check()
    except Exception as e:
        log_warning(f'[FirstRun] 语言选择窗异常，跳过: {e}')

    splash = SplashScreen()
    splash.show_splash()
    app.processEvents()

    # 开机自启自愈：exe 被替换/移动后，把注册表自启路径重写为当前路径
    sync_auto_start_path()

    try:
        from .config import APP_ID, APP_NAME
    except ImportError:
        from src.config import APP_ID, APP_NAME
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)

    icon_path = Path(__file__).parent.parent / "assets" / "icon.png"
    if icon_path.exists():
        from PyQt6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(icon_path)))

    # ── 单实例检查 ──
    single_instance = SingleInstance(APP_ID)
    if not single_instance.try_lock():
        splash.close()
        QMessageBox.warning(None, APP_NAME,
            t('{0} 已经在运行中！\n\n请在系统托盘查找已有实例。', APP_NAME),
            QMessageBox.StandardButton.Ok)
        sys.exit(0)

    # ── 创建主控制器（splash 持续动画）──
    controller = MainController()

    # ── 初始化完成 → 直接关闭 splash 显示翻译窗口 ──
    def on_initialized():
        print("[Startup] initialized, closing splash", file=sys.stderr, flush=True)
        _startup_timing('初始化完成，翻译窗口即将显示')
        splash.close()
        splash.deleteLater()
        controller._on_translator_window_requested()

    controller.initialized.connect(on_initialized)
    controller.start()

    try:
        get_logger().clear_old_logs(days=7)
    except Exception:
        pass

    exit_code = app.exec()
    if controller:
        controller.stop()
    single_instance.release()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()