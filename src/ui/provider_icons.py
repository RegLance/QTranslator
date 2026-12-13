# -*- coding: utf-8 -*-
"""服务商品牌标识（下拉框 leading icon）。

资产在 ``ui/assets/providers/<key>.{svg,png,ico}``：矢量来自 simple-icons（CC0），
位图为官网 favicon / 品牌归档的透明底标识。统一按当前主题 ``text_secondary``
单色化渲染：SVG 替换根 fill（simple-icons 路径继承根 fill），位图用 alpha 作掩膜
重新填色——因此深浅色 + 7 主题下都不会出现「黑logo贴在黑底上」。

资产缺失时回退为品牌首字母字标，保证离线 / 打包漏文件也不开天窗。
标识仅作服务商识别（nominative use），不代表背书或合作。
"""
import os
import re

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

try:
    from ..utils.theme import get_theme
except ImportError:  # pragma: no cover - 直接以 src 为根运行时
    from src.utils.theme import get_theme

_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'providers')

# 显示名（_API_PROVIDERS 第一列）→ 资产文件名
PROVIDER_KEYS = {
    'OpenAI': 'openai',
    'DeepSeek': 'deepseek',
    '通义千问（兼容模式）': 'qwen',
    'Kimi（Moonshot）': 'kimi',
    '智谱 GLM': 'zhipu',
    '硅基流动 SiliconFlow': 'siliconflow',
    'OpenRouter': 'openrouter',
    'Groq': 'groq',
    '本地 Ollama': 'ollama',
}
_EXTS = ('.svg', '.png', '.ico')
_PHYS = 32          # 物理像素画布（iconSize 16 逻辑像素 × 2，覆盖 125%/150% DPI）
_DPR = 2.0
_cache = {}


def asset_path(key):
    for ext in _EXTS:
        p = os.path.join(_ASSET_DIR, key + ext)
        if os.path.isfile(p):
            return p
    return None


def _svg_pixmap(path, color):
    data = open(path, 'rb').read().decode('utf-8', 'replace')
    head = data.split('>', 1)[0]
    if re.search(r'\bfill="[^"]*"', head):
        data = re.sub(r'(<svg\b[^>]*?)\bfill="[^"]*"',
                      lambda m: m.group(1) + 'fill="%s"' % color, data, count=1)
    else:
        data = data.replace('<svg', '<svg fill="%s"' % color, 1)
    renderer = QSvgRenderer(data.encode('utf-8'))
    if not renderer.isValid():
        return None
    pm = QPixmap(_PHYS, _PHYS)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    renderer.render(p)
    p.end()
    return pm


def _raster_pixmap(path, color):
    im = QImage(path)
    if im.isNull():
        return None
    im = im.convertToFormat(QImage.Format.Format_ARGB32)
    im = im.scaled(_PHYS, _PHYS, Qt.AspectRatioMode.KeepAspectRatio,
                   Qt.TransformationMode.SmoothTransformation)
    w, h = im.width(), im.height()
    px = [im.pixel(x, y) for y in range(h) for x in range(w)]
    opaque = [v for v in px if (v >> 24) & 0xFF > 16]
    rgb = QColor(color).rgb() & 0xFFFFFF
    out = QImage(w, h, QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    if opaque and len(opaque) >= 0.6 * len(px):
        # 不透明底（如 apple-touch-icon 的色块背景）：以主色为底做色度键，
        # 只保留与底色差异明显的笔画，避免整块色底被当成 logo。
        from collections import Counter
        bg = Counter(v & 0xFFFFFF for v in opaque).most_common(1)[0][0]
        br, bg_, bb = (bg >> 16) & 255, (bg >> 8) & 255, bg & 255
        for y in range(h):
            for x in range(w):
                v = px[y * w + x]
                a = (v >> 24) & 0xFF
                if a <= 16:
                    continue
                r, g, b = (v >> 16) & 255, (v >> 8) & 255, v & 255
                if abs(r - br) + abs(g - bg_) + abs(b - bb) > 90:
                    out.setPixel(x, y, (a << 24) | rgb)
    else:
        for y in range(h):
            for x in range(w):
                a = (px[y * w + x] >> 24) & 0xFF
                if a:
                    out.setPixel(x, y, (a << 24) | rgb)
    return QPixmap.fromImage(out)


def _letter_pixmap(key, color):
    pm = QPixmap(_PHYS, _PHYS)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont()
    f.setPixelSize(int(_PHYS * 0.72))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, (key or '?')[0].upper())
    p.end()
    return pm


def provider_pixmap(name, theme=None):
    """单色化后的品牌标识 QPixmap（32 物理像素，dpr=2）。"""
    key = PROVIDER_KEYS.get(name, name)
    th = theme if theme is not None else get_theme()
    color = th.get('text_secondary', '#888888')
    ck = (key, color)
    if ck in _cache:
        return _cache[ck]
    path = asset_path(key)
    pm = None
    if path:
        pm = _svg_pixmap(path, color) if path.endswith('.svg') else _raster_pixmap(path, color)
    if pm is None or pm.isNull():
        pm = _letter_pixmap(key, color)
    pm.setDevicePixelRatio(_DPR)
    _cache[ck] = pm
    return pm


def provider_icon(name, theme=None):
    return QIcon(provider_pixmap(name, theme))


def clear_cache():
    _cache.clear()