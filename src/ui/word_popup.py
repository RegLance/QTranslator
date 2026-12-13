"""单词查询浮动弹窗模块 — 选中英文单词时显示发音、释义与收藏入口。"""
from __future__ import annotations
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T

try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton
try:
    from ..utils.i18n import t
except ImportError:
    from src.utils.i18n import t


import os
import re
import sys
import time as _time
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QGraphicsDropShadowEffect, QApplication,
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPoint, QObject, QPointF, QTimer, QEvent
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QBrush, QPixmap, QPolygonF, QIcon
import math

try:
    from ..core.phonetic import lookup_dual_ipa
    from ..core.translator import get_translator
    from ..utils.vocabulary import get_vocabulary
    from ..utils.theme import get_theme
    from ..utils.tts import get_tts
    from ..utils.tts_speak_indicator import TtsSpeakPrepareIndicator
    from ..config import get_config
except ImportError:
    from src.core.phonetic import lookup_dual_ipa
    from src.core.translator import get_translator
    from src.utils.vocabulary import get_vocabulary
    from src.utils.theme import get_theme
    from src.utils.tts import get_tts
    from src.utils.tts_speak_indicator import TtsSpeakPrepareIndicator
    from src.config import get_config

# 英文单词判定正则
_WORD_RE = re.compile(r"^[a-zA-Z]+(?:[''][a-zA-Z]+)?$")


def is_english_word(text: str) -> bool:
    """检查文本是否是一个英文单词（不含空格、纯字母，允许缩写如 don't）。"""
    return bool(_WORD_RE.match(text.strip()))


class _DictLookupWorker(QThread):
    """后台词典查询线程（使用翻译 API 以词典模式查询）。"""

    result_ready = pyqtSignal(str, int)  # 释义文本, 代数
    lookup_error = pyqtSignal(str, int)  # 错误信息, 代数

    def __init__(self, word: str, generation: int):
        super().__init__()
        self._word = word
        self._generation = generation
        self._cancelled = False

    def cancel(self):
        """标记为已取消（不强行 terminate，让线程自己结束）。"""
        self._cancelled = True

    def run(self):
        try:
            translator = get_translator()
            if self._cancelled:
                return
            result = translator.translate_sync(
                self._word, target_language="中文", auto_detect=True
            )
            if self._cancelled:
                return

            if result and result.translated_text:
                text = result.translated_text.strip()
                if text and text != self._word:
                    lines = [l.strip() for l in text.split('\n') if l.strip()]

                    # 按段落解析：释义 / 形态变化 / 速记
                    definition_lines = []
                    forms_line = ""
                    mnemonic_lines = []
                    section = "def"  # def / forms / mnemonic

                    for line in lines:
                        if line.startswith('例句') or line.startswith('词源'):
                            continue
                        if line.startswith('形态变化'):
                            section = "forms"
                            forms_line = line[len('形态变化'):].strip().lstrip('：:').strip()
                            continue
                        if line.startswith('速记'):
                            section = "mnemonic"
                            mnemonic_line = line[len('速记'):].strip().lstrip('：:').strip()
                            if mnemonic_line:
                                mnemonic_lines.append(mnemonic_line)
                            continue

                        if section == "def":
                            if line.startswith('[') or any(
                                line.startswith(f'{pos}.') or line.startswith(f'{pos} ')
                                for pos in ['n', 'v', 'adj', 'adv', 'prep', 'conj', 'pron',
                                            'int', 'interj', 'det', 'art', 'num', 'aux']
                            ):
                                definition_lines.append(line)
                        elif section == "forms":
                            if line.strip() and ':' in line:
                                forms_line = line.strip()
                        elif section == "mnemonic":
                            mnemonic_lines.append(line)

                    if self._cancelled:
                        return

                    definition = '\n'.join(definition_lines) if definition_lines else ""
                    if not definition:
                        short = '\n'.join(lines[:4]) if len(lines) > 4 else '\n'.join(lines)
                        definition = short

                    # 用 ||| 分隔三个部分传给 UI
                    parts = [definition, forms_line, '\n'.join(mnemonic_lines).strip()]
                    self.result_ready.emit('|||'.join(parts), self._generation)
                else:
                    self.lookup_error.emit(t('未查到释义'), self._generation)
            else:
                self.lookup_error.emit(t('未查到释义'), self._generation)
        except Exception as e:
            if not self._cancelled:
                self.lookup_error.emit(str(e), self._generation)


class WordPopup(QFrame):
    """单词查询浮动弹窗 — 无边框、圆角、带阴影，点外部自动消失。

    使用方式：
        popup = WordPopup(parent_window)
        popup.show_at(word, global_pos, text_edit_widget)
    """

    _MIN_WIDTH = 220
    _MAX_WIDTH = 360

    # 收藏状态变更信号（供外部窗口同步按钮状态）
    collection_changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("WordPopup")

        self._theme_style = get_config().get('theme.popup_style', 'dark')
        self._theme = get_theme(self._theme_style)

        self._word: str = ""
        self._definition: str = ""
        self._phonetic: str = ""
        self._is_collected: bool = False

        # 用于点击外部检测
        self._text_edit_widget: Optional[QWidget] = None

        # 词典查询工作线程
        self._lookup_worker: Optional[_DictLookupWorker] = None

        # 查询代数：每次发起新查询时递增，回调用它忽略过期结果
        self._lookup_generation: int = 0

        # show_at 后的宽限期（秒级时间戳）：宽限期内不响应外部点击关闭
        # 防止用户划词选中新单词时的点击操作误关弹窗
        self._grace_until: float = 0.0

        # 本次弹窗的定位锚点（鼠标位置）：释义返回后尺寸变化时按原锚点重排，
        # 避免以窗口当前位置为锚点导致逐次偏移
        self._anchor_pos: QPoint = QPoint(0, 0)

        # 最近一次关闭时刻与关闭时的单词：
        # 用于过滤关闭后立刻到达的陈旧选区回声事件
        self._hide_time: float = 0.0
        self._hidden_word: str = ""

        self._setup_ui()
        self._apply_theme()

        # 朗读准备指示器（延迟初始化，因为 _speak_btn 在 _setup_ui 中创建）
        self._tts_speak_prep = TtsSpeakPrepareIndicator(
            self,
            self._speak_btn,
            lambda: get_theme(get_config().get('theme.popup_style', 'dark')),
            self._create_speak_icon,
        )

        # 跟随全局主题变更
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

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------

    def _setup_ui(self):
        """构建弹窗 UI 结构。"""
        # 不抢键盘焦点：与划词工具栏一致，用 WindowDoesNotAcceptFocus +
        # WA_ShowWithoutActivating + NoFocus。否则选中单词后弹窗会抢走焦点，
        # 用户本想按 Delete 删除 / Ctrl+C 复制，按键却落到弹窗上而失效。
        # 关闭仍由全局鼠标钩子（点击卡片外）与 Qt 应用级过滤器兜底，无需依赖焦点。
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MouseTracking)
        # 不接收键盘焦点：卡片内只有按钮（鼠标）与可选中的标签（鼠标）
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # 阴影（统一 elevation 代币，颜色走主题）
        _T.apply_shadow(self, _T.get_theme(), 'high')

        # ---- 外框 ----
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._content = QFrame()
        self._content.setObjectName("wordPopupContent")
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(14, 12, 14, 10)
        content_layout.setSpacing(6)

        # === 第一行：单词 + 收藏星标 ===
        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self._word_label = QLabel()
        self._word_label.setObjectName("wordLabel")
        self._word_label.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self._word_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        font = QFont()
        font.setFamilies(["Microsoft YaHei", "Segoe UI", "sans-serif"])
        font.setPointSize(16)
        font.setBold(True)
        self._word_label.setFont(font)
        header_row.addWidget(self._word_label, 1)

        self._collect_btn = AnimatedButton()
        self._collect_btn.setObjectName("popupCollectBtn")
        self._collect_btn.setFixedSize(30, 30)
        self._collect_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._collect_btn.setToolTip(t('收藏到单词本'))
        self._collect_btn.clicked.connect(self._on_collect)
        header_row.addWidget(self._collect_btn)

        # 朗读按钮
        self._speak_btn = AnimatedButton()
        self._speak_btn.setObjectName("popupSpeakBtn")
        self._speak_btn.setFixedSize(30, 30)
        self._speak_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._speak_btn.setToolTip(t('朗读发音'))
        self._speak_btn.setIcon(self._create_speak_icon())
        self._speak_btn.clicked.connect(self._on_speak)
        header_row.addWidget(self._speak_btn)

        content_layout.addLayout(header_row)

        # === 发音行 ===
        self._phonetic_label = QLabel()
        self._phonetic_label.setObjectName("phoneticLabel")
        phon_font = QFont()
        phon_font.setFamilies(["Microsoft YaHei", "Segoe UI", "sans-serif"])
        phon_font.setPointSize(12)
        self._phonetic_label.setFont(phon_font)
        self._phonetic_label.setWordWrap(True)  # 多音标并列较长时换行而非截断
        self._phonetic_label.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self._phonetic_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        content_layout.addWidget(self._phonetic_label)

        # === 分割线 ===
        self._separator = QFrame()
        self._separator.setObjectName("popupSeparator")
        self._separator.setFixedHeight(1)
        self._separator.setFrameShape(QFrame.Shape.HLine)
        content_layout.addWidget(self._separator)

        # === 释义区域 ===
        self._definition_label = QLabel()
        self._definition_label.setObjectName("definitionLabel")
        self._definition_label.setWordWrap(True)
        self._definition_label.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self._definition_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._definition_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        def_font = QFont()
        def_font.setFamilies(["Microsoft YaHei", "Noto Sans CJK SC", "sans-serif"])
        def_font.setPointSize(12)
        self._definition_label.setFont(def_font)
        content_layout.addWidget(self._definition_label)

        # === 形态变化 ===
        self._forms_label = QLabel()
        self._forms_label.setObjectName("formsLabel")
        self._forms_label.setWordWrap(True)
        self._forms_label.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self._forms_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        forms_font = QFont()
        forms_font.setFamilies(["Microsoft YaHei", "Noto Sans CJK SC", "sans-serif"])
        forms_font.setPointSize(11)
        self._forms_label.setFont(forms_font)
        content_layout.addWidget(self._forms_label)
        self._forms_label.hide()

        # === 速记法则 ===
        self._mnemonic_label = QLabel()
        self._mnemonic_label.setObjectName("mnemonicLabel")
        self._mnemonic_label.setWordWrap(True)
        self._mnemonic_label.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self._mnemonic_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        mnem_font = QFont()
        mnem_font.setFamilies(["Microsoft YaHei", "Noto Sans CJK SC", "sans-serif"])
        mnem_font.setPointSize(11)
        self._mnemonic_label.setFont(mnem_font)
        content_layout.addWidget(self._mnemonic_label)
        self._mnemonic_label.hide()

        # === 加载提示（查询中显示） ===
        self._loading_label = QLabel(t('查询中…'))
        self._loading_label.setObjectName("loadingLabel")
        self._loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        load_font = QFont()
        load_font.setFamilies(["Microsoft YaHei", "sans-serif"])
        load_font.setPointSize(11)
        self._loading_label.setFont(load_font)
        content_layout.addWidget(self._loading_label)
        self._loading_label.hide()

        # 查询中的「呼吸点」动画：label 显示时启动、隐藏时停止，
        # 不需要改动任何 show()/hide() 调用点
        self._loading_phase = 0
        self._loading_timer = QTimer(self)
        self._loading_timer.setInterval(320)
        self._loading_timer.timeout.connect(self._tick_loading)
        self._loading_label.installEventFilter(self)

        layout.addWidget(self._content)

    def _create_star_icon(self, filled: bool) -> QIcon:
        """绘制收藏星标图标。"""
        sz = 24
        pixmap = QPixmap(sz, sz)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        accent = QColor(self._theme.get("accent_color", "#4a9eff"))
        muted = QColor(self._theme.get("text_muted", "#888888"))

        cx, cy = sz / 2.0, sz / 2.0
        r = 7.0
        points = []
        for i in range(10):
            ang = math.pi / 2 + i * math.pi / 5
            rr = r if i % 2 == 0 else r * 0.42
            points.append(QPointF(cx + rr * math.cos(ang), cy - rr * math.sin(ang)))
        poly = QPolygonF(points)

        pen_join = Qt.PenJoinStyle.RoundJoin
        if filled:
            painter.setBrush(accent)
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, pen_join))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(muted, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, pen_join))

        painter.drawPolygon(poly)
        painter.end()

        icon = QIcon(pixmap)
        for mode in (QIcon.Mode.Disabled, QIcon.Mode.Active, QIcon.Mode.Selected):
            icon.addPixmap(pixmap, mode, QIcon.State.Off)
        return icon

    def _create_speak_icon(self, theme: Optional[dict] = None) -> QIcon:
        """创建朗读图标（播放三角形）。

        Args:
            theme: 主题字典，为 None 时使用当前弹窗主题。
        """
        t = theme if theme is not None else self._theme
        pixmap = QPixmap(20, 20)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icon_color = QColor(t.get('text_muted', '#888888'))
        painter.setBrush(icon_color)
        painter.setPen(Qt.PenStyle.NoPen)
        triangle = [
            QPointF(6, 4),
            QPointF(6, 16),
            QPointF(17, 10),
        ]
        painter.drawPolygon(*triangle)
        painter.end()
        icon = QIcon(pixmap)
        for mode in (QIcon.Mode.Disabled, QIcon.Mode.Active, QIcon.Mode.Selected):
            icon.addPixmap(pixmap, mode, QIcon.State.Off)
        return icon

    def _on_speak(self):
        """朗读当前单词。"""
        if not self._word:
            return
        tts = get_tts()
        if tts.is_speaking() or self._tts_speak_prep.is_preparing():
            tts.stop()
            self._tts_speak_prep.end_prepare()
            return
        self._tts_speak_prep.attach_to_tts_engine(tts)
        ok = tts.speak(self._word, lang_hint="英文")
        if ok:
            self._tts_speak_prep.start_prepare()
        else:
            self._tts_speak_prep.end_prepare()

    def retranslate_ui(self):
        """语言切换：重设单词卡片按钮提示（内容为用户查询数据，不重译）。"""
        if not hasattr(self, '_collect_btn'):
            return
        self._collect_btn.setToolTip(t('收藏到单词本'))
        self._speak_btn.setToolTip(t('朗读发音'))


    def update_theme(self):
        """响应全局主题变更。"""
        self._theme_style = get_config().get('theme.popup_style', 'dark')
        self._theme = get_theme(self._theme_style)
        self._apply_theme()
        self._tts_speak_prep.sync_theme_icons()

    # ------------------------------------------------------------------
    # 主题
    # ------------------------------------------------------------------

    def _apply_theme(self):
        try:
            from .anim_clock import crossfade_repaint
        except ImportError:
            from src.ui.anim_clock import crossfade_repaint
        crossfade_repaint(self, self._apply_theme_impl)

    def _apply_theme_impl(self):
        """应用主题样式。"""
        t = self._theme

        self._content.setStyleSheet(f"""
            QFrame#wordPopupContent {{
                background-color: {t['bg_color']};
                border-radius: {_T.R_WIN}px;
                border: 1px solid {t['border_color']};
            }}

            QLabel#wordLabel {{
                color: {t['text_primary']};
                background: transparent;
            }}

            QLabel#phoneticLabel {{
                color: {t.get('accent_color', '#4a9eff')};
                background: transparent;
            }}

            QFrame#popupSeparator {{
                background-color: {t['border_color']};
                border: none;
            }}

            QLabel#definitionLabel {{
                color: {t['text_secondary']};
                background: transparent;
            }}

            QLabel#formsLabel {{
                color: {t['text_secondary']};
                background: transparent;
            }}

            QLabel#mnemonicLabel {{
                color: {t.get('success_color', '#4caf50')};
                background: transparent;
            }}

            QLabel#loadingLabel {{
                color: {t['text_muted']};
                background: transparent;
            }}

            QPushButton#popupCollectBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.pill(30)}px;
            }}
            QPushButton#popupCollectBtn:hover {{
                background-color: {t['button_hover']};
            }}

            QPushButton#popupSpeakBtn {{
                background-color: transparent;
                border: none;
                border-radius: {_T.pill(30)}px;
            }}
            QPushButton#popupSpeakBtn:hover {{
                background-color: {t['button_hover']};
            }}
        """)

        self._collect_btn.setIcon(self._create_star_icon(self._is_collected))
        self._speak_btn.setIcon(self._create_speak_icon())

    # ------------------------------------------------------------------
    # 公开方法
    # ------------------------------------------------------------------

    def show_at(self, word: str, global_pos: QPoint, text_edit: QWidget):
        """在指定位置显示单词弹窗。每次调用立即刷新为最新单词。"""
        _diag_log(f"show_at enter word={word!r} pos={global_pos}")

        new_word = word.strip()
        if new_word == self._word and self.isVisible():
            return

        # 过滤陈旧选区事件：卡片刚被关闭（如双击新词的第一击关闭了卡片），
        # 随后立刻到达的「关闭时的单词」是 selection-hook 回报的旧选区回声：
        # - 卡片未显示时到达 → 避免以旧词「复活」
        # - 卡片已显示新词时延迟到达 → 避免把新词翻回旧词
        # 真正的新词事件（不同的词）不受影响，立即显示并抛弃旧查询
        if new_word == self._hidden_word \
                and _time.time() - self._hide_time < 1.5:
            return

        # === 第 1 步：立即停止旧的一切 ===
        self._cancel_lookup()

        # === 第 2 步：原子更新全部 UI 状态 ===
        self._word = new_word
        self._text_edit_widget = text_edit
        self._word_label.setText(self._word)

        phonetic = lookup_dual_ipa(self._word)
        self._phonetic = phonetic or ""
        if self._phonetic:
            self._phonetic_label.setText(self._phonetic)
            self._phonetic_label.show()
        else:
            self._phonetic_label.hide()

        voc = get_vocabulary()
        self._is_collected = voc.is_collected(self._word)
        self._collect_btn.setIcon(self._create_star_icon(self._is_collected))

        self._definition_label.setText("")
        self._forms_label.hide()
        self._mnemonic_label.hide()
        self._loading_label.show()

        # === 第 3 步：主题 & 尺寸 & 定位 ===
        self._apply_theme()
        self._resize_to_content()
        self._anchor_pos = QPoint(global_pos)
        self._position_popup(global_pos)

        # === 第 4 步：显示并立即绘制 ===
        # 重新启用阴影 effect（hide_popup 时已禁用，避免旧外观缓存残留）
        _eff2 = self.graphicsEffect()
        if _eff2 is not None and not _eff2.isEnabled():
            _eff2.setEnabled(True)
        self.setWindowOpacity(0.95)
        _fresh_show = not self.isVisible()
        if _fresh_show:
            self.show()
        # Windows layered 窗口（WA_TranslucentBackground）hide→show 后
        # 可能呈现旧 backing store，setText/repaint 均不刷新；
        # 而几何变化可强制全量重绘（释义返回时 adjustSize+move 能刷新
        # 内容即为证明）。这里主动做 +1px/-1px 尺寸抖动强制刷新。
        _h = self.height()
        self.resize(self.width(), _h + 1)
        self.resize(self.width(), _h)
        self.repaint()
        # 下一帧再补一次重绘兜底（layered 窗口合成异步）
        QTimer.singleShot(0, self.repaint)
        # 弹出时刻短暂置前一次，但不抢焦点（不激活窗口，源应用键盘输入不受影响）
        try:
            from ..utils.window_front import raise_without_activating
        except ImportError:
            from src.utils.window_front import raise_without_activating
        raise_without_activating(self)
        if _fresh_show:
            # 首次弹出才做入场动画；查询中切换单词不重复淡入（避免闪烁）
            self._play_entrance()
        _diag_log("show_at installing hooks")
        _install_global_mouse_hook()
        _install_global_keyboard_hook()

        # 开启 500ms 宽限期：其间不响应外部点击关闭
        # 防止用户划词选中新单词时，第一步（点击文本框）误关弹窗
        self._grace_until = _time.time() + 0.5

        # === 第 5 步：后台查询释义（UI 已显示新单词和「查询中…」） ===
        self._start_lookup()

    # ------------------------------------------------------------------
    # 入场动画 / 查询中动画
    # ------------------------------------------------------------------

    _ENTRANCE_MS = 150      # 入场时长
    _ENTRANCE_RISE = 8      # 入场上移距离（px）
    _FINAL_OPACITY = 0.95   # 卡片常态透明度（与历史行为一致）

    def _play_entrance(self):
        """淡入 + 轻微上移入场（顶层窗口走 windowOpacity，分数 DPI 安全）。"""
        self._stop_entrance()
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        final = QPoint(self.pos())
        rise = self._ENTRANCE_RISE
        self.move(final.x(), final.y() + rise)
        self.setWindowOpacity(0.0)

        def apply(p):
            p = max(0.0, min(1.0, float(p)))
            self.setWindowOpacity(self._FINAL_OPACITY * p)
            self.move(final.x(), final.y() + int(round(rise * (1.0 - p))))

        def done():
            self.setWindowOpacity(self._FINAL_OPACITY)
            self.move(final)
            self._entrance_driver = None

        self._entrance_driver = animate_float(
            self, 0.0, 1.0, self._ENTRANCE_MS, apply, on_finished=done)

    def _stop_entrance(self):
        """中断入场动画并落到终态（释义返回重定位/隐藏时调用）。"""
        drv = getattr(self, '_entrance_driver', None)
        if drv is not None:
            try:
                from .anim_clock import stop_driver
            except ImportError:
                from src.ui.anim_clock import stop_driver
            stop_driver(drv)
            self._entrance_driver = None
            self.setWindowOpacity(self._FINAL_OPACITY)

    def eventFilter(self, obj, event):
        if obj is getattr(self, '_loading_label', None):
            if event.type() == QEvent.Type.Show:
                self._loading_phase = 0
                self._tick_loading()
                self._loading_timer.start()
            elif event.type() == QEvent.Type.Hide:
                self._loading_timer.stop()
                self._loading_label.setText(t('查询中…'))
        return super().eventFilter(obj, event)

    def _tick_loading(self):
        """查询中提示的循环点（… → . → .. → …），给出「仍在工作」的可见信号。"""
        self._loading_phase = (self._loading_phase + 1) % 3
        dots = '.' * (self._loading_phase + 1)
        base = t('查询中…').rstrip('….')
        self._loading_label.setText(base + dots)

    def _resize_to_content(self):
        """按内容重算窗口宽度并调整尺寸。

        加载态 sizeHint 可能低估 header 行宽度导致长单词截断，
        这里用字体度量显式计算单词文本宽度作为下限兜底
        （两个按钮 60 + 间距 16 + 内容边距 28 = 104px，另加 12px
        安全余量）。
        """
        need_w = 0
        if self._word:
            try:
                need_w = (self._word_label.fontMetrics()
                          .horizontalAdvance(self._word) + 116)
            except Exception:
                need_w = 0
        self.adjustSize()
        w = min(self._MAX_WIDTH,
                max(self._MIN_WIDTH, self.sizeHint().width(), need_w))
        self.setFixedWidth(w)
        self.adjustSize()

    def _cancel_lookup(self):
        """取消进行中的词典查询（世代递增，旧回调自动丢弃）。"""
        if self._lookup_worker is not None:
            old = self._lookup_worker
            self._lookup_worker = None
            try:
                old.result_ready.disconnect()
                old.lookup_error.disconnect()
            except (TypeError, RuntimeError):
                pass
            old.cancel()
        self._lookup_generation += 1  # 所有旧信号携带的代数都不再匹配

    def _position_popup(self, anchor_pos: QPoint):
        """根据锚点位置计算弹窗显示位置，确保不超出屏幕边界。"""
        # 重定位前结束入场动画，避免动画把窗口拉回旧锚点
        self._stop_entrance()
        screen = QApplication.screenAt(anchor_pos)
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            self.move(anchor_pos)
            return

        screen_geo = screen.availableGeometry()
        popup_w = self.width()
        popup_h = self.height()

        # 默认放在锚点（鼠标）右下角
        x = anchor_pos.x() + 8  # 右侧 8px 间距
        y = anchor_pos.y() + 8  # 下方 8px 间距

        # 水平边界检查
        if x + popup_w > screen_geo.right():
            x = screen_geo.right() - popup_w - 4
        if x < screen_geo.left():
            x = screen_geo.left() + 4

        # 垂直边界检查：如果下方放不下，放到上方
        if y + popup_h > screen_geo.bottom():
            y = anchor_pos.y() - popup_h - 8
        if y < screen_geo.top():
            y = screen_geo.top() + 4

        self.move(x, y)

    # ------------------------------------------------------------------
    # 词典查询
    # ------------------------------------------------------------------

    def _start_lookup(self):
        """启动后台词典查询（新 worker 携带当前代数）。"""
        gen = self._lookup_generation
        self._lookup_worker = _DictLookupWorker(self._word, gen)
        self._lookup_worker.result_ready.connect(self._on_definition_ready)
        self._lookup_worker.lookup_error.connect(self._on_lookup_error)
        self._lookup_worker.start()

    def _on_definition_ready(self, text: str, generation: int):
        """词典查询成功（generation 由 worker 信号携带，用于忽略过期结果）。"""
        if generation != self._lookup_generation:
            return

        # 解析三部分：释义 ||| 形态变化 ||| 速记
        parts = text.split('|||')
        definition = parts[0].strip() if len(parts) > 0 else ""
        forms = parts[1].strip() if len(parts) > 1 else ""
        mnemonic = parts[2].strip() if len(parts) > 2 else ""

        self._definition = definition
        self._loading_label.hide()
        self._definition_label.setText(self._definition)

        if forms:
            self._forms_label.setText(f"📝 {forms}")
            self._forms_label.show()
        else:
            self._forms_label.hide()

        if mnemonic:
            self._mnemonic_label.setText(f"💡 {mnemonic}")
            self._mnemonic_label.show()
        else:
            self._mnemonic_label.hide()

        self._resize_to_content()
        if self.isVisible():
            self._position_popup(self._anchor_pos)

    def _on_lookup_error(self, error_msg: str, generation: int):
        """词典查询失败（generation 由 worker 信号携带，用于忽略过期结果）。"""
        if generation != self._lookup_generation:
            return
        self._loading_label.hide()
        self._definition_label.setText(t('(查询失败: {0})', error_msg))
        self._resize_to_content()

    # ------------------------------------------------------------------
    # 收藏操作
    # ------------------------------------------------------------------

    def _on_collect(self):
        """收藏 / 取消收藏当前单词。"""
        if not self._word:
            return
        voc = get_vocabulary()
        try:
            if voc.is_collected(self._word):
                voc.remove_item(self._word)
                self._is_collected = False
            else:
                voc.put_item(self._word, self._definition)
                self._is_collected = True
            self._collect_btn.setIcon(self._create_star_icon(self._is_collected))
            try:
                self._collect_btn.pulse()
            except Exception:
                pass
            self.collection_changed.emit()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 点击外部自动关闭（多层兜底策略）
    # ------------------------------------------------------------------

    def mousePressEvent(self, event):
        """弹窗内部点击不关闭。"""
        super().mousePressEvent(event)

    def changeEvent(self, event):
        """窗口失活（焦点转移到其他窗口）→ 关闭弹窗。"""
        if event.type() == event.Type.ActivationChange:
            if not self.isActiveWindow():
                # 延迟一小段时间，让弹窗内按钮的 click 信号先触发
                QTimer.singleShot(100, self._check_and_hide)
        super().changeEvent(event)

    def _check_and_hide(self):
        """确认窗口仍不活跃则关闭。"""
        if self.isVisible() and not self.isActiveWindow():
            self.hide_popup()

    @staticmethod
    def install_global_click_filter(popup_ref: list):
        """安装多层「点击外部关闭」监听。

        层级说明：
        1. QApplication 事件过滤器 — 捕获 Qt 内部的鼠标点击
        2. Windows 原生消息钩子 — 捕获 Qt 感知不到的点击（标题栏、桌面等）
        """
        # ---- Layer 1: Qt 应用级事件过滤器 ----
        class _PopupClickFilter(QObject):
            def eventFilter(self, obj, event):
                popup = popup_ref[0] if popup_ref else None
                if popup is None:
                    return False
                try:
                    if not popup.isVisible():
                        return False
                except RuntimeError:
                    # C++ 对象已被删除
                    popup_ref[0] = None
                    return False

                if event.type() in (event.Type.MouseButtonPress, event.Type.MouseButtonRelease):
                    try:
                        # 宽限期内不响应外部点击（show_at 刚更新过弹窗）
                        if _time.time() < popup._grace_until:
                            return False

                        try:
                            click_pos = event.globalPosition().toPoint()
                        except AttributeError:
                            click_pos = event.globalPos()

                        # 弹窗内部 → 不关闭（允许点击收藏按钮等）
                        # globalPosition() 为逻辑坐标，必须配逻辑矩形
                        _rect = _popup_screen_rect(popup, native=False)
                        if _rect.contains(click_pos):
                            return False

                        # 弹窗外部任意位置 → 关闭
                        popup.hide_popup()
                        return False
                    except RuntimeError:
                        popup_ref[0] = None
                        return False

                return False

        app = QApplication.instance()
        if app is None:
            return

        if hasattr(app, '_word_popup_filter'):
            app.removeEventFilter(app._word_popup_filter)
        f = _PopupClickFilter()
        app.installEventFilter(f)
        app._word_popup_filter = f

    def hide_if_from(self, text_edit: Optional[QWidget]):
        """仅当弹窗由指定文本框（应用内划词）触发时关闭；
        应用外划词（text_edit 为 None）弹出的卡片不受影响。"""
        if self.isVisible() and text_edit is not None \
                and self._text_edit_widget is text_edit:
            self.hide_popup()

    def hide_popup(self):
        """隐藏弹窗并清理资源。"""
        try:
            if hasattr(self, '_tts_speak_prep') and self._tts_speak_prep:
                self._tts_speak_prep.end_prepare()
            tts = get_tts()
            if tts.is_speaking():
                tts.stop()
        except Exception:
            pass
        self._cancel_lookup()
        self._stop_entrance()
        if hasattr(self, '_loading_timer'):
            self._loading_timer.stop()
        _diag_log("hide_popup uninstalling hooks")
        _uninstall_global_mouse_hook()
        _uninstall_global_keyboard_hook()
        self._hide_time = _time.time()
        self._hidden_word = self._word
        # 阴影 effect 的像素缓存可能保留旧外观：隐藏期间禁用，
        # 下次 show_at 显示前再启用，强制整体重建渲染内容
        _eff = self.graphicsEffect()
        if _eff is not None:
            _eff.setEnabled(False)
        self.hide()
        if sys.platform == 'win32':
            # Windows 下纯 layered 窗口（WA_TranslucentBackground）隐藏后
            # 系统可能不擦除旧位置图像。对全屏强制重画，彻底清除残影。
            try:
                ctypes.windll.user32.RedrawWindow(
                    None, None, None,
                    0x0001 | 0x0004 | 0x0100)  # INVALIDATE|ALLCHILDREN|UPDATENOW
            except Exception:
                pass

# ----------------------------------------------------------------------
# Win32 全局鼠标钩子：卡片可见时，点击卡片区域之外即关闭
# （Qt 应用级事件过滤器收不到其他进程的鼠标事件，必须用系统级钩子）
# ----------------------------------------------------------------------
import ctypes

# 崩溃排查日志：同步写文件并 flush，进程被强杀也能保留最后一行，用于定位 0xC0000409 崩溃点。
# 注意：_diag_log 被低级鼠标/键盘钩子回调（WH_MOUSE_LL / WH_KEYBOARD_LL）在「每个事件」上调用，
# 同步 open+write+flush 会严重拖慢整个系统的鼠标输入（卡顿/冻结）。因此默认关闭，
# 仅在需要排查崩溃时把 _diag_enabled 置 True（或设环境变量 QTRANSLATOR_WORD_POPUP_DIAG=1）。
_diag_log_path = None
_diag_seq = 0
_diag_enabled = os.environ.get('QTRANSLATOR_WORD_POPUP_DIAG') == '1'


def _diag_log(msg: str):
    if not _diag_enabled:
        return
    global _diag_log_path, _diag_seq
    _diag_seq += 1
    try:
        if _diag_log_path is None:
            import os
            import tempfile
            _diag_log_path = os.path.join(tempfile.gettempdir(), "qtranslator_word_popup_diag.log")
        with open(_diag_log_path, 'a', encoding='utf-8') as f:
            f.write(f"[{_diag_seq}] {_time.time():.3f} {msg}\n")
            f.flush()
    except Exception:
        pass

_mouse_hook_handle = None
_mouse_hook_proc = None  # 保持引用防止回调对象被 GC

_WM_BUTTON_DOWN = (0x0201, 0x0204, 0x0207)  # L/R/M BUTTONDOWN
_WM_DBLCLK = (0x0203, 0x0206, 0x0209)  # L/R/M BUTTONDBLCLK


class _RECT32(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


try:
    _user32_gwr = ctypes.windll.user32.GetWindowRect
    # 必须声明 argtypes/restype：否则 64 位下 HWND 按 32 位传参被截断
    _user32_gwr.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RECT32)]
    _user32_gwr.restype = ctypes.c_int
except Exception:
    _user32_gwr = None


def _popup_screen_rect(popup, native=True):
    """弹窗屏幕矩形。坐标系必须与比较方配对：
    native=True  → Win32 物理像素（配低级钩子的物理坐标）
    native=False → Qt 逻辑像素 geometry()（配 QCursor.pos()）
    混用两种坐标系在系统缩放（125%/150%）下会把卡内点击误判为卡外。"""
    if native and _user32_gwr is not None:
        try:
            from PyQt6.QtCore import QRect
            r = _RECT32()
            if _user32_gwr(int(popup.winId()), ctypes.byref(r)):
                return QRect(r.left, r.top, r.right - r.left, r.bottom - r.top)
        except Exception:
            pass
    return popup.geometry()


class _POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ('pt', _POINT),
        ('mouseData', ctypes.c_ulong),
        ('flags', ctypes.c_ulong),
        ('time', ctypes.c_ulong),
        ('dwExtraInfo', ctypes.POINTER(ctypes.c_ulong)),
    ]


_MOUSE_LL_PROC = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def _on_global_mouse_event(nCode, wParam, lParam):
    """WH_MOUSE_LL 回调：卡片区域外的鼠标按下 → 关闭卡片；
    双击 → 无条件关闭旧卡片（双击一定是查新词意图，且双击位置常落在
    锚于鼠标右下角的卡片区域内，新选区事件上报前旧卡片必须先退场）。"""
    _diag_log(f"mouse_event enter nCode={nCode} wParam={wParam}")
    if nCode == 0 and (wParam in _WM_BUTTON_DOWN or wParam in _WM_DBLCLK):
        popup = _popup_ref[0]
        if popup is not None:
            try:
                # 宽限期内不响应（show_at 刚弹出，划词的点击不算）
                if popup.isVisible() and _time.time() >= popup._grace_until:
                    if wParam in _WM_DBLCLK:
                        # 双击：无论点在哪里都关闭旧卡片，等新词事件弹新卡片
                        QTimer.singleShot(0, popup.hide_popup)
                    else:
                        info = _MSLLHOOKSTRUCT.from_address(int(lParam))
                        click_pos = QPoint(info.pt.x, info.pt.y)
                        _rect = _popup_screen_rect(popup, native=True)
                        if not _rect.contains(click_pos):
                            # 延迟到事件循环执行，避免在钩子回调里做耗时操作
                            QTimer.singleShot(0, popup.hide_popup)
            except Exception:
                pass
    return ctypes.windll.user32.CallNextHookEx(
        _mouse_hook_handle, nCode, wParam, lParam)


def _install_global_mouse_hook():
    """安装系统级低级鼠标钩子（仅在 Windows 下生效）。"""
    global _mouse_hook_handle, _mouse_hook_proc
    _diag_log("install_mouse_hook enter")
    if sys.platform != 'win32' or _mouse_hook_handle:
        _diag_log("install_mouse_hook skip")
        return
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, _MOUSE_LL_PROC, ctypes.c_void_p, ctypes.c_ulong]
        user32.CallNextHookEx.restype = ctypes.c_long
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        _mouse_hook_proc = _MOUSE_LL_PROC(_on_global_mouse_event)
        h_mod = kernel32.GetModuleHandleW(None)
        _mouse_hook_handle = user32.SetWindowsHookExW(
            14, _mouse_hook_proc, h_mod, 0)  # 14 = WH_MOUSE_LL
        _diag_log(f"install_mouse_hook done handle={_mouse_hook_handle}")
    except Exception as _e:
        _mouse_hook_handle = None
        _diag_log(f"install_mouse_hook FAILED {_e}")


def _uninstall_global_mouse_hook():
    """卸载系统级低级鼠标钩子。"""
    global _mouse_hook_handle, _mouse_hook_proc
    _diag_log("uninstall_mouse_hook")
    if _mouse_hook_handle:
        try:
            ctypes.windll.user32.UnhookWindowsHookEx(_mouse_hook_handle)
        except Exception:
            pass
    _mouse_hook_handle = None


# ----------------------------------------------------------------------
# Win32 全局键盘钩子：卡片可见时，用户按 Delete / Backspace / Ctrl+X
# 删除选中单词即关闭卡片（选区被清空不会触发 selection-hook 的
# text-selection 事件，也不会产生鼠标点击，鼠标钩子感知不到，故需监听键盘）
# ----------------------------------------------------------------------
_keyboard_hook_handle = None
_keyboard_hook_proc = None  # 保持引用防止回调对象被 GC

_WM_KEYDOWN = 0x0100
_WM_SYSKEYDOWN = 0x0104
_VK_DELETE = 0x2E
_VK_BACK = 0x08
_VK_X = 0x58
_VK_CONTROL = 0x11

_KEYBOARD_LL_PROC = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ('vkCode', ctypes.c_ulong),
        ('scanCode', ctypes.c_ulong),
        ('flags', ctypes.c_ulong),
        ('time', ctypes.c_ulong),
        ('dwExtraInfo', ctypes.c_void_p),
    ]


def _on_global_keyboard_event(nCode, wParam, lParam):
    """WH_KEYBOARD_LL 回调：Delete / Backspace 删除选中词，或 Ctrl+X 剪切时关闭卡片。"""
    _diag_log(f"keyboard_event enter nCode={nCode} wParam={wParam}")
    if nCode == 0 and wParam in (_WM_KEYDOWN, _WM_SYSKEYDOWN):
        popup = _popup_ref[0]
        if popup is not None:
            try:
                if popup.isVisible():
                    info = _KBDLLHOOKSTRUCT.from_address(int(lParam))
                    delete_word = info.vkCode in (_VK_DELETE, _VK_BACK)
                    cut_word = (
                        info.vkCode == _VK_X
                        and (ctypes.windll.user32.GetAsyncKeyState(_VK_CONTROL) & 0x8000)
                    )
                    if delete_word or cut_word:
                        # 延迟到事件循环执行，避免在钩子回调里做耗时操作
                        QTimer.singleShot(0, popup.hide_popup)
            except Exception:
                pass
    return ctypes.windll.user32.CallNextHookEx(
        _keyboard_hook_handle, nCode, wParam, lParam)


def _install_global_keyboard_hook():
    """安装系统级低级键盘钩子（仅在 Windows 下生效）。"""
    global _keyboard_hook_handle, _keyboard_hook_proc
    _diag_log("install_keyboard_hook enter")
    if sys.platform != 'win32' or _keyboard_hook_handle:
        _diag_log("install_keyboard_hook skip")
        return
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, _KEYBOARD_LL_PROC, ctypes.c_void_p, ctypes.c_ulong]
        user32.CallNextHookEx.restype = ctypes.c_long
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        _keyboard_hook_proc = _KEYBOARD_LL_PROC(_on_global_keyboard_event)
        h_mod = kernel32.GetModuleHandleW(None)
        _keyboard_hook_handle = user32.SetWindowsHookExW(
            13, _keyboard_hook_proc, h_mod, 0)  # 13 = WH_KEYBOARD_LL
        _diag_log(f"install_keyboard_hook done handle={_keyboard_hook_handle}")
    except Exception as _e:
        _keyboard_hook_handle = None
        _diag_log(f"install_keyboard_hook FAILED {_e}")


def _uninstall_global_keyboard_hook():
    """卸载系统级低级键盘钩子。"""
    global _keyboard_hook_handle, _keyboard_hook_proc
    _diag_log("uninstall_keyboard_hook")
    if _keyboard_hook_handle:
        try:
            ctypes.windll.user32.UnhookWindowsHookEx(_keyboard_hook_handle)
        except Exception:
            pass
    _keyboard_hook_handle = None


def physical_to_logical(px: int, py: int) -> QPoint:
    """把 Win32 物理像素坐标换算成 Qt 逻辑像素坐标（多显示器 + 混合 DPI 正确）。

    只在每次选词时调用一次（拿到按下点后），绝不要在 WH_MOUSE_LL 钩子回调里调用。
    """
    if sys.platform != 'win32':
        return QPoint(px, py)
    try:
        from PyQt6.QtGui import QGuiApplication

        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.argtypes = [_POINT, ctypes.c_ulong]
        user32.MonitorFromPoint.restype = ctypes.c_void_p

        class _MONITORINFOEX(ctypes.Structure):
            _fields_ = [
                ('cbSize', ctypes.c_ulong),
                ('rcMonitor', _RECT32),
                ('rcWork', _RECT32),
                ('dwFlags', ctypes.c_ulong),
                ('szDevice', ctypes.c_wchar * 32),
            ]

        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFOEX)]
        user32.GetMonitorInfoW.restype = ctypes.c_int

        hmon = user32.MonitorFromPoint(_POINT(int(px), int(py)), 2)  # MONITOR_DEFAULTTONEAREST
        if not hmon:
            raise RuntimeError('MonitorFromPoint failed')
        mi = _MONITORINFOEX()
        mi.cbSize = ctypes.sizeof(_MONITORINFOEX)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            raise RuntimeError('GetMonitorInfoW failed')

        dpr = 0.0
        for screen in QGuiApplication.screens():
            g = screen.geometry()
            if abs(g.x() - mi.rcMonitor.left) <= 1 and abs(g.y() - mi.rcMonitor.top) <= 1:
                dpr = screen.devicePixelRatio()
                break
        if dpr <= 0.0:
            shcore = ctypes.windll.shcore
            shcore.GetDpiForMonitor.argtypes = [
                ctypes.c_void_p, ctypes.c_int,
                ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
            shcore.GetDpiForMonitor.restype = ctypes.c_long
            dpi_x = ctypes.c_uint(96)
            dpi_y = ctypes.c_uint(96)
            shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
            dpr = dpi_x.value / 96.0
        if dpr <= 0.0:
            dpr = 1.0

        lx = mi.rcMonitor.left + (px - mi.rcMonitor.left) / dpr
        ly = mi.rcMonitor.top + (py - mi.rcMonitor.top) / dpr
        return QPoint(int(round(lx)), int(round(ly)))
    except Exception:
        pass

    # 兜底：主屏 DPR 近似（单屏 / 同 DPI 多屏时精确）
    try:
        from PyQt6.QtGui import QGuiApplication
        dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        if dpr > 0:
            return QPoint(int(round(px / dpr)), int(round(py / dpr)))
    except Exception:
        pass
    return QPoint(px, py)


# 全局弹窗实例引用
_word_popup_instance: Optional[WordPopup] = None
_popup_ref: list = [None]  # 用于全局事件过滤器的可变引用


def get_word_popup() -> WordPopup:
    """获取全局 WordPopup 单例。"""
    global _word_popup_instance, _popup_ref
    if _word_popup_instance is None:
        _word_popup_instance = WordPopup()
        _popup_ref[0] = _word_popup_instance
        WordPopup.install_global_click_filter(_popup_ref)
    return _word_popup_instance


def show_word_popup(word: str, global_pos: QPoint, text_edit: QWidget):
    """便捷函数：显示单词弹窗。"""
    popup = get_word_popup()
    popup.show_at(word, global_pos, text_edit)
