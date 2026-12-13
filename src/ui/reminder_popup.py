"""提醒悬浮窗 - 到点时在屏幕右下角弹出，无声音，点「知道了」关闭。

与自定义 Tooltip 不同：本窗口需要可点击（「知道了」按钮），因此不使用
WA_ShowWithoutActivating / WA_TransparentForMouseEvents；用 Tool + 置顶，
不抢前台焦点、不出现在任务栏，同时按钮可正常点击。超时自动关闭。
"""
try:
    from ..utils.i18n import t
except ImportError:
    from src.utils.i18n import t

from PyQt6.QtCore import Qt, QTimer, QElapsedTimer
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QGraphicsDropShadowEffect, QApplication,
)

try:
    from ..utils.theme import get_theme
except ImportError:
    from src.utils.theme import get_theme


class ReminderPopup(QWidget):
    """提醒悬浮窗（单例）。"""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._auto_close = QTimer(self)
        self._auto_close.setSingleShot(True)
        self._auto_close.timeout.connect(self._dismiss)

        # 倒计时进度条：50ms 步进（20s 内每步 0.25%，肉眼平滑且开销极低），
        # 鼠标悬停时暂停，移开后继续 —— 给用户读完/操作的时间
        self._cd_total_ms = 20000
        self._cd_left_ms = 20000
        self._cd_timer = QTimer(self)
        self._cd_timer.setInterval(50)
        self._cd_timer.timeout.connect(self._tick_countdown)
        self._cd_elapsed = QElapsedTimer()
        self._entrance_driver = None
        self._exit_driver = None

        self._setup_ui()

        # 语言切换：重设标题与按钮（内容为用户提醒数据，不重译）
        try:
            from ..utils.i18n import get_i18n_manager
        except ImportError:
            from src.utils.i18n import get_i18n_manager
        get_i18n_manager().language_changed.connect(self.retranslate_ui)

    def retranslate_ui(self):
        if not hasattr(self, '_ok_btn'):
            return
        self._title_label.setText(t('⏰ 提醒'))
        self._ok_btn.setText(t('知道了'))

    def _setup_ui(self):
        theme = get_theme()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._frame = QFrame()
        self._frame.setObjectName("reminderFrame")
        self._frame.setStyleSheet(f"""
            QFrame#reminderFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_WIN}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        _T.apply_shadow(self._frame, theme, 'high')
        layout.addWidget(self._frame)

        frame_layout = QVBoxLayout(self._frame)
        frame_layout.setContentsMargins(18, 16, 18, 14)
        frame_layout.setSpacing(12)

        # 标题
        title = QLabel(t('⏰ 提醒'))
        self._title_label = title
        title.setStyleSheet(f"""
            QLabel {{
                color: {theme['accent_color']};
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
        """)
        frame_layout.addWidget(title)

        # 内容
        self._message_label = QLabel()
        self._message_label.setWordWrap(True)
        self._message_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_primary']};
                font-size: {_T.TYPE_TITLE}px;
                line-height: 1.5;
            }}
        """)
        self._message_label.setMinimumWidth(220)
        frame_layout.addWidget(self._message_label)

        # 知道了按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self._ok_btn = QPushButton(t('知道了'))
        self._ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ok_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['accent_color']};
                color: {_T.contrast_text_on(theme['accent_color'])};
                border: none;
                border-radius: {_T.R_CTRL}px;
                padding: 6px 18px;
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {theme['accent_hover']}; }}
        """)
        self._ok_btn.clicked.connect(self._dismiss)
        btn_layout.addWidget(self._ok_btn)
        frame_layout.addLayout(btn_layout)

        # 底部倒计时进度条（轨道 + 手动定位的填充条，不进布局避免撑宽窗口）
        self._progress_track = QFrame()
        self._progress_track.setObjectName("reminderProgressTrack")
        self._progress_track.setFixedHeight(3)
        self._progress_track.setStyleSheet(
            f"#reminderProgressTrack {{ background-color: {theme['border_color']}; border-radius: {_T.R_IND}px; }}")
        frame_layout.addWidget(self._progress_track)
        self._progress_bar = QFrame(self._progress_track)
        self._progress_bar.setObjectName("reminderProgressBar")
        self._progress_bar.setStyleSheet(
            f"#reminderProgressBar {{ background-color: {theme['accent_color']}; border-radius: {_T.R_IND}px; }}")

    def _apply_theme(self):
        theme = get_theme()
        self._frame.setStyleSheet(f"""
            QFrame#reminderFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_WIN}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        if hasattr(self, '_progress_track'):
            self._progress_track.setStyleSheet(
                f"#reminderProgressTrack {{ background-color: {theme['border_color']}; border-radius: {_T.R_IND}px; }}")
            self._progress_bar.setStyleSheet(
                f"#reminderProgressBar {{ background-color: {theme['accent_color']}; border-radius: {_T.R_IND}px; }}")

    # ------------------------------------------------------------------
    # 入场 / 退场 / 倒计时
    # ------------------------------------------------------------------
    _SLIDE_MS = 180
    _SLIDE_OFFSET = 26
    _EXIT_MS = 130

    def _update_progress(self):
        try:
            frac = max(0.0, min(1.0, self._cd_left_ms / float(self._cd_total_ms)))
            w = self._progress_track.width()
            self._progress_bar.setGeometry(0, 0, max(0, int(round(w * frac))), 3)
        except RuntimeError:
            pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_progress()

    def _tick_countdown(self):
        if self._cd_elapsed.isValid():
            self._cd_left_ms -= self._cd_elapsed.restart()
        if self._cd_left_ms <= 0:
            self._cd_left_ms = 0
            self._cd_timer.stop()
            self._update_progress()
            self._dismiss()
            return
        self._update_progress()

    def enterEvent(self, event):
        """鼠标悬停：暂停倒计时（进度条停住），移开后继续。"""
        if self._cd_timer.isActive():
            self._cd_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.isVisible() and self._cd_left_ms > 0 and not self._cd_timer.isActive():
            self._cd_elapsed.restart()
            self._cd_timer.start()
        super().leaveEvent(event)

    def _dismiss(self):
        """淡出关闭（点「知道了」或倒计时结束）。"""
        self._cd_timer.stop()
        self._auto_close.stop()
        if not self.isVisible() or getattr(self, '_exiting', False):
            return
        self._exiting = True
        self._stop_entrance()
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        start = self.windowOpacity()

        def done():
            self._exit_driver = None
            self._exiting = False
            self.hide()
            self.setWindowOpacity(1.0)

        self._exit_driver = animate_float(
            self, start, 0.0, self._EXIT_MS, self.setWindowOpacity,
            on_finished=done)

    def _stop_entrance(self):
        try:
            from .anim_clock import stop_driver
        except ImportError:
            from src.ui.anim_clock import stop_driver
        drv = getattr(self, '_entrance_driver', None)
        if drv is not None:
            stop_driver(drv)
            self._entrance_driver = None
            self.setWindowOpacity(1.0)
        ex = getattr(self, '_exit_driver', None)
        if ex is not None:
            stop_driver(ex)
            self._exit_driver = None
            self._exiting = False
            self.setWindowOpacity(1.0)

    def _play_entrance(self, x: int, y: int):
        """从屏幕下缘滑入 + 淡入。"""
        self._stop_entrance()
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        off = self._SLIDE_OFFSET
        self.move(x, y + off)
        self.setWindowOpacity(0.0)

        def apply(p):
            p = max(0.0, min(1.0, float(p)))
            self.setWindowOpacity(p)
            self.move(x, y + int(round(off * (1.0 - p))))

        def done():
            self.setWindowOpacity(1.0)
            self.move(x, y)
            self._entrance_driver = None

        self._entrance_driver = animate_float(
            self, 0.0, 1.0, self._SLIDE_MS, apply, on_finished=done)

    def show_message(self, message: str):
        """显示提醒内容（替换内容、更新主题、定位到右下角并弹出）。"""
        self._apply_theme()
        self._message_label.setText(message)
        self.adjustSize()

        # 定位到主屏右下角
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            margin = 24
            x = geo.right() - self.width() - margin
            y = geo.bottom() - self.height() - margin
            self.move(x, y)

        _fresh = not self.isVisible()
        self.show()
        self.raise_()
        self._update_progress()
        if _fresh:
            self._play_entrance(x, y)
        else:
            self._stop_entrance()
            self.move(x, y)
            self.setWindowOpacity(1.0)

        # 倒计时进度条（无声音，靠视觉提醒）；鼠标悬停时暂停
        self._cd_left_ms = self._cd_total_ms
        self._cd_elapsed.restart()
        self._cd_timer.start()
        # 兜底看门狗：极端情况下（事件丢失）也不会永远留在屏幕上
        self._auto_close.start(120000)


_reminder_popup_instance = None


def show_reminder_popup(message: str):
    """弹出提醒悬浮窗。"""
    global _reminder_popup_instance
    if _reminder_popup_instance is None:
        _reminder_popup_instance = ReminderPopup()
    _reminder_popup_instance.show_message(message)
