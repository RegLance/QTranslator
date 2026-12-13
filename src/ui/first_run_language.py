# -*- coding: utf-8 -*-
"""
首次运行语言选择

只在「第一次下载、第一次运行」时弹一个小窗让用户选界面语言（中文 / English）；
选择结果写入 ui.language 并立即生效，同时置 ui.first_run_done=True，
之后退出再打开不会再弹。关闭窗不选择也视为完成（沿用默认跟随系统），
避免每次启动都打扰。语言之后仍可在 设置→通用 里改。
"""
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton)
try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton

try:
    from ..utils.logger import get_logger
except ImportError:
    from src.utils.logger import get_logger

logger = get_logger()


class FirstRunLanguageDialog(QDialog):
    """首次运行的界面语言选择小窗（双语文案，不依赖 i18n 当前语言）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice: Optional[str] = None
        self.setWindowTitle('QTranslator · Language / 语言')
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(380, 232)

        try:
            from ..utils.theme import (get_theme, TYPE_BODY, TYPE_CAPTION,
                                       SPACE, R_CTRL)
        except ImportError:
            from src.utils.theme import (get_theme, TYPE_BODY, TYPE_CAPTION,
                                         SPACE, R_CTRL)
        t = get_theme()
        self.setStyleSheet(f"""
            QDialog {{ background-color: {t['bg_color']}; }}
            QLabel {{ color: {t['text_primary']}; background: transparent;
                      font-size: {TYPE_BODY}px; }}
            QLabel#hint {{ color: {t['text_secondary']};
                           font-size: {TYPE_CAPTION}px; }}
            QPushButton {{
                background-color: {t['input_bg']}; color: {t['text_primary']};
                border: 1px solid {t['border_color']}; border-radius: {R_CTRL}px;
                font-size: {TYPE_BODY + 2}px; padding: 12px 0;
            }}
            QPushButton:hover {{
                border-color: {t['accent_color']}; color: {t['accent_color']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE * 4, SPACE * 4, SPACE * 4, SPACE * 4)
        layout.setSpacing(12)

        title = QLabel('选择界面语言\nChoose your language')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        row = QHBoxLayout()
        row.setSpacing(12)
        zh = AnimatedButton('中文')
        en = AnimatedButton('English')
        zh.setCursor(Qt.CursorShape.PointingHandCursor)
        en.setCursor(Qt.CursorShape.PointingHandCursor)
        zh.clicked.connect(lambda: self._pick('zh'))
        en.clicked.connect(lambda: self._pick('en'))
        row.addWidget(zh)
        row.addWidget(en)
        layout.addLayout(row)

        hint = QLabel('之后可在 设置 → 通用 中更改\nYou can change this later in Settings → General')
        hint.setObjectName('hint')
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)
        try:
            from .entrance import install_entrance
        except ImportError:
            from src.ui.entrance import install_entrance
        install_entrance(self)

    def _pick(self, lang: str):
        self.choice = lang
        self.accept()


def run_first_run_language_check(config=None, dialog_cls=None) -> Optional[str]:
    """首次运行弹语言选择窗；非首次直接返回 None。

    Args:
        config: 配置对象（默认全局单例），测试可注入。
        dialog_cls: 对话框类（默认 FirstRunLanguageDialog），测试可注入 stub。

    Returns:
        用户选择的 'zh'/'en'；未选择或已完成后返回 None。
    """
    try:
        from ..config import get_config
        from ..utils.i18n import set_language
    except ImportError:
        from src.config import get_config
        from src.utils.i18n import set_language
    cfg = config if config is not None else get_config()
    if cfg.get('ui.first_run_done', False):
        return None
    cls = dialog_cls if dialog_cls is not None else FirstRunLanguageDialog
    dlg = cls()
    dlg.exec()
    choice = getattr(dlg, 'choice', None)
    if choice in ('zh', 'en'):
        set_language(choice)
    # 无论是否选择都标记完成：只在真正的首次运行打扰一次
    cfg.set('ui.first_run_done', True)
    cfg.save()
    logger.info(f'[FirstRun] 语言选择完成: {choice or "未选择(沿用默认)"}')
    return choice if choice in ('zh', 'en') else None