# -*- coding: utf-8 -*-
"""全局 Toast 提示组件（从 main.py 抽取，供主窗/设置/各浮层共用）。

- SimpleToastWidget：单行成功提示（绿底 ✓），2s 自动淡出
- ToastWidget：标题+消息，支持 success/info/warning/error 四色
- FadeableToastBase：淡出与底部居中定位的公共基类

只依赖 Qt，不反向依赖 main，避免循环导入。
"""
from PyQt6.QtCore import Qt, QTimer
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout, QPushButton,
    QGraphicsDropShadowEffect, QApplication,
)
try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton


class FadeableToastBase(QWidget):
    """Toast 淡出动画基类"""

    # 子类需覆盖此列表
    _active_toasts = []

    def __init__(self, auto_close_ms: int = 2000):
        super().__init__(None)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        # 自动关闭定时器
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self._fade_out)

        # 淡出动画（高帧率驱动，见 _fade_out）
        self._opacity = 1.0
        self._out_driver = None

        self._auto_close_ms = auto_close_ms

    def _start_auto_close(self):
        """启动自动关闭计时器（子类在 UI 初始化完成后调用）"""
        self._close_timer.start(self._auto_close_ms)

    def _position_at_bottom_center(self, margin_bottom: int = 60):
        """定位窗口到屏幕底部中央"""
        screen = QApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            x = (screen_geo.width() - self.width()) // 2
            y = screen_geo.height() - self.height() - margin_bottom
            self.move(x, y)

    # 淡出时长：与旧实现（0.05/30ms × 20 步）等长，但帧率走全局动画时钟
    _FADE_OUT_MS = 600

    def _fade_out(self):
        """开始淡出（高帧率；顶层窗口走 windowOpacity，分数 DPI 下安全）"""
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        drv = getattr(self, "_in_driver", None)
        if drv is not None:
            stop_driver(drv)
            self._in_driver = None
        stop_driver(getattr(self, "_out_driver", None))
        self._out_driver = None
        start = self.windowOpacity()
        self._opacity = start
        if start <= 0.01:
            self._finish_fade_out()
            return
        self._out_driver = animate_float(
            self, start, 0.0, self._FADE_OUT_MS, self._set_opacity,
            on_finished=self._finish_fade_out)

    def _finish_fade_out(self):
        """淡出结束：关闭并从活动列表移除、释放。"""
        self._out_driver = None
        self.close()
        toast_list = type(self)._active_toasts
        if self in toast_list:
            toast_list.remove(self)
        self.deleteLater()

    def _fade_in(self, ms: int = 120):
        """入场淡入（顶层窗口走 windowOpacity，分数 DPI 下安全）"""
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        self.setWindowOpacity(0.0)
        self._opacity = 0.0
        self._in_driver = animate_float(self, 0.0, 1.0, ms, self._set_opacity)

    def _set_opacity(self, v: float):
        self._opacity = float(v)
        self.setWindowOpacity(self._opacity)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_fade_in_done", False):
            self._fade_in_done = True
            self._fade_in()

    def _do_fade(self):
        """兼容旧调用：淡出已改为高帧率驱动，这里直接走 _fade_out。"""
        self._fade_out()


class SimpleToastWidget(FadeableToastBase):
    """简洁 Toast 消息提示组件（单行文字，宽度自适应）"""

    _active_toasts = []

    def __init__(self, message: str):
        super().__init__(auto_close_ms=2000)

        self._setup_ui(message)
        self._position_at_bottom_center(margin_bottom=60)
        self._start_auto_close()

    def _setup_ui(self, message: str):
        """设置UI - 单行文字，宽度自适应"""
        # 使用 QFrame 作为容器，避免样式影响子控件
        self._container = QFrame(self)
        self._container.setObjectName("toastContainer")

        # 主布局
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._container)

        # 内容布局
        layout = QHBoxLayout(self._container)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(6)

        # 绿色背景 - 只应用到容器
        bg_color = "#1a7f37"

        self._container.setStyleSheet(f"""
            QFrame#toastContainer {{
                background-color: {bg_color};
                border-radius: {_T.R_CTRL}px;
            }}
        """)

        # 勾选图标
        icon_label = QLabel("✓")
        icon_label.setStyleSheet(f"""
            QLabel {{
                color: {_T.contrast_text_on(bg_color)};
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                background-color: transparent;
            }}
        """)
        layout.addWidget(icon_label)

        # 文字
        msg_label = QLabel(message)
        msg_label.setStyleSheet(f"""
            QLabel {{
                color: {_T.contrast_text_on(bg_color)};
                font-size: {_T.TYPE_BODY}px;
                background-color: transparent;
            }}
        """)
        layout.addWidget(msg_label)

        # 宽度自适应文字长度
        self.adjustSize()

        # 添加阴影（统一 elevation 代币）
        _T.apply_shadow(self, _T.get_theme(), 'low')

    @staticmethod
    def show_message(message: str):
        """静态方法：显示简洁Toast消息"""
        toast = SimpleToastWidget(message)
        SimpleToastWidget._active_toasts.append(toast)
        toast.show()
        return toast


class ToastWidget(FadeableToastBase):
    """Toast 消息提示组件"""

    _active_toasts = []

    def __init__(self, title: str, message: str, msg_type: str = "info"):
        super().__init__(auto_close_ms=2500)

        self._setup_ui(title, message, msg_type)
        self._position_at_bottom_center(margin_bottom=80)
        self._start_auto_close()

    def _setup_ui(self, title: str, message: str, msg_type: str):
        """设置UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        # 根据类型设置颜色
        if msg_type == "success" or msg_type == "info":
            bg_color = "#1a7f37"
            icon = "✓"
        elif msg_type == "warning":
            bg_color = "#d29922"
            icon = "⚠"
        elif msg_type == "error":
            bg_color = "#cf222e"
            icon = "✕"
        else:
            bg_color = "#007AFF"  # 现代蓝
            icon = "✓"

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {bg_color};
                border-radius: {_T.R_CARD}px;
            }}
        """)

        # 标题
        title_label = QLabel(f"{icon} {title}")
        title_label.setStyleSheet(f"""
            QLabel {{
                color: {_T.contrast_text_on(bg_color)};
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
            }}
        """)
        layout.addWidget(title_label)

        # 消息
        msg_label = QLabel(message)
        msg_label.setStyleSheet(f"""
            QLabel {{
                color: {_T.contrast_text_on(bg_color)};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)
        layout.addWidget(msg_label)

        # 设置固定宽度
        self.setFixedWidth(280)
        self.adjustSize()

        # 添加阴影（统一 elevation 代币）
        _T.apply_shadow(self, _T.get_theme(), 'low')

    @staticmethod
    def show_message(title: str, message: str, msg_type: str = "info"):
        """静态方法：显示Toast消息"""
        toast = ToastWidget(title, message, msg_type)
        ToastWidget._active_toasts.append(toast)
        toast.show()
        return toast


class UndoToastWidget(FadeableToastBase):
    """带「撤销」按钮的 toast：删除/清空后的可撤销反馈。

    默认 6s 内可点「撤销」恢复；超时或点击后淡出。配色走 get_theme()，
    深浅色与自定义主题下均可读（区别于成功提示的固定绿底）。
    """

    _active_toasts = []

    def __init__(self, message: str, undo_callback, auto_close_ms: int = 6000):
        super().__init__(auto_close_ms=auto_close_ms)
        self._auto_close_ms = auto_close_ms
        self._undo_callback = undo_callback
        self._setup_ui(message)
        self._position_at_bottom_center(margin_bottom=60)
        self._start_auto_close()

    def _setup_ui(self, message: str):
        try:
            from ..utils.theme import get_theme
            from ..utils.i18n import t
        except ImportError:
            from src.utils.theme import get_theme
            from src.utils.i18n import t
        theme = get_theme()

        self._container = QFrame(self)
        self._container.setObjectName("undoToastContainer")
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._container)

        layout = QHBoxLayout(self._container)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(12)

        self._container.setStyleSheet(f"""
            QFrame#undoToastContainer {{
                background-color: {theme['bg_color']};
                border: 1px solid {theme['border_color']};
                border-radius: {_T.R_CTRL}px;
            }}
        """)

        msg_label = QLabel(message)
        msg_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                background-color: transparent;
                border: none;
            }}
        """)
        layout.addWidget(msg_label)

        self._undo_btn = AnimatedButton(t('撤销'))
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['accent_color']};
                color: {_T.contrast_text_on(theme['accent_color'])};
                border: none;
                border-radius: {_T.R_SMALL}px;
                padding: 4px 12px;
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {theme['accent_hover']}; }}
        """)
        self._undo_btn.clicked.connect(self._on_undo)
        layout.addWidget(self._undo_btn)

        self.adjustSize()

        _T.apply_shadow(self, _T.get_theme(), 'low')

        # 剩余时间可视化：底部 2px 进度条线性收缩（清单 11）
        self._prog = QFrame(self._container)
        self._prog.setFixedHeight(2)
        self._prog.setStyleSheet(
            f"background-color: {theme['accent_color']}; border: none;")
        self._prog.move(1, self._container.height() - 3)
        full_w = max(1, self._container.width() - 2)
        self._prog.setFixedWidth(full_w)
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        self._prog_drv = animate_float(
            self, 1.0, 0.0, getattr(self, '_auto_close_ms', 6000),
            lambda p: self._prog.setFixedWidth(max(1, int(full_w * p))))

    def _stop_prog(self):
        drv = getattr(self, '_prog_drv', None)
        if drv is not None:
            try:
                from .anim_clock import stop_driver
            except ImportError:
                from src.ui.anim_clock import stop_driver
            stop_driver(drv)
            self._prog_drv = None

    def _fade_out(self):
        self._stop_prog()
        super()._fade_out()

    def _on_undo(self):
        self._stop_prog()
        cb = self._undo_callback
        self._undo_callback = None  # 只允许撤销一次
        try:
            if cb is not None:
                cb()
        except Exception:
            pass
        finally:
            self._fade_out()

    @staticmethod
    def show_message(message: str, undo_callback, auto_close_ms: int = 6000):
        """显示可撤销 toast；undo_callback 在点击「撤销」时调用一次。"""
        toast = UndoToastWidget(message, undo_callback, auto_close_ms)
        UndoToastWidget._active_toasts.append(toast)
        toast.show()
        return toast
