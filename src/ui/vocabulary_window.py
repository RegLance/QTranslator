"""单词收藏窗口：列表 + 详情（浏览、删除、导出）。"""
from __future__ import annotations
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
try:
    from ..utils.i18n import t
except ImportError:
    from src.utils.i18n import t


import json
from pathlib import Path
from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt, QPoint, QPointF, QEvent, QObject, QTimer, pyqtSignal, QThread
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QMouseEvent,
    QCloseEvent,
    QTextCursor,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QHideEvent,
)
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
    QComboBox,
)
try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton

# (id, 界面标签, 英文 articlePrompt 喂给模型)
BIG_BANG_ARTICLE_OPTIONS: Tuple[Tuple[str, str, str], ...] = (
    ("story", "有趣的小故事", "an insteresting story"),
    ("newsletter", "政治简报", "a political newsletter"),
    ("sports", "体育简报", "a sports bulletin"),
    ("lyric", "一段歌词", "a catchy lyric"),
    ("poem", "一首诗", "a smooth poem"),
)

try:
    from ..config import APP_NAME
    from ..utils.theme import get_scrollbar_style, get_splitter_style, get_theme, get_combobox_style
    from ..utils.tts import get_tts
    from ..utils.tts_speak_indicator import TtsSpeakPrepareIndicator
    from ..utils.vocabulary import VocabularyItem, get_vocabulary
except ImportError:
    from src.config import APP_NAME
    from src.utils.theme import get_scrollbar_style, get_splitter_style, get_theme, get_combobox_style
    from src.utils.tts import get_tts
    from src.utils.tts_speak_indicator import TtsSpeakPrepareIndicator
    from src.utils.vocabulary import VocabularyItem, get_vocabulary


class BigBangWorker(QThread):
    """后台流式调用翻译 API（词汇短文生成）。"""

    chunk_received = pyqtSignal(str)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, article_prompt: str, words_csv: str, parent=None):
        super().__init__(parent)
        self._article_prompt = article_prompt
        self._words_csv = words_csv
        self._cancel = False

    def run(self) -> None:
        try:
            try:
                from ..core.translator import get_translator
            except ImportError:
                from src.core.translator import get_translator

            translator = get_translator()
            full = ""
            for chunk in translator.big_bang_stream(self._article_prompt, self._words_csv):
                if self._cancel:
                    return
                if chunk:
                    full += chunk
                    self.chunk_received.emit(chunk)
            if not self._cancel:
                self.finished_ok.emit(full)
        except Exception as e:
            if not self._cancel:
                self.failed.emit(str(e))

    def cancel(self) -> None:
        self._cancel = True


class VocabularyWindow(QWidget):
    """单词收藏窗口"""

    # 双击条目标在翻译窗口打开
    open_in_translator = pyqtSignal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("VocabularyWindow")
        try:
            from ..config import get_config
        except ImportError:
            from src.config import get_config

        self._theme_style = get_config().get("theme.popup_style", "dark")

        self._is_dragging = False
        self._drag_start_pos: Optional[QPoint] = None
        self._drag_window_start_pos: Optional[QPoint] = None

        # 缓存上一次容器尺寸，避免 setGeometry 导致 Resize 死循环抖动
        self._last_trans_size = (0, 0)
        self._last_bb_output_size = (0, 0)

        # 不常驻置顶：「始终置顶」设置只控制翻译窗口
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        # 用时置顶、切走降级：「始终置顶」设置只控制翻译窗口
        try:
            from ..utils.window_front import install_activation_topmost
        except ImportError:
            from src.utils.window_front import install_activation_topmost
        install_activation_topmost(self)
        self._enable_windows_window_management()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(560, 520)
        self.resize(720, 640)

        # 任务栏图标
        self._set_window_icon()

        self._vocabulary = get_vocabulary()
        self._big_bang_worker: Optional[BigBangWorker] = None
        self._current_item: Optional[VocabularyItem] = None
        self._setup_ui()
        try:
            from .entrance import install_entrance
        except ImportError:
            from src.ui.entrance import install_entrance
        install_entrance(self)

        try:
            from ..utils.theme import get_theme_manager
        except ImportError:
            from src.utils.theme import get_theme_manager

        get_theme_manager().theme_changed.connect(self.update_theme)

        # 语言切换：即时重设文案（窗口尺寸不变）
        try:
            from ..utils.i18n import get_i18n_manager
        except ImportError:
            from src.utils.i18n import get_i18n_manager
        get_i18n_manager().language_changed.connect(self.retranslate_ui)

    @staticmethod
    def _create_speak_icon(theme: dict) -> QIcon:
        pixmap = QPixmap(18, 18)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icon_color = QColor(theme.get("text_muted", "#888888"))
        painter.setBrush(icon_color)
        painter.setPen(QPen(Qt.PenStyle.NoPen))
        triangle = [QPointF(5, 3), QPointF(5, 15), QPointF(15, 9)]
        painter.drawPolygon(*triangle)
        painter.end()
        return QIcon(pixmap)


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
            base = Path(__file__).parent.parent.parent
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


    def _setup_ui(self) -> None:
        theme = get_theme(self._theme_style)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self._content_frame = QFrame()
        self._content_frame.setObjectName("vocContentFrame")
        self._content_frame.setStyleSheet(f"""
            QFrame#vocContentFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_WIN}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        main_layout.addWidget(self._content_frame)

        outer = QVBoxLayout(self._content_frame)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(8)

        title_bar = QHBoxLayout()
        self._title_label = QLabel(t('单词收藏'))
        self._title_label.setObjectName("vocTitleLabel")
        self._title_label.setStyleSheet(
            f"#vocTitleLabel {{ color: {theme['text_primary']}; font-size: {_T.TYPE_HEAD}px; font-weight: bold; }}"
        )
        self._close_btn = AnimatedButton("×")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._close_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent; color: {theme['text_muted']};
                border: none; border-radius: {_T.pill(22)}px; font-size: {_T.TYPE_TITLE}px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {theme['close_hover']}; color: #fff; }}
            QPushButton:focus {{ outline: none; }}
        """
        )
        self._close_btn.clicked.connect(self.close)
        title_bar.addWidget(self._title_label)
        title_bar.addStretch()
        title_bar.addWidget(self._close_btn)
        outer.addLayout(title_bar)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(6)
        self._splitter.setStyleSheet(get_splitter_style(theme))
        self._list = QListWidget()
        try:
            from .list_anim import TwoLineRowDelegate
        except ImportError:
            from src.ui.list_anim import TwoLineRowDelegate

        def _trans_of(word):
            it = self._vocabulary.get_item(word)
            return getattr(it, 'translation', '') or '' if it is not None else ''

        self._list.setItemDelegate(TwoLineRowDelegate(self._list, secondary=_trans_of))
        self._list.setMinimumWidth(160)
        # 去掉 Windows 原生样式在当前项外画的黑色焦点框（保留方向键导航）
        try:
            from .focus_rect import suppress_item_focus_rect
        except ImportError:
            from src.ui.focus_rect import suppress_item_focus_rect
        suppress_item_focus_rect(self._list)
        self._list.setStyleSheet(
            f"""
            QListWidget {{ background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none; }}
            QListWidget:focus {{ outline: none; }}
            QListWidget::item {{
                padding: 8px;
                border-radius: {_T.R_SMALL}px;
                margin: 2px;
            }}
            QListWidget::item:selected {{
                background-color: {theme['accent_color']};
                color: {_T.contrast_text_on(theme['accent_color'])};
            }}
            QListWidget::item:hover:!selected {{
                background-color: {theme['list_item_hover']};
            }}
            {get_scrollbar_style(theme)}
        """
        )
        self._list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        try:
            from .scroll_fade import attach_scroll_fade
        except ImportError:
            from src.ui.scroll_fade import attach_scroll_fade
        attach_scroll_fade(self._list)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)

        detail = QFrame()
        detail.setMinimumWidth(240)
        detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        dv = QVBoxLayout(detail)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(0)

        self._trans_output_container = QWidget()
        self._trans_output_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._trans_output_container.setStyleSheet(
            "QWidget { background-color: transparent; border: none; }"
        )

        self._trans_plain = QPlainTextEdit(self._trans_output_container)
        self._trans_plain.setReadOnly(True)
        self._trans_plain.setPlaceholderText(t('译文'))
        self._trans_plain.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none;
            }}
            QPlainTextEdit:focus {{ outline: none; }}
            {get_scrollbar_style(theme)}
        """
        )

        self._trans_floating_frame = QFrame(self._trans_output_container)
        self._trans_floating_frame.setObjectName("vocTransFloatingFrame")
        self._trans_floating_frame.setStyleSheet(
            f"""
            QFrame#vocTransFloatingFrame {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
        """
        )
        trans_float_layout = QHBoxLayout(self._trans_floating_frame)
        trans_float_layout.setContentsMargins(4, 2, 4, 2)
        trans_float_layout.setSpacing(2)

        self._speak_word_btn = AnimatedButton()
        self._speak_word_btn.setObjectName("vocSpeakWordBtn")
        self._speak_word_btn.setFixedSize(28, 28)
        self._speak_word_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._speak_word_btn.setToolTip(t('朗读单词'))
        self._speak_word_btn.setIcon(self._create_speak_icon(theme))
        self._speak_word_btn.setEnabled(False)
        self._speak_word_btn.setStyleSheet(
            f"""
            QPushButton#vocSpeakWordBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#vocSpeakWordBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#vocSpeakWordBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
            QPushButton#vocSpeakWordBtn:disabled {{
                opacity: 0.35;
            }}
            QPushButton#vocSpeakWordBtn:focus {{
                outline: none;
            }}
        """
        )
        self._speak_word_btn.clicked.connect(self._speak_word)
        trans_float_layout.addWidget(self._speak_word_btn)
        self._trans_floating_frame.setFixedSize(36, 34)
        self._trans_floating_frame.raise_()

        self._trans_output_container.installEventFilter(self)

        self._tts_speak_word_prep = TtsSpeakPrepareIndicator(
            self,
            self._speak_word_btn,
            lambda: get_theme(self._theme_style),
            self._create_speak_icon,
        )

        dv.addWidget(self._trans_output_container, 1)

        self._splitter.addWidget(self._list)
        self._splitter.addWidget(detail)
        self._splitter.setSizes([220, 380])
        outer.addWidget(self._splitter, 1)

        # 空状态提示 + 行删除动画（删除/清空均可撤销）
        try:
            from .list_anim import EmptyStateOverlay
        except ImportError:
            from src.ui.list_anim import EmptyStateOverlay
        self._empty_overlay = EmptyStateOverlay(
            self._list, theme, t('暂无收藏单词'), t('在译文区点击星标即可收藏'))
        self._row_anim_busy = False

        row = QHBoxLayout()
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText(t('搜索原文或译文…'))
        self._search_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px;
                padding: 6px 12px; outline: none;
            }}
            QLineEdit:focus {{ outline: none; }}
        """
        )
        self._search_edit.textChanged.connect(self._reload_list)
        self._del_btn = AnimatedButton(t('删除选中'))
        self._export_btn = AnimatedButton(t('导出 JSON'))
        self._clear_btn = AnimatedButton(t('清空'))
        for b in (self._del_btn, self._export_btn, self._clear_btn):
            b.setStyleSheet(
                f"""
                QPushButton {{
                    background: {theme['button_bg']}; color: {theme['text_primary']};
                    border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
                }}
                QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            """
            )
        self._del_btn.clicked.connect(self._delete_selected)
        self._export_btn.clicked.connect(self._export_json)
        self._clear_btn.clicked.connect(self._clear_all)
        row.addWidget(self._search_edit, 1)
        self._count_label = QLabel()
        self._count_label.setStyleSheet(
            f"color: {theme['text_muted']}; font-size: {_T.TYPE_CAPTION}px; padding: 0 4px;")
        row.addWidget(self._count_label)
        row.addWidget(self._del_btn)
        row.addWidget(self._export_btn)
        row.addWidget(self._clear_btn)
        outer.addLayout(row)

        self._bb_title = QLabel(t('📝 词汇短文'))
        self._bb_title.setObjectName("bbTitle")
        self._bb_title.setStyleSheet(
            f"#bbTitle {{ color: {theme['text_primary']}; font-size: {_T.TYPE_BODY}px; font-weight: bold; margin-top: 4px; }}"
        )
        self._bb_hint = QLabel(
            t('按「复习次数」从高到低取原文，最多 50 条；若总数不足 50，则用当前已有的全部条目。将这些词用逗号连接后交给当前翻译 API，生成不超过约 160 词的短文。')
        )
        self._bb_hint.setWordWrap(True)
        self._bb_hint.setObjectName("bbHint")
        self._bb_hint.setStyleSheet(
            f"#bbHint {{ color: {theme['text_muted']}; font-size: {_T.TYPE_MICRO}px; }}")

        bb_row = QHBoxLayout()
        self._bb_genre_label = QLabel(t('体裁:'))
        self._bb_genre_label.setObjectName("bbGenreLabel")
        self._bb_genre_label.setStyleSheet(
            f"#bbGenreLabel {{ color: {theme['text_secondary']}; font-size: {_T.TYPE_CAPTION}px; background: transparent; }}"
        )
        self._bb_article_combo = QComboBox()
        for _id, label, prompt in BIG_BANG_ARTICLE_OPTIONS:
            self._bb_article_combo.addItem(t(label), prompt)
        self._bb_article_combo.setStyleSheet(get_combobox_style(theme))
        self._bb_go_btn = AnimatedButton(t('生成短文'))
        self._bb_stop_btn = AnimatedButton(t('停止'))
        self._bb_stop_btn.setEnabled(False)
        self._bb_go_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {theme['button_bg']}; color: {theme['text_primary']};
                border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            QPushButton:disabled {{
                background-color: {theme['scrollbar_handle']};
                color: {theme['text_muted']};
            }}
        """
        )
        self._bb_stop_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {theme['button_bg']}; color: {theme['text_primary']};
                border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            QPushButton:disabled {{
                background-color: {theme['scrollbar_handle']};
                color: {theme['text_muted']};
            }}
        """
        )
        self._bb_go_btn.clicked.connect(self._on_big_bang_clicked)
        self._bb_stop_btn.clicked.connect(self._on_big_bang_stop)
        bb_row.addWidget(self._bb_genre_label)
        bb_row.addWidget(self._bb_article_combo, 1)
        bb_row.addWidget(self._bb_go_btn)
        bb_row.addWidget(self._bb_stop_btn)

        self._bb_output_container = QWidget()
        self._bb_output_container.setMinimumHeight(120)
        self._bb_output_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding
        )
        self._bb_output_container.setStyleSheet(
            "QWidget { background-color: transparent; border: none; }"
        )
        self._bb_output = QPlainTextEdit(self._bb_output_container)
        self._bb_output.setReadOnly(True)
        self._bb_output.setPlaceholderText(t('生成的短文将显示在这里…'))
        self._bb_output.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none;
            }}
            QPlainTextEdit:focus {{ outline: none; }}
            {get_scrollbar_style(theme)}
        """
        )

        self._bb_floating_frame = QFrame(self._bb_output_container)
        self._bb_floating_frame.setObjectName("vocBbFloatingFrame")
        self._bb_floating_frame.setStyleSheet(
            f"""
            QFrame#vocBbFloatingFrame {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
        """
        )
        bb_float_layout = QHBoxLayout(self._bb_floating_frame)
        bb_float_layout.setContentsMargins(4, 2, 4, 2)
        bb_float_layout.setSpacing(2)
        self._bb_speak_btn = AnimatedButton()
        self._bb_speak_btn.setObjectName("vocBbSpeakBtn")
        self._bb_speak_btn.setFixedSize(28, 28)
        self._bb_speak_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._bb_speak_btn.setToolTip(t('朗读短文'))
        self._bb_speak_btn.setIcon(self._create_speak_icon(theme))
        self._bb_speak_btn.setEnabled(False)
        self._bb_speak_btn.setStyleSheet(
            f"""
            QPushButton#vocBbSpeakBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#vocBbSpeakBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#vocBbSpeakBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
            QPushButton#vocBbSpeakBtn:disabled {{
                opacity: 0.35;
            }}
            QPushButton#vocBbSpeakBtn:focus {{
                outline: none;
            }}
        """
        )
        self._bb_speak_btn.clicked.connect(self._speak_bb_output)
        bb_float_layout.addWidget(self._bb_speak_btn)
        self._bb_floating_frame.setFixedSize(36, 34)
        self._bb_floating_frame.raise_()
        self._bb_output_container.installEventFilter(self)

        self._tts_speak_bb_prep = TtsSpeakPrepareIndicator(
            self,
            self._bb_speak_btn,
            lambda: get_theme(self._theme_style),
            self._create_speak_icon,
        )

        outer.addWidget(self._bb_title)
        outer.addWidget(self._bb_hint)
        outer.addLayout(bb_row)
        outer.addWidget(self._bb_output_container)

    def eventFilter(self, watched: Optional[QObject], event: Optional[QEvent]) -> bool:
        if event is not None and event.type() == QEvent.Type.Resize:
            if watched is self._trans_output_container:
                self._update_trans_output_layout()
                return False
            if watched is self._bb_output_container:
                self._update_bb_output_layout()
                return False
        return super().eventFilter(watched, event)

    def _update_trans_output_layout(self) -> None:
        try:
            c = self._trans_output_container
            w, h = c.width(), c.height()
            if w <= 0 or h <= 0:
                return
            if (w, h) == self._last_trans_size:
                return
            self._last_trans_size = (w, h)
            self._trans_plain.setGeometry(0, 0, w, h)
            fw = self._trans_floating_frame.width()
            fh = self._trans_floating_frame.height()
            m = 6
            self._trans_floating_frame.move(w - fw - m, h - fh - m)
        except RuntimeError:
            pass

    def _update_bb_output_layout(self) -> None:
        try:
            c = self._bb_output_container
            w, h = c.width(), c.height()
            if w <= 0 or h <= 0:
                return
            if (w, h) == self._last_bb_output_size:
                return
            self._last_bb_output_size = (w, h)
            self._bb_output.setGeometry(0, 0, w, h)
            fw = self._bb_floating_frame.width()
            fh = self._bb_floating_frame.height()
            m = 6
            self._bb_floating_frame.move(w - fw - m, h - fh - m)
        except RuntimeError:
            pass

    def _refresh_overlay_layouts(self) -> None:
        """强制刷新浮动按钮位置（重置尺寸缓存后重新布局）。"""
        self._last_trans_size = (0, 0)
        self._last_bb_output_size = (0, 0)
        self._update_trans_output_layout()
        self._update_bb_output_layout()

    def _sync_bb_speak_btn_enabled(self) -> None:
        try:
            self._bb_speak_btn.setEnabled(bool((self._bb_output.toPlainText() or "").strip()))
        except RuntimeError:
            pass

    def _set_big_bang_busy(self, busy: bool) -> None:
        try:
            from .busy import start_busy_dots
        except ImportError:
            from src.ui.busy import start_busy_dots
        if busy:
            start_busy_dots(self._bb_go_btn, t('生成中'))
        else:
            _stop = getattr(self._bb_go_btn, '_busy_dots_stop', None)
            if _stop:
                _stop()
            self._bb_go_btn.setText(t('生成短文'))
        self._bb_go_btn.setEnabled(not busy)
        self._bb_stop_btn.setEnabled(busy)
        self._bb_article_combo.setEnabled(not busy)

    def _on_big_bang_clicked(self) -> None:
        if self._big_bang_worker is not None and self._big_bang_worker.isRunning():
            return
        items = self._vocabulary.list_frequency_items(50)
        if not items:
            QMessageBox.information(
                self, APP_NAME, t('请先收藏一些单词后再使用「词汇短文」。')
            )
            return
        words_csv = ",".join(it.word for it in items)
        prompt = self._bb_article_combo.currentData()
        if not prompt:
            prompt = BIG_BANG_ARTICLE_OPTIONS[0][2]
        self._bb_output.clear()
        self._sync_bb_speak_btn_enabled()
        self._set_big_bang_busy(True)
        self._big_bang_worker = BigBangWorker(str(prompt), words_csv, self)
        self._big_bang_worker.chunk_received.connect(self._on_big_bang_chunk)
        self._big_bang_worker.finished_ok.connect(self._on_big_bang_finished)
        self._big_bang_worker.failed.connect(self._on_big_bang_failed)
        self._big_bang_worker.start()

    def _on_big_bang_chunk(self, chunk: str) -> None:
        cur = self._bb_output.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        cur.insertText(chunk)
        self._bb_output.setTextCursor(cur)
        self._sync_bb_speak_btn_enabled()

    def _on_big_bang_finished(self, _full: str) -> None:
        self._set_big_bang_busy(False)
        self._big_bang_worker = None
        self._sync_bb_speak_btn_enabled()

    def _on_big_bang_failed(self, message: str) -> None:
        self._set_big_bang_busy(False)
        self._big_bang_worker = None
        self._sync_bb_speak_btn_enabled()
        QMessageBox.warning(self, APP_NAME, t('词汇短文生成失败：{0}', message))

    def _on_big_bang_stop(self) -> None:
        if self._big_bang_worker is not None and self._big_bang_worker.isRunning():
            self._big_bang_worker.cancel()
            self._big_bang_worker.wait(3000)
        self._set_big_bang_busy(False)
        self._big_bang_worker = None
        self._sync_bb_speak_btn_enabled()

    def _stop_tts_playback(self) -> None:
        try:
            get_tts().stop()
            self._tts_speak_word_prep.end_prepare()
            self._tts_speak_bb_prep.end_prepare()
        except Exception:
            pass

    def _speak_bb_output(self) -> None:
        text = (self._bb_output.toPlainText() or "").strip()
        if not text:
            return
        tts = get_tts()
        if (
            tts.is_speaking()
            or self._tts_speak_word_prep.is_preparing()
            or self._tts_speak_bb_prep.is_preparing()
        ):
            if self._tts_speak_bb_prep.is_preparing():
                # 同一按钮：toggle 停止
                self._stop_tts_playback()
                return
            # 其他按钮/窗口：停止后切换
            self._stop_tts_playback()
        self._tts_speak_bb_prep.attach_to_tts_engine(tts)
        ok = tts.speak(text, lang_hint=None)
        if ok:
            self._tts_speak_bb_prep.start_prepare()
        else:
            self._tts_speak_bb_prep.end_prepare()

    def _speak_word(self) -> None:
        if not self._current_item or not (self._current_item.word or "").strip():
            return
        tts = get_tts()
        if (
            tts.is_speaking()
            or self._tts_speak_word_prep.is_preparing()
            or self._tts_speak_bb_prep.is_preparing()
        ):
            if self._tts_speak_word_prep.is_preparing():
                # 同一按钮：toggle 停止
                self._stop_tts_playback()
                return
            # 其他按钮/窗口：停止后切换
            self._stop_tts_playback()
        self._tts_speak_word_prep.attach_to_tts_engine(tts)
        ok = tts.speak(self._current_item.word.strip(), lang_hint=None)
        if ok:
            self._tts_speak_word_prep.start_prepare()
        else:
            self._tts_speak_word_prep.end_prepare()

    def _item_word(self, item: Optional[QListWidgetItem]) -> Optional[str]:
        if item is None:
            return None
        w = item.data(Qt.ItemDataRole.UserRole)
        return str(w) if w else None

    def _reload_list(self) -> None:
        kw = self._search_edit.text().strip()
        items: List[VocabularyItem] = self._vocabulary.search(kw)
        self._list.blockSignals(True)
        self._list.clear()
        for it in items:
            li = QListWidgetItem(it.word[:80] + ("…" if len(it.word) > 80 else ""))
            li.setData(Qt.ItemDataRole.UserRole, it.word)
            self._list.addItem(li)
        self._list.blockSignals(False)
        self._current_item = None
        self._speak_word_btn.setEnabled(False)
        self._trans_plain.clear()
        if self._list.count() > 0:
            self._list.setCurrentRow(0)
            # 信号可能被上游阻塞过：强制同步一次详情，防左选中/右详情不一致
            self._on_selection_changed(self._list.currentItem(), None)
        n = self._list.count()
        if kw:
            self._count_label.setText(t('找到 {0} 条记录', n))
        else:
            self._count_label.setText(t('共 {0} 条记录', n))
        self._sync_empty_state(n, bool(kw))

    def _sync_empty_state(self, count: int, searching: bool = False) -> None:
        ov = getattr(self, '_empty_overlay', None)
        if ov is None:
            return
        if count == 0:
            if searching:
                ov.set_text(t('未找到匹配的记录'), t('换个关键词试试'))
            else:
                ov.set_text(t('暂无收藏单词'), t('在译文区点击星标即可收藏'))
        ov.sync(count)

    def _show_undo_toast(self, message: str, items: list) -> None:
        try:
            from .toast import UndoToastWidget
        except ImportError:
            from src.ui.toast import UndoToastWidget

        def undo():
            self._vocabulary.restore_items(items)
            self._reload_list()

        UndoToastWidget.show_message(message, undo)

    def _on_selection_changed(
        self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]
    ) -> None:
        wkey = self._item_word(cur)
        if not wkey:
            self._current_item = None
            self._speak_word_btn.setEnabled(False)
            self._trans_plain.clear()
            return
        it = self._vocabulary.get_item(wkey)
        if not it:
            self._current_item = None
            self._speak_word_btn.setEnabled(False)
            return
        self._current_item = it
        self._speak_word_btn.setEnabled(bool((it.word or "").strip()))
        self._trans_plain.setPlainText(it.translation)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        wkey = self._item_word(item)
        if not wkey:
            return
        it = self._vocabulary.get_item(wkey)
        if it:
            self.open_in_translator.emit(it.word, it.translation)

    def _delete_selected(self) -> None:
        if getattr(self, '_row_anim_busy', False):
            return
        row = self._list.currentRow()
        item = self._list.item(row) if row >= 0 else None
        wkey = self._item_word(item)
        if not wkey:
            return
        snapshot = self._vocabulary.get_item(wkey)
        self._row_anim_busy = True
        theme = get_theme(self._theme_style)
        try:
            from .list_anim import fade_remove_row
        except ImportError:
            from src.ui.list_anim import fade_remove_row

        def after():
            self._row_anim_busy = False
            self._vocabulary.remove_item(wkey)
            self._reload_list()
            if snapshot is not None:
                self._show_undo_toast(t('已删除 {0} 条记录', 1), [snapshot])

        fade_remove_row(self._list, row, after,
                        text_color=theme['text_primary'])

    def _export_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, t('导出单词收藏'), str(Path.home() / "Downloads" / "qtranslator_vocabulary.json"), "JSON (*.json)"
        )
        if not path:
            return
        try:
            data = [it.to_dict() for it in self._vocabulary.list_items()]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, t('导出失败: {0}', e))

    def _clear_all(self) -> None:
        if self._list.count() == 0:
            return
        r = QMessageBox.question(
            self,
            APP_NAME,
            t('确定清空全部单词收藏？'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if r != QMessageBox.StandardButton.Yes:
            return
        snapshot = self._vocabulary.list_items()
        n = len(snapshot)
        self._vocabulary.clear_all()
        self._reload_list()
        if n:
            self._show_undo_toast(t('已清空 {0} 条记录', n), snapshot)

    def show_window(self) -> None:
        self.update_theme()
        self._reload_list()
        screen = QApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            self.move(
                g.x() + (g.width() - self.width()) // 2,
                g.y() + (g.height() - self.height()) // 2,
            )
        self.show()
        # 唤醒时刻短暂置前一次
        try:
            from ..utils.window_front import bring_to_front_once
        except ImportError:
            from src.utils.window_front import bring_to_front_once
        bring_to_front_once(self)
        QTimer.singleShot(0, self._refresh_overlay_layouts)

    def retranslate_ui(self):
        """语言切换：重设词汇窗口静态文案（窗口尺寸不变）。"""
        if not hasattr(self, '_title_label'):
            return
        self._title_label.setText(t('单词收藏'))
        self._trans_plain.setPlaceholderText(t('译文'))
        self._speak_word_btn.setToolTip(t('朗读单词'))
        self._search_edit.setPlaceholderText(t('搜索原文或译文…'))
        self._del_btn.setText(t('删除选中'))
        self._export_btn.setText(t('导出 JSON'))
        self._clear_btn.setText(t('清空'))
        self._bb_title.setText(t('📝 词汇短文'))
        self._bb_hint.setText(t('按「复习次数」从高到低取原文，最多 50 条；若总数不足 50，则用当前已有的全部条目。将这些词用逗号连接后交给当前翻译 API，生成不超过约 160 词的短文。'))
        self._bb_genre_label.setText(t('体裁:'))
        self._bb_go_btn.setText(t('生成短文'))
        self._bb_stop_btn.setText(t('停止'))
        self._bb_output.setPlaceholderText(t('生成的短文将显示在这里…'))
        self._bb_speak_btn.setToolTip(t('朗读短文'))
        # 体裁下拉：重译显示，itemData(prompt) 与当前选择不变
        self._bb_article_combo.blockSignals(True)
        _cur = self._bb_article_combo.currentData()
        self._bb_article_combo.clear()
        for _id, label, prompt in BIG_BANG_ARTICLE_OPTIONS:
            self._bb_article_combo.addItem(t(label), prompt)
        for _i in range(self._bb_article_combo.count()):
            if self._bb_article_combo.itemData(_i) == _cur:
                self._bb_article_combo.setCurrentIndex(_i)
                break
        self._bb_article_combo.blockSignals(False)
        # 计数与空状态文案随语言刷新（不改列表内容与当前选择）
        _n = self._list.count()
        _kw = self._search_edit.text().strip()
        self._count_label.setText(
            t('找到 {0} 条记录', _n) if _kw else t('共 {0} 条记录', _n))
        self._sync_empty_state(_n, bool(_kw))


    def update_theme(self) -> None:
        try:
            from .anim_clock import crossfade_repaint
        except ImportError:
            from src.ui.anim_clock import crossfade_repaint
        crossfade_repaint(self, self.update_theme_impl)

    def update_theme_impl(self) -> None:
        try:
            from ..config import get_config
        except ImportError:
            from src.config import get_config

        self._theme_style = get_config().get("theme.popup_style", "dark")
        theme = get_theme(self._theme_style)
        self._content_frame.setStyleSheet(f"""
            QFrame#vocContentFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_WIN}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        self._title_label.setStyleSheet(
            f"#vocTitleLabel {{ color: {theme['text_primary']}; font-size: {_T.TYPE_HEAD}px; font-weight: bold; }}"
        )
        self._list.setStyleSheet(
            f"""
            QListWidget {{ background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none; }}
            QListWidget:focus {{ outline: none; }}
            QListWidget::item {{
                padding: 8px;
                border-radius: {_T.R_SMALL}px;
                margin: 2px;
            }}
            QListWidget::item:selected {{
                background-color: {theme['accent_color']};
                color: {_T.contrast_text_on(theme['accent_color'])};
            }}
            QListWidget::item:hover:!selected {{
                background-color: {theme['list_item_hover']};
            }}
            {get_scrollbar_style(theme)}
        """
        )
        self._splitter.setStyleSheet(get_splitter_style(theme))
        if hasattr(self, '_empty_overlay'):
            self._empty_overlay.set_theme(theme)
        if hasattr(self, '_count_label'):
            self._count_label.setStyleSheet(
                f"color: {theme['text_muted']}; font-size: {_T.TYPE_CAPTION}px; padding: 0 4px;")
        self._tts_speak_word_prep.sync_theme_icons()
        self._speak_word_btn.setStyleSheet(
            f"""
            QPushButton#vocSpeakWordBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#vocSpeakWordBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#vocSpeakWordBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
            QPushButton#vocSpeakWordBtn:disabled {{
                opacity: 0.35;
            }}
            QPushButton#vocSpeakWordBtn:focus {{
                outline: none;
            }}
        """
        )
        self._trans_floating_frame.setStyleSheet(
            f"""
            QFrame#vocTransFloatingFrame {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
        """
        )
        self._trans_plain.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none;
            }}
            QPlainTextEdit:focus {{ outline: none; }}
            {get_scrollbar_style(theme)}
        """
        )
        self._search_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px;
                padding: 6px 12px; outline: none;
            }}
            QLineEdit:focus {{ outline: none; }}
        """
        )
        for b in (self._del_btn, self._export_btn, self._clear_btn):
            b.setStyleSheet(
                f"""
                QPushButton {{
                    background: {theme['button_bg']}; color: {theme['text_primary']};
                    border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
                }}
                QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            """
            )
        self._bb_title.setStyleSheet(
            f"#bbTitle {{ color: {theme['text_primary']}; font-size: {_T.TYPE_BODY}px; font-weight: bold; margin-top: 4px; }}"
        )
        self._bb_hint.setObjectName("bbHint")
        self._bb_hint.setStyleSheet(
            f"#bbHint {{ color: {theme['text_muted']}; font-size: {_T.TYPE_MICRO}px; }}")
        self._bb_genre_label.setStyleSheet(
            f"#bbGenreLabel {{ color: {theme['text_secondary']}; font-size: {_T.TYPE_CAPTION}px; background: transparent; }}"
        )
        self._bb_article_combo.setStyleSheet(get_combobox_style(theme))
        self._bb_floating_frame.setStyleSheet(
            f"""
            QFrame#vocBbFloatingFrame {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
        """
        )
        self._tts_speak_bb_prep.sync_theme_icons()
        self._bb_speak_btn.setStyleSheet(
            f"""
            QPushButton#vocBbSpeakBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#vocBbSpeakBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#vocBbSpeakBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
            QPushButton#vocBbSpeakBtn:disabled {{
                opacity: 0.35;
            }}
            QPushButton#vocBbSpeakBtn:focus {{
                outline: none;
            }}
        """
        )
        self._bb_output.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background: {theme['input_bg']}; color: {theme['text_primary']};
                border: 1px solid {theme['border_color']}; border-radius: {_T.R_CTRL}px; outline: none;
            }}
            QPlainTextEdit:focus {{ outline: none; }}
            {get_scrollbar_style(theme)}
        """
        )
        self._bb_go_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {theme['button_bg']}; color: {theme['text_primary']};
                border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            QPushButton:disabled {{
                background-color: {theme['scrollbar_handle']};
                color: {theme['text_muted']};
            }}
        """
        )
        self._bb_stop_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {theme['button_bg']}; color: {theme['text_primary']};
                border: none; border-radius: {_T.R_CTRL}px; padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {theme['button_hover']}; }}
            QPushButton:focus {{ outline: none; }}
            QPushButton:disabled {{
                background-color: {theme['scrollbar_handle']};
                color: {theme['text_muted']};
            }}
        """
        )
        self._close_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent; color: {theme['text_muted']};
                border: none; border-radius: {_T.pill(22)}px; font-size: {_T.TYPE_TITLE}px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {theme['close_hover']}; color: #fff; }}
            QPushButton:focus {{ outline: none; }}
        """
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if pos.y() <= 36:
                self._is_dragging = True
                self._drag_start_pos = event.globalPosition().toPoint()
                self._drag_window_start_pos = self.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_dragging and self._drag_start_pos and self._drag_window_start_pos:
            delta = event.globalPosition().toPoint() - self._drag_start_pos
            self.move(self._drag_window_start_pos + delta)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        self._stop_tts_playback()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_tts_playback()
        self._on_big_bang_stop()
        super().closeEvent(event)


_voc_window: Optional[VocabularyWindow] = None


def get_vocabulary_window() -> VocabularyWindow:
    global _voc_window
    if _voc_window is None:
        _voc_window = VocabularyWindow()
    return _voc_window
