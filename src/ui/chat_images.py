"""AI 对话图片附件 - QTranslator

用户在对话输入框发图片的完整链路：
- 入口：Ctrl+V 粘贴剪贴板图片 / 拖拽图片文件 / 📎 按钮（选择文件、粘贴、截图）
- 输入区上方缩略图条：可逐张移除、点击放大预览，最多 MAX_ATTACHMENTS 张
- 发送前统一压缩（最长边 MAX_SIDE）并落盘到 AppData/QTranslator/chat_images/，
  会话 JSON 只存相对路径，不把 base64 塞进 chat_sessions.json
- 发送时组装 OpenAI 兼容多模态 content（text + image_url parts）

约束：缩略图在消息区（滚动控件）内一律用纯 pixmap，不加 QSS 圆角裁剪遮罩，
避免分数 DPI 下的残影/截断问题（与翻译窗圆角盒同一教训）。
"""
import base64
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QSize, pyqtSignal, QBuffer, QByteArray, QIODevice, QEasingCurve
from PyQt6.QtGui import QImage, QPixmap, QCursor, QColor
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QDialog, QSizePolicy, QApplication,
)

try:
    from ..config import get_config
    from ..utils.i18n import t
    from ..utils.logger import log_info, log_error
    from ..utils import theme as _T
except ImportError:
    from src.config import get_config
    from src.utils.i18n import t
    from src.utils.logger import log_info, log_error
    from src.utils import theme as _T


# 单条消息最多附带的图片数（超出忽略并提示）
MAX_ATTACHMENTS = 6
# 发送前最长边上限：多数视觉模型按 ~1568px 切块，再大只增加流量不增加细节
MAX_SIDE = 1568
JPEG_QUALITY = 85
# 输入区缩略图边长 / 气泡内缩略图最长边
THUMB_SIDE = 56
BUBBLE_THUMB_MAX = 180
# 每张图在上下文预算里的估算 token（base64 长度与真实计费无关，绝不能按字符估）
IMAGE_TOKEN_COST = 1024
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'}
_MIME_BY_EXT = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                '.webp': 'image/webp', '.bmp': 'image/bmp', '.gif': 'image/gif'}


def _images_dir() -> Path:
    d = get_config().app_dir / 'chat_images'
    d.mkdir(parents=True, exist_ok=True)
    return d


def normalize_image(image: QImage) -> Optional[Tuple[bytes, str]]:
    """压缩并编码图片，返回 (bytes, 扩展名)；无效图片返回 None。

    有透明像素走 PNG（保留透明），否则走 JPEG（照片体积小得多）。
    """
    if image is None or image.isNull():
        return None
    try:
        if max(image.width(), image.height()) > MAX_SIDE:
            image = image.scaled(MAX_SIDE, MAX_SIDE,
                                 Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        # 透明检测用 64×64 缩略图扫描，避免逐像素遍历大图
        probe = image.scaled(64, 64, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        probe = probe.convertToFormat(QImage.Format.Format_RGBA8888)
        raw = probe.bits().asstring(probe.sizeInBytes())
        has_alpha = any(a < 255 for a in raw[3::4])
        fmt, ext = ('PNG', '.png') if has_alpha else ('JPEG', '.jpg')
        if not has_alpha:
            image = image.convertToFormat(QImage.Format.Format_RGB32)
        ba = QByteArray()
        buf = QBuffer(ba)
        if not buf.open(QIODevice.OpenModeFlag.WriteOnly):
            return None
        try:
            ok = image.save(buf, fmt, JPEG_QUALITY if fmt == 'JPEG' else -1)
        finally:
            buf.close()
        if not ok:
            return None
        return bytes(ba), ext
    except Exception as e:
        log_error(f"[chat_images] 图片编码失败: {e}")
        return None


def save_attachment(data: bytes, ext: str) -> Optional[str]:
    """落盘一张附件，返回相对 app_dir 的路径（会话 JSON 里只存这个）"""
    try:
        name = uuid.uuid4().hex + ext
        (_images_dir() / name).write_bytes(data)
        return f'chat_images/{name}'
    except Exception as e:
        log_error(f"[chat_images] 保存附件失败: {e}")
        return None


def attachment_abspath(rel: str) -> Optional[Path]:
    """相对路径 → 绝对路径；越界（不在 chat_images 内）一律拒绝"""
    try:
        if not rel or not isinstance(rel, str):
            return None
        base = get_config().app_dir
        p = (base / rel).resolve()
        root = (base / 'chat_images').resolve()
        if root not in p.parents:
            return None
        return p
    except Exception:
        return None


def load_image(rel: str) -> Optional[QImage]:
    p = attachment_abspath(rel)
    if p is None or not p.exists():
        return None
    img = QImage(str(p))
    return None if img.isNull() else img


def data_url(rel: str) -> Optional[str]:
    p = attachment_abspath(rel)
    if p is None or not p.exists():
        return None
    try:
        ext = p.suffix.lower()
        mime = _MIME_BY_EXT.get(ext, 'image/png')
        b64 = base64.b64encode(p.read_bytes()).decode('ascii')
        return f'data:{mime};base64,{b64}'
    except Exception as e:
        log_error(f"[chat_images] 读取附件失败: {e}")
        return None


def delete_attachments(rels: List[str]):
    """删除消息被移除后遗留的图片文件（只动 chat_images 内的文件）"""
    for rel in rels or []:
        p = attachment_abspath(rel)
        if p is None:
            continue
        try:
            p.unlink(missing_ok=True)
        except Exception as e:
            log_error(f"[chat_images] 删除附件失败 {rel}: {e}")


def build_content(text: str, rels: Optional[List[str]]) -> Any:
    """组装 OpenAI 兼容 content：无图返回纯字符串，有图返回多模态 parts"""
    rels = [r for r in (rels or []) if r]
    if not rels:
        return text or ''
    parts: List[Dict[str, Any]] = []
    if (text or '').strip():
        parts.append({'type': 'text', 'text': text})
    n_img = 0
    for rel in rels:
        url = data_url(rel)
        if url:
            parts.append({'type': 'image_url', 'image_url': {'url': url}})
            n_img += 1
    if not n_img:
        return text or ''  # 附件全部丢失时退回纯文本，不发空多模态结构
    return parts


def content_text(content: Any) -> str:
    """取 content 的纯文本（多模态 parts 只取 text 段），供摘要/复制/标题用"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(p.get('text', '') for p in content
                         if isinstance(p, dict) and p.get('type') == 'text')
    return str(content or '')


def content_image_count(content: Any) -> int:
    if isinstance(content, list):
        return sum(1 for p in content
                   if isinstance(p, dict) and p.get('type') == 'image_url')
    return 0


def estimate_content_tokens(content: Any, text_estimator: Callable[[str], int]) -> int:
    """上下文预算估算：文本按估算器，图片按固定成本（绝不把 base64 当文本）"""
    if isinstance(content, list):
        total = IMAGE_TOKEN_COST * content_image_count(content)
        txt = content_text(content)
        if txt:
            total += text_estimator(txt)
        return total
    return text_estimator(str(content or ''))


def message_images(m: Dict[str, Any]) -> List[str]:
    imgs = m.get('images') or []
    return [r for r in imgs if isinstance(r, str) and r]


def has_images_in(messages: List[Dict[str, Any]]) -> bool:
    """历史中是否含图片（兼容存储态 images 字段与 API 态多模态 content）"""
    for m in messages or []:
        if message_images(m) or content_image_count(m.get('content')):
            return True
    return False


def image_error_hint(error: str) -> str:
    """错误信息像「模型不吃图片」时给出一句排查建议（否则空串）"""
    e = (error or '').lower()
    keys = ('image', 'multimodal', 'visual', 'vision', 'image_url',
            'invalid_content_type', 'content_type')
    if any(k in e for k in keys):
        return t('排查建议：当前对话模型不支持图片输入（image_url）。请在 设置 → API → AI 对话 更换支持视觉的多模态模型（如 qwen-vl-plus / glm-4v-flash / gpt-4o）。')
    return ''


class ThumbLabel(QLabel):
    """可点击放大的缩略图（纯 pixmap，无 QSS 圆角遮罩）"""

    clicked = pyqtSignal()

    def __init__(self, image: QImage, max_side: int, parent=None):
        super().__init__(parent)
        self._full = image
        pm = QPixmap.fromImage(image)
        if max(pm.width(), pm.height()) > max_side:
            pm = pm.scaled(max_side, max_side,
                           Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(pm)
        self.setFixedSize(pm.size())
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip(t('点击放大预览'))

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(ev)


def exec_preview_with_fade(image: QImage, parent=None):
    """预览对话框 120ms 淡入（顶层窗口 windowOpacity，分数 DPI 安全）。"""
    try:
        from .anim_clock import animate_float
    except ImportError:
        from src.ui.anim_clock import animate_float
    dlg = ImagePreviewDialog(image, parent)
    dlg.setWindowOpacity(0.0)
    dlg.show()
    animate_float(dlg, 0.0, 1.0, 120, dlg.setWindowOpacity)
    return dlg.exec()


class ImagePreviewDialog(QDialog):
    """图片放大预览：点击任意处或 Esc 关闭"""

    def __init__(self, image: QImage, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t('图片预览'))
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lab = QLabel()
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap.fromImage(image)
        scr = QApplication.primaryScreen().availableGeometry()
        max_w, max_h = int(scr.width() * 0.85), int(scr.height() * 0.85)
        if pm.width() > max_w or pm.height() > max_h:
            pm = pm.scaled(max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        lab.setPixmap(pm)
        lay.addWidget(lab)
        hint = QLabel(t('点击任意处关闭'))
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(hint)
        self.resize(pm.width() + 16, pm.height() + 48)

    def mousePressEvent(self, ev):
        self.accept()


class _AttachmentChip(QWidget):
    """缩略图 + 右上角移除按钮"""

    removed = pyqtSignal(object)

    def __init__(self, image: QImage, data: bytes, ext: str, parent=None):
        super().__init__(parent)
        self.data = data
        self.ext = ext
        self.image = image
        self.setFixedSize(THUMB_SIDE, THUMB_SIDE)
        # QWidget 子类必须显式开启 styled background，否则 QSS 背景不绘制
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._thumb = ThumbLabel(image, THUMB_SIDE - 8, self)
        self._thumb.move(4, 4)
        self._thumb.clicked.connect(self._preview)
        self._del = QPushButton('✕', self)
        self._del.setObjectName('chatAttachRemove')
        self._del.setFixedSize(16, 16)
        self._del.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._del.setToolTip(t('移除图片'))
        self._del.move(THUMB_SIDE - 18, 2)
        self._del.raise_()
        self._del.clicked.connect(lambda: self.removed.emit(self))

    def _preview(self):
        exec_preview_with_fade(self.image, self)

    def restyle(self, th: Dict[str, Any]):
        self.setStyleSheet(
            f"_AttachmentChip {{ background: {th['bg_secondary']}; "
            f"border: 1px solid {th['border_color']}; border-radius: {_T.pill(8)}px; }}")
        self._del.setStyleSheet(
            f"#chatAttachRemove {{ background: {th['bg_color']}; color: {th['text_secondary']}; "
            f"border: 1px solid {th['border_color']}; border-radius: {_T.pill(16)}px; "
            f"font-size: {_T.TYPE_MICRO}px; padding: 0; }}"
            f"#chatAttachRemove:hover {{ color: {th['text_primary']}; "
            f"background: {th['button_hover']}; }}")


class AttachmentStrip(QWidget):
    """输入框上方的待发送图片条"""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._chips: List[_AttachmentChip] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self._lay.addStretch(1)
        self.setVisible(False)
        self._theme: Dict[str, Any] = {}

    def count(self) -> int:
        return len(self._chips)

    def items(self) -> List[Tuple[bytes, str]]:
        return [(c.data, c.ext) for c in self._chips]

    def add_image(self, image: QImage) -> bool:
        """加入一张图片；超出上限或编码失败返回 False"""
        if len(self._chips) >= MAX_ATTACHMENTS:
            return False
        norm = normalize_image(image)
        if not norm:
            return False
        data, ext = norm
        chip = _AttachmentChip(image, data, ext, self)
        chip.removed.connect(self._remove_chip)
        if self._theme:
            chip.restyle(self._theme)
        self._chips.append(chip)
        self._lay.insertWidget(self._lay.count() - 1, chip)
        self.setVisible(True)
        self.changed.emit()
        self._grow_chip(chip)
        return True

    def _grow_chip(self, chip):
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        old = getattr(chip, '_grow_drv', None)
        if old is not None:
            stop_driver(old)
        chip.setFixedSize(12, 12)

        def apply(v):
            s = int(round(v))
            chip.setFixedSize(s, s)

        chip._grow_drv = animate_float(chip, 12.0, float(THUMB_SIDE), 120, apply,
                                       easing=QEasingCurve.Type.OutCubic)

    def _shrink_chip(self, chip, on_done):
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float

        def apply(v):
            s = max(1, int(round(v)))
            chip.setFixedSize(s, s)

        animate_float(chip, float(THUMB_SIDE), 1.0, 120, apply,
                      easing=QEasingCurve.Type.InQuad, on_finished=on_done)

    def add_files(self, paths: List[str]) -> int:
        added = 0
        for p in paths or []:
            if Path(p).suffix.lower() not in IMAGE_EXTS:
                continue
            img = QImage(p)
            if img.isNull():
                continue
            if self.add_image(img):
                added += 1
        return added

    def _remove_chip(self, chip):
        if chip in self._chips:
            self._chips.remove(chip)
            self.setVisible(bool(self._chips))
            self.changed.emit()

            def finish():
                self._lay.removeWidget(chip)
                chip.deleteLater()

            self._shrink_chip(chip, finish)

    def clear(self):
        for c in self._chips:
            self._lay.removeWidget(c)
            c.deleteLater()
        self._chips = []
        self.setVisible(False)
        self.changed.emit()

    def set_theme(self, th: Dict[str, Any]):
        self._theme = th
        for c in self._chips:
            c.restyle(th)


class ChatInputEdit(QPlainTextEdit):
    """对话输入框：粘贴图片 / 拖拽图片文件时发信号，不插入富文本"""

    image_pasted = pyqtSignal(object)   # QImage
    files_dropped = pyqtSignal(list)    # 本地图片文件路径

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    @staticmethod
    def _image_urls(mime) -> List[str]:
        if not mime.hasUrls():
            return []
        out = []
        for u in mime.urls():
            p = u.toLocalFile()
            if p and Path(p).suffix.lower() in IMAGE_EXTS:
                out.append(p)
        return out

    def canInsertFromMimeData(self, source):
        if source.hasImage() or self._image_urls(source):
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasImage():
            img = source.imageData()
            if isinstance(img, QPixmap) and not img.isNull():
                img = img.toImage()
            if isinstance(img, QImage) and not img.isNull():
                self.image_pasted.emit(img)
                return
        urls = self._image_urls(source)
        if urls:
            self.files_dropped.emit(urls)
            return
        super().insertFromMimeData(source)

    def dragEnterEvent(self, ev):
        mime = ev.mimeData()
        if mime.hasImage() or self._image_urls(mime):
            ev.acceptProposedAction()
            return
        super().dragEnterEvent(ev)

    def dragMoveEvent(self, ev):
        mime = ev.mimeData()
        if mime.hasImage() or self._image_urls(mime):
            ev.acceptProposedAction()
            return
        super().dragMoveEvent(ev)

    def dropEvent(self, ev):
        mime = ev.mimeData()
        if mime.hasImage():
            img = mime.imageData()
            if isinstance(img, QPixmap) and not img.isNull():
                img = img.toImage()
            if isinstance(img, QImage) and not img.isNull():
                self.image_pasted.emit(img)
                ev.acceptProposedAction()
                return
        urls = self._image_urls(mime)
        if urls:
            self.files_dropped.emit(urls)
            ev.acceptProposedAction()
            return
        super().dropEvent(ev)


def make_attach_icon(color: str) -> 'QIcon':
    """自绘「图片」附件图标（相框 + 太阳 + 山形，随主题色重建）"""
    from PyQt6.QtGui import QIcon, QPainter, QPen, QPainterPath
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(4.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(12, 16, 40, 32, 5, 5)
    p.drawEllipse(21, 23, 8, 8)
    path = QPainterPath()
    path.moveTo(16, 44)
    path.lineTo(28, 32)
    path.lineTo(36, 40)
    path.lineTo(42, 34)
    path.lineTo(48, 44)
    p.drawPath(path)
    p.end()
    return QIcon(pm)