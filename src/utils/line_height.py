"""原文/译文行距设置（config: font.line_height，默认 1.0）。

Qt 富文本引擎不支持 CSS line-height，QLabel 表面（历史/词汇详情、chat 气泡）
无法用这套；本设置作用于 QTextEdit 表面：翻译窗原文框/译文框（差异视图复用译文框）。

实现：QTextBlockFormat.setLineHeight(百分比, ProportionalHeight) 按块 merge。
绑定 document.contentsChange：任何写入路径（setPlainText/setHtml/流式整段刷新/
用户输入）都会自动重刷，无需在几十个写入点逐一接线；merge 自身触发的
contentsChange 用重入守卫挡掉。设置变更经 manager.changed 信号实时生效。
"""
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QTextCursor, QTextBlockFormat

try:
    from ..config import get_config
except ImportError:
    from src.config import get_config

LINE_HEIGHT_CHOICES = (1.0, 1.2, 1.4, 1.6, 1.8)
DEFAULT_LINE_HEIGHT = 1.0
MIN_LINE_HEIGHT = 1.0
MAX_LINE_HEIGHT = 2.0


def get_line_height() -> float:
    try:
        v = float(get_config().get('font.line_height', DEFAULT_LINE_HEIGHT))
    except (TypeError, ValueError):
        v = DEFAULT_LINE_HEIGHT
    return min(max(v, MIN_LINE_HEIGHT), MAX_LINE_HEIGHT)


def apply_line_height(edit, factor=None) -> None:
    """把行距倍数刷到 edit 的全部块（merge 只改行距，保留对齐/缩进/字符格式）。"""
    f = get_line_height() if factor is None else float(factor)
    cursor = QTextCursor(edit.document())
    cursor.select(QTextCursor.SelectionType.Document)
    fmt = QTextBlockFormat()
    fmt.setLineHeight(f * 100.0,
                      QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
    cursor.mergeBlockFormat(fmt)


class _LineHeightManager(QObject):
    changed = pyqtSignal(float)

    def set_value(self, value: float) -> None:
        v = min(max(float(value), MIN_LINE_HEIGHT), MAX_LINE_HEIGHT)
        get_config().set('font.line_height', v)
        self.changed.emit(v)

    def refresh(self) -> None:
        self.changed.emit(get_line_height())


_manager = None


def line_height_manager() -> _LineHeightManager:
    global _manager
    if _manager is None:
        _manager = _LineHeightManager()
    return _manager


def bind_line_height(edit) -> None:
    """给 QTextEdit 挂行距：写入自动重刷 + 设置变更实时生效。"""
    state = {'busy': False}

    def reapply(*_args):
        if state['busy']:
            return
        state['busy'] = True
        try:
            apply_line_height(edit)
        finally:
            state['busy'] = False

    edit.document().contentsChange.connect(reapply)
    line_height_manager().changed.connect(lambda _v: reapply())
    reapply()
    edit._line_height_bound = True
