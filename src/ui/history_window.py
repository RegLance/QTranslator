"""翻译历史窗口模块 - 显示和管理翻译历史"""
try:
    from ..utils.i18n import t
except ImportError:
    from src.utils.i18n import t

from typing import Optional, List
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QListWidget, QListWidgetItem, QFrame,
    QGraphicsDropShadowEffect, QLineEdit, QDialog,
    QAbstractItemView, QSplitter, QScrollArea, QFileDialog, QMenu
)
from PyQt6.QtCore import Qt, QPoint, pyqtSignal, QRect, QTimer
from PyQt6.QtGui import QColor, QCursor, QMouseEvent, QIcon, QPainter, QPixmap, QPen, QHideEvent, QShortcut, QKeySequence
try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton
try:
    from .icon_flash import flash_icon, make_check_icon
except ImportError:
    from src.ui.icon_flash import flash_icon, make_check_icon

try:
    from ..utils.history import get_history, HistoryItem
    from ..utils.theme import get_theme, get_scrollbar_style, get_splitter_style, get_menu_style, contrast_text_on
    from ..config import APP_NAME, get_config
    from ..utils.tts import get_tts
    from ..utils.tts_speak_indicator import TtsSpeakPrepareIndicator
except ImportError:
    from src.utils.history import get_history, HistoryItem
    from src.utils.theme import get_theme, get_scrollbar_style, get_splitter_style, get_menu_style, contrast_text_on
    from src.config import APP_NAME, get_config
    from src.utils.tts import get_tts
    from src.utils.tts_speak_indicator import TtsSpeakPrepareIndicator


class HistoryWindow(QWidget):
    """翻译历史窗口（无边框风格，支持调整大小和主题切换）"""

    # 信号
    item_selected = pyqtSignal(str, str)  # 原文, 译文

    def __init__(self):
        super().__init__()

        # 设置窗口对象名称，用于识别
        self.setObjectName("HistoryWindow")

        # 窗口状态
        self._is_maximized = False
        self._normal_geometry: Optional[QRect] = None

        # 拖动状态
        self._is_dragging = False
        self._drag_start_pos: Optional[QPoint] = None
        self._drag_window_start_pos: Optional[QPoint] = None

        # 调整大小状态
        self._is_resizing = False
        self._resize_edge: Optional[str] = None
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geometry: Optional[QRect] = None

        # 加载主题
        self._theme_style = get_config().get('theme.popup_style', 'dark')
        self._applied_theme_signature = None

        # 设置无边框窗口属性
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
        self.setMinimumSize(550, 450)
        self.resize(700, 600)

        # 开启鼠标追踪
        self.setMouseTracking(True)

        # 设置窗口图标（任务栏图标）
        self._set_window_icon()

        self._history = get_history()
        self._setup_ui()
        self._load_history()
        try:
            from .entrance import install_entrance
        except ImportError:
            from src.ui.entrance import install_entrance
        install_entrance(self)

        # 连接主题变更信号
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
        self._applied_theme_signature = self._get_theme_signature()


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


    def _create_speak_icon(self, theme: dict) -> QIcon:
        """创建朗读图标（播放三角形）"""
        pixmap = QPixmap(18, 18)
        pixmap.fill(QColor(0, 0, 0, 0))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 图标颜色使用主题的 muted 文本颜色
        icon_color = QColor(theme.get('text_muted', '#888888'))

        # 绘制播放三角形
        painter.setBrush(icon_color)
        painter.setPen(QPen(Qt.PenStyle.NoPen))

        # 三角形的三个顶点
        from PyQt6.QtCore import QPointF
        triangle = [
            QPointF(5, 3),    # 左上
            QPointF(5, 15),   # 左下
            QPointF(15, 9),   # 右中
        ]
        painter.drawPolygon(*triangle)

        painter.end()

        return QIcon(pixmap)

    def _setup_ui(self):
        """设置UI"""
        theme = get_theme(self._theme_style)

        # 主布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 内容容器
        self._content_frame = QFrame()
        self._content_frame.setObjectName("contentFrame")
        self._content_frame.setStyleSheet(f"""
            QFrame#contentFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_CARD}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        # 开启鼠标追踪
        self._content_frame.setMouseTracking(True)
        layout.addWidget(self._content_frame)

        # 添加阴影效果（统一 elevation 代币）
        _T.apply_shadow(self._content_frame, theme, 'mid')

        # 内容布局
        content_layout = QVBoxLayout(self._content_frame)
        content_layout.setContentsMargins(12, 8, 12, 12)
        content_layout.setSpacing(10)

        # 标题栏
        self._title_bar = QFrame()
        self._title_bar.setObjectName("titleBar")
        self._title_bar.setFixedHeight(28)
        self._title_bar.setStyleSheet(f"""
            QFrame#titleBar {{
                background-color: transparent;
                border-bottom: 1px solid {theme['border_color']};
            }}
            QFrame#titleBar:hover {{
                background-color: {theme['button_bg']};
            }}
        """)
        # 开启鼠标追踪，让鼠标移动事件能传递到主窗口
        self._title_bar.setMouseTracking(True)

        title_layout = QHBoxLayout(self._title_bar)
        title_layout.setContentsMargins(8, 0, 8, 0)

        self._title_label = QLabel(t('翻译历史'))
        self._title_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)
        title_layout.addWidget(self._title_label)
        title_layout.addStretch()

        # 导出按钮
        self._export_btn = AnimatedButton(t('导出'))
        self._export_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                font-size: {_T.TYPE_CAPTION}px;
                padding: 2px 8px;
            }}
            QPushButton:hover {{
                color: {theme['accent_color']};
            }}
        """)
        self._export_btn.clicked.connect(self._export_history)
        title_layout.addWidget(self._export_btn)

        # 清空按钮
        self._clear_btn = AnimatedButton(t('清空'))
        self._clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                font-size: {_T.TYPE_CAPTION}px;
                padding: 2px 8px;
            }}
            QPushButton:hover {{
                color: {theme['close_hover']};
            }}
        """)
        self._clear_btn.clicked.connect(self._clear_history)
        title_layout.addWidget(self._clear_btn)

        # 最小化按钮
        self._minimize_btn = AnimatedButton("─")
        self._minimize_btn.setObjectName("minimizeBtn")
        self._minimize_btn.setFixedSize(22, 22)
        self._minimize_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._minimize_btn.setStyleSheet(f"""
            QPushButton#minimizeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_CAPTION}px;
                font-weight: bold;
            }}
            QPushButton#minimizeBtn:hover {{
                background-color: {theme['button_hover']};
                color: {theme['text_primary']};
            }}
        """)
        self._minimize_btn.clicked.connect(self._on_minimize)
        title_layout.addWidget(self._minimize_btn)

        # 最大化按钮
        self._maximize_btn = AnimatedButton("□")
        self._maximize_btn.setObjectName("maximizeBtn")
        self._maximize_btn.setFixedSize(22, 22)
        self._maximize_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._maximize_btn.setStyleSheet(f"""
            QPushButton#maximizeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_CAPTION}px;
                font-weight: bold;
                padding-bottom: 2px;
            }}
            QPushButton#maximizeBtn:hover {{
                background-color: {theme['button_hover']};
                color: {theme['text_primary']};
            }}
        """)
        self._maximize_btn.clicked.connect(self._on_maximize)
        title_layout.addWidget(self._maximize_btn)

        # 关闭按钮
        self._close_btn = AnimatedButton("×")
        self._close_btn.setObjectName("closeBtn")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._close_btn.setStyleSheet(f"""
            QPushButton#closeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                padding-bottom: 1px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: {theme['close_hover']};
                color: #ffffff;
            }}
        """)
        self._close_btn.clicked.connect(self.hide)
        title_layout.addWidget(self._close_btn)

        content_layout.addWidget(self._title_bar)

        # 搜索栏
        search_bar = QFrame()
        search_bar.setStyleSheet("QFrame { background-color: transparent; }")
        search_layout = QHBoxLayout(search_bar)
        search_layout.setContentsMargins(0, 0, 0, 0)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText(t('搜索历史...'))
        self._search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {theme['input_bg']};
                border: 1px solid {theme['input_border']};
                border-radius: {_T.R_SMALL}px;
                padding: 8px;
                color: {theme['text_primary']};
                font-size: {_T.TYPE_BODY}px;
            }}
            QLineEdit:focus {{ border-color: {theme['accent_color']}; }}
        """)
        self._search_input.textChanged.connect(self._on_search_input_changed)
        # 搜索防抖定时器：用户停止输入 300ms 后才执行搜索，避免每个字符都重建列表
        self._search_debounce_timer = QTimer()
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(300)
        self._search_debounce_timer.timeout.connect(self._do_search)
        self._pending_search_keyword: str = ""
        search_layout.addWidget(self._search_input)

        content_layout.addWidget(search_bar)

        # 分割器 - 历史列表和详情
        self._splitter = QSplitter(Qt.Orientation.Vertical)
        self._splitter.setStyleSheet(get_splitter_style(theme))
        self._splitter.setHandleWidth(8)
        self._splitter.setChildrenCollapsible(False)

        # 历史列表
        self._history_list = QListWidget()
        try:
            from .list_anim import MetaRowDelegate
        except ImportError:
            from src.ui.list_anim import MetaRowDelegate
        self._history_list.setItemDelegate(MetaRowDelegate(self._history_list))
        # 去掉 Windows 原生样式在当前项外画的黑色焦点框（保留方向键导航）
        try:
            from .focus_rect import suppress_item_focus_rect
        except ImportError:
            from src.ui.focus_rect import suppress_item_focus_rect
        suppress_item_focus_rect(self._history_list)
        self._history_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {theme['bg_secondary']};
                border: 1px solid {theme['border_color']};
                border-radius: {_T.R_SMALL}px;
                color: {theme['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                padding: 4px;
                outline: none;
            }}
            QListWidget:focus {{
                outline: none;
            }}
            QListWidget::item {{
                padding: 8px;
                border-radius: {_T.R_SMALL}px;
                margin: 2px;
            }}
            QListWidget::item:selected {{
                background-color: {theme['accent_color']};
                color: {contrast_text_on(theme['accent_color'])};
            }}
            QListWidget::item:hover:!selected {{
                background-color: {theme['list_item_hover']};
            }}
            {get_scrollbar_style(theme)}
        """)
        self._history_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._history_list.itemClicked.connect(self._on_item_clicked)
        self._history_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._splitter.addWidget(self._history_list)

        # 空状态提示 + 单条删除（Delete 键 / 右键菜单），删除与清空均可撤销
        try:
            from .list_anim import EmptyStateOverlay
        except ImportError:
            from src.ui.list_anim import EmptyStateOverlay
        self._empty_overlay = EmptyStateOverlay(
            self._history_list, theme,
            t('暂无翻译历史'), t('翻译后会自动保存到这里'))
        self._row_anim_busy = False
        self._history_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._history_list.customContextMenuRequested.connect(self._on_list_context_menu)
        _del_sc = QShortcut(QKeySequence(Qt.Key.Key_Delete), self._history_list)
        _del_sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        _del_sc.activated.connect(self._delete_current_record)

        # 详情面板 - 使用滚动区域
        self._detail_scroll = QScrollArea()
        self._detail_scroll.setWidgetResizable(True)
        self._detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 滚动条闲时淡显隐（与翻译窗同套行为）
        try:
            from .scroll_fade import attach_scroll_fade
        except ImportError:
            from src.ui.scroll_fade import attach_scroll_fade
        attach_scroll_fade(self._history_list)
        attach_scroll_fade(self._detail_scroll)
        self._detail_scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: {theme['bg_secondary']};
                border: 1px solid {theme['border_color']};
                border-radius: {_T.R_SMALL}px;
            }}
            {get_scrollbar_style(theme)}
        """)

        # 详情内容容器
        self._detail_container = QWidget()
        self._detail_container.setObjectName("detailContainer")
        self._detail_container.setStyleSheet(
            f"#detailContainer {{ background-color: {theme['bg_secondary']}; }}")
        detail_layout = QVBoxLayout(self._detail_container)
        detail_layout.setContentsMargins(15, 12, 15, 12)
        detail_layout.setSpacing(10)

        # 详情标题
        self._detail_title = QLabel(t('详情'))
        self._detail_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['accent_color']};
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
        """)
        detail_layout.addWidget(self._detail_title)

        # 原文标签
        self._original_label_title = QLabel(t('原文：'))
        self._original_label_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)
        detail_layout.addWidget(self._original_label_title)

        # 原文显示
        self._original_detail = QLabel()
        self._original_detail.setStyleSheet(f"""
            QLabel {{
                color: {theme['original_text']};
                font-size: {_T.TYPE_BODY}px;
                line-height: 1.5;
            }}
        """)
        self._original_detail.setWordWrap(True)
        self._original_detail.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self._original_detail)

        # 分隔线
        self._separator1 = QFrame()
        self._separator1.setFixedHeight(1)
        self._separator1.setStyleSheet(f"QFrame {{ background-color: {theme['border_color']}; margin: 5px 0; }}")
        detail_layout.addWidget(self._separator1)

        # 译文标签
        self._translated_label_title = QLabel(t('译文：'))
        self._translated_label_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)
        detail_layout.addWidget(self._translated_label_title)

        # 译文显示
        self._translated_detail = QLabel()
        self._translated_detail.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_primary']};
                font-size: {_T.TYPE_TITLE}px;
                line-height: 1.6;
            }}
        """)
        self._translated_detail.setWordWrap(True)
        self._translated_detail.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self._translated_detail, 1)

        # 分隔线
        self._separator2 = QFrame()
        self._separator2.setFixedHeight(1)
        self._separator2.setStyleSheet(f"QFrame {{ background-color: {theme['border_color']}; margin: 5px 0; }}")
        detail_layout.addWidget(self._separator2)

        # 时间和语言信息
        self._meta_label = QLabel()
        self._meta_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_BODY}px;
            }}
        """)
        detail_layout.addWidget(self._meta_label)

        # 按钮区域
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        # 复制原文按钮
        self._copy_original_btn = AnimatedButton(t('复制原文'))
        self._copy_original_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['button_bg']};
                color: {theme['text_primary']};
                border: none;
                border-radius: {_T.R_SMALL}px;
                padding: 6px 12px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton:hover {{
                background-color: {theme['button_hover']};
            }}
        """)
        self._copy_original_btn.clicked.connect(self._copy_original)
        btn_layout.addWidget(self._copy_original_btn)

        # 朗读原文按钮 - 使用绘制的播放图标
        self._speak_original_btn = AnimatedButton()
        self._speak_original_btn.setObjectName("speakOriginalBtn")
        self._speak_original_btn.setFixedSize(28, 28)
        self._speak_original_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._speak_original_btn.setToolTip(t('朗读原文'))
        self._speak_original_btn.setIcon(self._create_speak_icon(theme))
        self._speak_original_btn.setStyleSheet(f"""
            QPushButton#speakOriginalBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#speakOriginalBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#speakOriginalBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
        """)
        self._speak_original_btn.clicked.connect(self._speak_original)
        btn_layout.addWidget(self._speak_original_btn)

        # 复制译文按钮
        self._copy_btn = AnimatedButton(t('复制译文'))
        self._copy_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['accent_color']};
                color: {contrast_text_on(theme['accent_color'])};
                border: none;
                border-radius: {_T.R_SMALL}px;
                padding: 6px 12px;
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme['accent_hover']};
            }}
        """)
        self._copy_btn.clicked.connect(self._copy_translated)
        btn_layout.addWidget(self._copy_btn)

        # 朗读译文按钮 - 使用绘制的播放图标
        self._speak_btn = AnimatedButton()
        self._speak_btn.setObjectName("speakTranslatedBtn")
        self._speak_btn.setFixedSize(28, 28)
        self._speak_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._speak_btn.setToolTip(t('朗读译文'))
        self._speak_btn.setIcon(self._create_speak_icon(theme))
        self._speak_btn.setStyleSheet(f"""
            QPushButton#speakTranslatedBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#speakTranslatedBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#speakTranslatedBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
        """)
        self._speak_btn.clicked.connect(self._speak_translated)
        btn_layout.addWidget(self._speak_btn)

        self._tts_speak_orig_prep = TtsSpeakPrepareIndicator(
            self,
            self._speak_original_btn,
            lambda: get_theme(self._theme_style),
            self._create_speak_icon,
        )
        self._tts_speak_trans_prep = TtsSpeakPrepareIndicator(
            self,
            self._speak_btn,
            lambda: get_theme(self._theme_style),
            self._create_speak_icon,
        )

        btn_layout.addStretch()
        detail_layout.addLayout(btn_layout)

        self._detail_scroll.setWidget(self._detail_container)
        self._splitter.addWidget(self._detail_scroll)
        self._splitter.setSizes([250, 350])

        content_layout.addWidget(self._splitter, 1)

        # 底部状态栏
        self._status_label = QLabel()
        self._status_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
                padding: 4px;
            }}
        """)
        content_layout.addWidget(self._status_label)

        # 当前选中的历史条目
        self._current_item: Optional[HistoryItem] = None

        # 为标题栏安装事件过滤器，以便处理鼠标移动事件更新光标
        self._title_bar.installEventFilter(self)
        self._title_label.installEventFilter(self)
        self._content_frame.installEventFilter(self)

    def retranslate_ui(self):
        """语言切换：重设历史窗口静态文案并刷新列表（窗口尺寸不变）。"""
        if not hasattr(self, '_title_label'):
            return
        self._title_label.setText(t('翻译历史'))
        self._export_btn.setText(t('导出'))
        self._clear_btn.setText(t('清空'))
        self._search_input.setPlaceholderText(t('搜索历史...'))
        self._detail_title.setText(t('详情'))
        self._original_label_title.setText(t('原文：'))
        self._translated_label_title.setText(t('译文：'))
        self._copy_original_btn.setText(t('复制原文'))
        self._speak_original_btn.setToolTip(t('朗读原文'))
        self._copy_btn.setText(t('复制译文'))
        self._speak_btn.setToolTip(t('朗读译文'))
        self._load_history()


    def update_theme(self):
        """更新主题"""
        new_signature = self._get_theme_signature()
        if self._applied_theme_signature == new_signature:
            return
        self._theme_style = new_signature[0]
        self._apply_theme()
        self._applied_theme_signature = new_signature

    def _get_theme_signature(self):
        """获取影响历史窗口样式的主题签名。"""
        config = get_config()
        return (
            config.get('theme.popup_style', 'dark'),
            config.get('theme.custom_accent', '#007AFF'),
            config.get('theme.custom_bg', '#2d2d2d'),
        )

    def _apply_theme(self):
        try:
            from .anim_clock import crossfade_repaint
        except ImportError:
            from src.ui.anim_clock import crossfade_repaint
        crossfade_repaint(self, self._apply_theme_impl)

    def _apply_theme_impl(self):
        """应用主题"""
        theme = get_theme(self._theme_style)
        if hasattr(self, '_empty_overlay'):
            self._empty_overlay.set_theme(theme)

        # 更新内容框架
        self._content_frame.setStyleSheet(f"""
            QFrame#contentFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_CARD}px;
                border: 1px solid {theme['border_color']};
            }}
        """)

        # 更新标题栏
        self._title_bar.setStyleSheet(f"""
            QFrame#titleBar {{
                background-color: transparent;
                border-bottom: 1px solid {theme['border_color']};
            }}
            QFrame#titleBar:hover {{
                background-color: {theme['button_bg']};
            }}
        """)

        # 更新标题标签
        self._title_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)

        # 更新关闭按钮
        self._close_btn.setStyleSheet(f"""
            QPushButton#closeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
                padding-bottom: 1px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: {theme['close_hover']};
                color: #ffffff;
            }}
        """)

        # 更新最小化按钮
        self._minimize_btn.setStyleSheet(f"""
            QPushButton#minimizeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_CAPTION}px;
                font-weight: bold;
            }}
            QPushButton#minimizeBtn:hover {{
                background-color: {theme['button_hover']};
                color: {theme['text_primary']};
            }}
        """)

        # 更新最大化按钮
        self._maximize_btn.setStyleSheet(f"""
            QPushButton#maximizeBtn {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_CAPTION}px;
                font-weight: bold;
                padding-bottom: 2px;
            }}
            QPushButton#maximizeBtn:hover {{
                background-color: {theme['button_hover']};
                color: {theme['text_primary']};
            }}
        """)

        # 更新搜索框
        self._search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {theme['input_bg']};
                border: 1px solid {theme['input_border']};
                border-radius: {_T.R_SMALL}px;
                padding: 8px;
                color: {theme['text_primary']};
                font-size: {_T.TYPE_BODY}px;
            }}
            QLineEdit:focus {{ border-color: {theme['accent_color']}; }}
        """)

        # 更新分割器
        self._splitter.setStyleSheet(get_splitter_style(theme))

        # 更新历史列表
        self._history_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {theme['bg_secondary']};
                border: 1px solid {theme['border_color']};
                border-radius: {_T.R_SMALL}px;
                color: {theme['text_primary']};
                font-size: {_T.TYPE_BODY}px;
                padding: 4px;
                outline: none;
            }}
            QListWidget:focus {{
                outline: none;
            }}
            QListWidget::item {{
                padding: 8px;
                border-radius: {_T.R_SMALL}px;
                margin: 2px;
            }}
            QListWidget::item:selected {{
                background-color: {theme['accent_color']};
                color: {contrast_text_on(theme['accent_color'])};
            }}
            QListWidget::item:hover:!selected {{
                background-color: {theme['list_item_hover']};
            }}
            {get_scrollbar_style(theme)}
        """)

        # 更新详情区域
        self._detail_scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: {theme['bg_secondary']};
                border: 1px solid {theme['border_color']};
                border-radius: {_T.R_SMALL}px;
            }}
            {get_scrollbar_style(theme)}
        """)

        self._detail_container.setStyleSheet(
            f"#detailContainer {{ background-color: {theme['bg_secondary']}; }}")

        # 更新详情标题
        self._detail_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['accent_color']};
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
        """)

        # 更新原文标签
        self._original_label_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)

        # 更新原文显示
        self._original_detail.setStyleSheet(f"""
            QLabel {{
                color: {theme['original_text']};
                font-size: {_T.TYPE_BODY}px;
                line-height: 1.5;
            }}
        """)

        # 更新分隔线
        self._separator1.setStyleSheet(f"QFrame {{ background-color: {theme['border_color']}; margin: 5px 0; }}")
        self._separator2.setStyleSheet(f"QFrame {{ background-color: {theme['border_color']}; margin: 5px 0; }}")

        # 更新译文标签
        self._translated_label_title.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
            }}
        """)

        # 更新译文显示
        self._translated_detail.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_primary']};
                font-size: {_T.TYPE_TITLE}px;
                line-height: 1.6;
            }}
        """)

        # 更新元信息标签
        self._meta_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_BODY}px;
            }}
        """)

        # 更新按钮
        self._copy_original_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['button_bg']};
                color: {theme['text_primary']};
                border: none;
                border-radius: {_T.R_SMALL}px;
                padding: 6px 12px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton:hover {{
                background-color: {theme['button_hover']};
            }}
        """)

        self._copy_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['accent_color']};
                color: {contrast_text_on(theme['accent_color'])};
                border: none;
                border-radius: {_T.R_SMALL}px;
                padding: 6px 12px;
                font-size: {_T.TYPE_BODY}px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme['accent_hover']};
            }}
        """)

        # 更新朗读原文按钮样式和图标
        self._tts_speak_orig_prep.sync_theme_icons()
        self._speak_original_btn.setStyleSheet(f"""
            QPushButton#speakOriginalBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#speakOriginalBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#speakOriginalBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
        """)

        # 更新朗读译文按钮样式和图标
        self._tts_speak_trans_prep.sync_theme_icons()
        self._speak_btn.setStyleSheet(f"""
            QPushButton#speakTranslatedBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.R_SMALL}px;
            }}
            QPushButton#speakTranslatedBtn:hover {{
                background-color: rgba(0, 0, 0, 0.1);
            }}
            QPushButton#speakTranslatedBtn:pressed {{
                background-color: rgba(0, 0, 0, 0.2);
            }}
        """)

        # 更新状态栏
        self._status_label.setStyleSheet(f"""
            QLabel {{
                color: {theme['text_muted']};
                font-size: {_T.TYPE_CAPTION}px;
                padding: 4px;
            }}
        """)

        # 更新导出按钮
        self._export_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                font-size: {_T.TYPE_CAPTION}px;
                padding: 2px 8px;
            }}
            QPushButton:hover {{
                color: {theme['accent_color']};
            }}
        """)

        # 更新清空按钮
        self._clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                font-size: {_T.TYPE_CAPTION}px;
                padding: 2px 8px;
            }}
            QPushButton:hover {{
                color: {theme['close_hover']};
            }}
        """)

    def _load_history(self):
        """加载历史记录"""
        self._history_list.clear()
        items = self._history.get_history(limit=100)

        for item in items:
            # 显示原文前50字符作为列表项
            display_text = item.original_text[:50]
            if len(item.original_text) > 50:
                display_text += "..."

            list_item = QListWidgetItem(f"[{item.timestamp}] {display_text}")
            list_item.setData(Qt.ItemDataRole.UserRole, item)
            self._history_list.addItem(list_item)

        self._status_label.setText(t('共 {0} 条记录', len(items)))
        self._sync_empty_state(len(items), False)

    def _on_search_input_changed(self, keyword: str):
        """搜索框内容变化时启动防抖定时器"""
        self._pending_search_keyword = keyword
        self._search_debounce_timer.start()  # 重置定时器，300ms 后执行

    def _do_search(self):
        """防抖定时器触发后执行实际搜索"""
        self._search_history(self._pending_search_keyword)

    def _search_history(self, keyword: str):
        """搜索历史"""
        self._history_list.clear()

        if keyword.strip():
            items = self._history.search_history(keyword)
        else:
            items = self._history.get_history(limit=100)

        for item in items:
            display_text = item.original_text[:50]
            if len(item.original_text) > 50:
                display_text += "..."

            list_item = QListWidgetItem(f"[{item.timestamp}] {display_text}")
            list_item.setData(Qt.ItemDataRole.UserRole, item)
            self._history_list.addItem(list_item)

        self._status_label.setText(t('找到 {0} 条记录', len(items)))
        self._sync_empty_state(len(items), bool(keyword.strip()))

    def _sync_empty_state(self, count: int, searching: bool = False):
        """列表为空时显示空状态（搜索无结果用另一套文案）。"""
        ov = getattr(self, '_empty_overlay', None)
        if ov is None:
            return
        if count == 0:
            if searching:
                ov.set_text(t('未找到匹配的记录'), t('换个关键词试试'))
            else:
                ov.set_text(t('暂无翻译历史'), t('翻译后会自动保存到这里'))
        ov.sync(count)

    def _refresh_count_status(self):
        n = self._history_list.count()
        if self._search_input.text().strip():
            self._status_label.setText(t('找到 {0} 条记录', n))
        else:
            self._status_label.setText(t('共 {0} 条记录', n))

    def _reload_current_view(self):
        kw = self._search_input.text().strip()
        if kw:
            self._search_history(kw)
        else:
            self._load_history()

    def _show_undo_toast(self, message: str, records: list):
        """删除/清空后的可撤销反馈（6s 内点「撤销」恢复）。"""
        try:
            from .toast import UndoToastWidget
        except ImportError:
            from src.ui.toast import UndoToastWidget

        def undo():
            self._history.restore_records(records)
            self._reload_current_view()

        UndoToastWidget.show_message(message, undo)

    def _on_list_context_menu(self, pos):
        item = self._history_list.itemAt(pos)
        if item is None:
            return
        self._history_list.setCurrentItem(item)
        theme = get_theme(self._theme_style)
        menu = QMenu(self)
        menu.setStyleSheet(get_menu_style(theme))
        act = menu.addAction(t('删除该条'))
        act.triggered.connect(self._delete_current_record)
        menu.exec(self._history_list.viewport().mapToGlobal(pos))

    def _delete_current_record(self):
        """删除选中记录：行淡出+高度塌陷，随后落库并给出可撤销 toast。"""
        if getattr(self, '_row_anim_busy', False):
            return
        row = self._history_list.currentRow()
        if row < 0:
            return
        item = self._history_list.item(row)
        rec = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if rec is None:
            return
        self._row_anim_busy = True
        theme = get_theme(self._theme_style)
        try:
            from .list_anim import fade_remove_row
        except ImportError:
            from src.ui.list_anim import fade_remove_row

        def after():
            self._row_anim_busy = False
            self._history.delete_record(rec.id)
            if self._current_item is not None and self._current_item.id == rec.id:
                self._current_item = None
                self._original_detail.clear()
                self._translated_detail.clear()
                self._meta_label.clear()
            self._refresh_count_status()
            self._sync_empty_state(self._history_list.count(),
                                   bool(self._search_input.text().strip()))
            self._show_undo_toast(t('已删除 {0} 条记录', 1), [rec])

        fade_remove_row(self._history_list, row, after,
                        text_color=theme['text_primary'])

    def _on_item_clicked(self, list_item: QListWidgetItem):
        """单击选中条目"""
        self._current_item = list_item.data(Qt.ItemDataRole.UserRole)
        if self._current_item:
            self._original_detail.setText(self._current_item.original_text)
            self._translated_detail.setText(self._current_item.translated_text)
            self._meta_label.setText(
                t('时间: {0}  |  语言: {1}  |  来源: {2}', self._current_item.timestamp, self._current_item.target_language, self._current_item.source)
            )

    def _on_item_double_clicked(self, list_item: QListWidgetItem):
        """双击选中条目 - 发送信号"""
        item = list_item.data(Qt.ItemDataRole.UserRole)
        if item:
            self.item_selected.emit(item.original_text, item.translated_text)

    def _copy_original(self):
        """复制原文"""
        if self._current_item:
            from PyQt6.QtWidgets import QApplication
            clipboard = QApplication.clipboard()
            clipboard.setText(self._current_item.original_text)
            self._status_label.setText(t('原文已复制到剪贴板'))
            flash_icon(self._copy_original_btn, make_check_icon(get_theme()['accent_color']))

    def _copy_translated(self):
        """复制译文"""
        if self._current_item:
            from PyQt6.QtWidgets import QApplication
            clipboard = QApplication.clipboard()
            clipboard.setText(self._current_item.translated_text)
            self._status_label.setText(t('译文已复制到剪贴板'))
            flash_icon(self._copy_btn, make_check_icon(get_theme()['accent_color']))

    def hideEvent(self, event: QHideEvent):
        """关闭/隐藏窗口时停止朗读（与翻译窗口共用 TTS）。"""
        self._stop_tts_playback()
        super().hideEvent(event)

    def _stop_tts_playback(self) -> None:
        try:
            get_tts().stop()
            self._tts_speak_orig_prep.end_prepare()
            self._tts_speak_trans_prep.end_prepare()
        except Exception:
            pass

    def _speak_original(self):
        """朗读原文"""
        if self._current_item:
            tts = get_tts()
            if tts.is_speaking() or self._tts_speak_orig_prep.is_preparing():
                tts.stop()
                self._tts_speak_orig_prep.end_prepare()
                self._tts_speak_trans_prep.end_prepare()
                return

            self._tts_speak_orig_prep.attach_to_tts_engine(tts)
            ok = tts.speak(self._current_item.original_text)
            if ok:
                self._tts_speak_orig_prep.start_prepare()
                self._status_label.setText(t('正在朗读原文...'))
            else:
                self._tts_speak_orig_prep.end_prepare()

    def _speak_translated(self):
        """朗读译文"""
        if self._current_item:
            tts = get_tts()
            if tts.is_speaking() or self._tts_speak_trans_prep.is_preparing():
                tts.stop()
                self._tts_speak_orig_prep.end_prepare()
                self._tts_speak_trans_prep.end_prepare()
                return

            self._tts_speak_trans_prep.attach_to_tts_engine(tts)
            ok = tts.speak(self._current_item.translated_text)
            if ok:
                self._tts_speak_trans_prep.start_prepare()
                self._status_label.setText(t('正在朗读译文...'))
            else:
                self._tts_speak_trans_prep.end_prepare()

    def _export_history(self):
        """导出历史记录为 JSON 文件"""
        import json
        from datetime import datetime

        items = self._history.get_history(limit=9999)
        if not items:
            self._status_label.setText(t('没有可导出的记录'))
            return

        # 默认保存到系统 Downloads 目录
        downloads_dir = Path.home() / "Downloads"
        if not downloads_dir.exists():
            downloads_dir = Path.home()

        default_name = str(downloads_dir / f"翻译历史_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")

        # 弹出文件保存对话框
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            t('导出翻译历史'),
            default_name,
            t('JSON 文件 (*.json);;所有文件 (*)')
        )

        if not file_path:
            return

        try:
            # 将所有历史记录转换为字典列表
            data = [item.to_dict() for item in items]

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            self._status_label.setText(t('已导出 {0} 条记录到 {1}', len(items), Path(file_path).name))
        except Exception as e:
            self._status_label.setText(t('导出失败: {0}', e))

    def _clear_history(self):
        """清空历史"""
        theme = get_theme(self._theme_style)

        # 使用无边框确认框
        dialog = QDialog()
        dialog.setObjectName("ConfirmDialog")
        dialog.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        dialog.setMinimumSize(320, 180)
        dialog.setModal(True)

        # 内容框架
        content_frame = QFrame(dialog)
        content_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {theme['bg_color']};
                border-radius: {_T.R_CARD}px;
                border: 1px solid {theme['border_color']};
            }}
        """)
        content_frame.setFixedSize(320, 180)

        # 布局
        layout = QVBoxLayout(content_frame)
        layout.setContentsMargins(20, 15, 20, 20)
        layout.setSpacing(12)

        # 标题栏
        title_bar = QFrame()
        title_bar.setFixedHeight(24)
        title_bar.setStyleSheet("QFrame { background-color: transparent; }")
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(0, 0, 0, 0)

        # 标题
        icon_label = QLabel("●")
        icon_label.setObjectName("confirmIconLabel")
        icon_label.setStyleSheet(
            "#confirmIconLabel { color: #ff9800; font-size: "
            + str(_T.TYPE_DISPLAY) + "px; }")
        icon_label.setFixedSize(24, 24)

        title_label = QLabel(t('确认清空'))
        title_label.setObjectName("confirmTitleLabel")
        title_label.setStyleSheet(
            f"#confirmTitleLabel {{ color: {theme['text_primary']}; font-size: {_T.TYPE_TITLE}px; font-weight: bold; }}")

        title_layout.addWidget(icon_label)
        title_layout.addWidget(title_label)
        title_layout.addStretch()

        # 关闭按钮
        close_btn = AnimatedButton("×")
        close_btn.setFixedSize(20, 20)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme['text_muted']};
                border: none;
                border-radius: {_T.R_WIN}px;
                font-size: {_T.TYPE_TITLE}px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme['close_hover']};
                color: #ffffff;
            }}
        """)
        close_btn.clicked.connect(dialog.reject)
        title_layout.addWidget(close_btn)

        layout.addWidget(title_bar)

        # 消息内容
        msg_label = QLabel(t('确定要清空所有翻译历史吗？\n此操作不可撤销。'))
        msg_label.setObjectName("confirmMsgLabel")
        msg_label.setStyleSheet(
            f"#confirmMsgLabel {{ color: {theme['text_secondary']}; font-size: {_T.TYPE_BODY}px; }}")
        msg_label.setWordWrap(True)
        msg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = AnimatedButton(t('取消'))
        cancel_btn.setFixedSize(80, 32)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['button_bg']};
                color: {theme['text_primary']};
                border: none;
                border-radius: {_T.R_SMALL}px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton:hover {{
                background-color: {theme['button_hover']};
            }}
        """)
        cancel_btn.clicked.connect(dialog.reject)

        ok_btn = AnimatedButton(t('确定'))
        ok_btn.setFixedSize(80, 32)
        ok_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #f44336;
                color: #ffffff;
                border: none;
                border-radius: {_T.R_SMALL}px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton:hover {{
                background-color: #d32f2f;
            }}
        """)
        ok_btn.clicked.connect(dialog.accept)

        btn_layout.addWidget(cancel_btn)
        btn_layout.addSpacing(10)
        btn_layout.addWidget(ok_btn)

        layout.addWidget(msg_label, 1)
        layout.addLayout(btn_layout)

        # 显示并居中
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            x = (screen_geo.width() - 320) // 2 + screen_geo.x()
            y = (screen_geo.height() - 180) // 2 + screen_geo.y()
            dialog.move(x, y)

        # 使用 exec() 等待用户确认
        if dialog.exec() == QDialog.DialogCode.Accepted:
            snapshot = list(self._history.get_history(
                limit=self._history.MAX_HISTORY_COUNT))
            n = len(snapshot)
            self._history.clear_history()
            self._load_history()
            self._current_item = None
            self._original_detail.clear()
            if n:
                self._show_undo_toast(t('已清空 {0} 条记录', n), snapshot)
        self._translated_detail.clear()
        self._meta_label.clear()

    def _title_bar_rect_in_window(self) -> QRect:
        """标题栏在窗口坐标系下的矩形（含 content_layout 上边距，勿用 pos.y()<=28）。"""
        top_left = self._title_bar.mapTo(self, QPoint(0, 0))
        return QRect(top_left, self._title_bar.size())

    def _is_over_title_bar_buttons(self, pos: QPoint) -> bool:
        """判断鼠标是否在标题栏按钮区域内（包括按钮之间的间距）"""
        if not self._title_bar_rect_in_window().contains(pos):
            return False

        # history_window 的按钮区域包括：导出按钮、清空按钮、最小化、最大化、关闭按钮
        # 导出和清空按钮在左侧，三个窗口控制按钮在右侧
        # 窗口控制按钮大小 20x20，右侧有三个按钮
        button_width = 20
        total_buttons_width = button_width * 3 + 8  # 三个按钮，额外8px间距余量

        # 标题栏右边距
        right_margin = 8

        # 右侧按钮区域的左边界
        window_width = self.width()
        buttons_left = window_width - right_margin - total_buttons_width

        # 左侧的导出+清空按钮区域（大约 80px 左右）
        left_button_width = 80
        left_margin = 8
        left_button_right = left_margin + left_button_width + 8  # 额外8px余量

        # 检查鼠标是否在按钮区域内（左侧导出/清空按钮或右侧三个控制按钮）
        return pos.x() >= buttons_left or (pos.x() <= left_button_right)

    def _get_resize_edge(self, pos: QPoint) -> Optional[str]:
        """判断鼠标位置对应的调整边缘（优化灵敏度）"""
        # 边缘检测区域 - 覆盖整个边框和边框附近的区域
        edge_margin = 15  # 边缘检测区域宽度

        w, h = self.width(), self.height()
        x, y = pos.x(), pos.y()

        # 分别检测四个方向的边缘，不使用 elif 以支持组合
        on_left = x <= edge_margin
        on_right = x >= w - edge_margin
        on_top = y <= edge_margin
        on_bottom = y >= h - edge_margin

        # 组合边缘检测结果
        edge = None
        
        if on_top and on_left:
            edge = 'top-left'
        elif on_top and on_right:
            edge = 'top-right'
        elif on_bottom and on_left:
            edge = 'bottom-left'
        elif on_bottom and on_right:
            edge = 'bottom-right'
        elif on_top:
            edge = 'top'
        elif on_bottom:
            edge = 'bottom'
        elif on_left:
            edge = 'left'
        elif on_right:
            edge = 'right'

        return edge

    def _update_cursor_for_edge(self, edge: Optional[str]):
        """根据边缘更新鼠标光标"""
        cursor_shape = Qt.CursorShape.ArrowCursor
        if edge == 'top-left' or edge == 'bottom-right':
            cursor_shape = Qt.CursorShape.SizeFDiagCursor
        elif edge == 'top-right' or edge == 'bottom-left':
            cursor_shape = Qt.CursorShape.SizeBDiagCursor
        elif edge == 'left' or edge == 'right':
            cursor_shape = Qt.CursorShape.SizeHorCursor
        elif edge == 'top' or edge == 'bottom':
            cursor_shape = Qt.CursorShape.SizeVerCursor

        self.setCursor(QCursor(cursor_shape))

    def _on_minimize(self):
        """最小化窗口"""
        self.showMinimized()

    def _on_maximize(self):
        """最大化/还原窗口"""
        if self._is_maximized:
            # 还原
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)
            self._is_maximized = False
            self._maximize_btn.setText("□")
        else:
            # 最大化
            self._normal_geometry = self.geometry()
            from PyQt6.QtWidgets import QApplication
            screen = QApplication.primaryScreen()
            if screen:
                self.setGeometry(screen.availableGeometry())
            self._is_maximized = True
            self._maximize_btn.setText("❐")

    def show_window(self):
        """显示窗口"""
        # 检查并更新主题
        self.update_theme()

        # 重置窗口大小为预设值
        self.resize(700, 600)

        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            x = (screen_geo.width() - self.width()) // 2 + screen_geo.x()
            y = (screen_geo.height() - self.height()) // 2 + screen_geo.y()
            self.move(x, y)

        self._load_history()  # 刷新历史
        self.show()
        # 唤醒时刻短暂置前一次
        try:
            from ..utils.window_front import bring_to_front_once
        except ImportError:
            from src.utils.window_front import bring_to_front_once
        bring_to_front_once(self)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        """鼠标双击事件 - 双击标题栏切换最大化状态"""
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._title_bar_rect_in_window().contains(pos) and not self._is_over_title_bar_buttons(pos):
                self._on_maximize()
                return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        """鼠标按下事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()

            # 优先检测边缘调整区域（让调整大小优先于拖动）
            edge = self._get_resize_edge(pos)
            if edge:
                self._is_resizing = True
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geometry = self.geometry()
            else:
                # 不是边缘区域，检测标题栏拖动
                if self._title_bar_rect_in_window().contains(pos) and not self._is_over_title_bar_buttons(pos):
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
        elif self._is_resizing and self._resize_start_pos:
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            geo = self._resize_start_geometry

            new_x, new_y, new_w, new_h = geo.x(), geo.y(), geo.width(), geo.height()

            edge = self._resize_edge
            if 'left' in edge:
                new_w = geo.width() - delta.x()
                new_x = geo.x() + delta.x()
            if 'right' in edge:
                new_w = geo.width() + delta.x()
            if 'top' in edge:
                new_h = geo.height() - delta.y()
                new_y = geo.y() + delta.y()
            if 'bottom' in edge:
                new_h = geo.height() + delta.y()

            new_w = max(self.minimumWidth(), new_w)
            new_h = max(self.minimumHeight(), new_h)

            if 'left' in edge:
                new_x = geo.x() + geo.width() - new_w
            if 'top' in edge:
                new_y = geo.y() + geo.height() - new_h

            self.setGeometry(new_x, new_y, new_w, new_h)
        else:
            # 智能光标控制
            # 1. 首先检查边框调整区域
            edge = self._get_resize_edge(pos)
            if edge:
                self._update_cursor_for_edge(edge)
            # 2. 其他区域显示默认箭头光标
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        """鼠标释放事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            self._drag_start_pos = None
            self._is_resizing = False
            self._resize_edge = None
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        """鼠标离开事件"""
        # 鼠标离开窗口时恢复默认光标
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().leaveEvent(event)

    def eventFilter(self, obj, event):
        """事件过滤器 - 处理子控件的鼠标事件以更新光标"""
        if event.type() == event.Type.MouseMove:
            # 获取鼠标在主窗口中的位置
            pos = self.mapFromGlobal(obj.mapToGlobal(event.position().toPoint()))
            
            # 更新光标样式
            edge = self._get_resize_edge(pos)
            if edge:
                self._update_cursor_for_edge(edge)
                # 同时设置子控件的光标
                obj.setCursor(QCursor(self._get_cursor_shape_for_edge(edge)))
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                obj.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        
        elif event.type() == event.Type.Leave:
            # 子控件鼠标离开时恢复默认光标
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            obj.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        
        return super().eventFilter(obj, event)

    def _get_cursor_shape_for_edge(self, edge: Optional[str]) -> Qt.CursorShape:
        """根据边缘获取光标形状"""
        if edge == 'top-left' or edge == 'bottom-right':
            return Qt.CursorShape.SizeFDiagCursor
        elif edge == 'top-right' or edge == 'bottom-left':
            return Qt.CursorShape.SizeBDiagCursor
        elif edge == 'left' or edge == 'right':
            return Qt.CursorShape.SizeHorCursor
        elif edge == 'top' or edge == 'bottom':
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor


# 全局历史窗口实例
_history_window_instance: Optional[HistoryWindow] = None


def get_history_window() -> HistoryWindow:
    """获取全局历史窗口实例"""
    global _history_window_instance
    if _history_window_instance is None:
        _history_window_instance = HistoryWindow()
    return _history_window_instance