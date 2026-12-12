"""全局主题管理模块 - QTranslator"""
import colorsys
from collections import OrderedDict
from typing import Dict, Any


# ---------------------------------------------------------------------------
# 颜色工具函数
# ---------------------------------------------------------------------------

def _hex_to_rgb(hex_color: str) -> tuple:
    """#RRGGBB -> (r, g, b) 归一化到 0.0-1.0"""
    hex_color = hex_color.lstrip('#')
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    return (r, g, b)


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    """(r, g, b) 0.0-1.0 -> #rrggbb"""
    return '#{:02x}{:02x}{:02x}'.format(
        max(0, min(255, int(round(r * 255)))),
        max(0, min(255, int(round(g * 255)))),
        max(0, min(255, int(round(b * 255)))),
    )


def _lighten(hex_color: str, amount: float) -> str:
    """在 HLS 空间增加亮度（amount: 0.0~1.0 的增量）"""
    r, g, b = _hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = min(1.0, l + amount)
    r2, g2, b2 = colorsys.hls_to_rgb(h, l, s)
    return _rgb_to_hex(r2, g2, b2)


def _darken(hex_color: str, amount: float) -> str:
    """在 HLS 空间降低亮度（amount: 0.0~1.0 的减量）"""
    r, g, b = _hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = max(0.0, l - amount)
    r2, g2, b2 = colorsys.hls_to_rgb(h, l, s)
    return _rgb_to_hex(r2, g2, b2)


def _luminance(hex_color: str) -> float:
    """计算 WCAG 相对亮度 (0.0 = 黑, 1.0 = 白)"""
    r, g, b = _hex_to_rgb(hex_color)

    def _linearize(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def _mix_hex(base: str, overlay: str, t: float) -> str:
    """在 base 与 overlay 之间线性混合（t=0 为 base，t=1 为 overlay）。"""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex_to_rgb(base)
    r2, g2, b2 = _hex_to_rgb(overlay)
    r = r1 * (1.0 - t) + r2 * t
    g = g1 * (1.0 - t) + g2 * t
    b = b1 * (1.0 - t) + b2 * t
    return _rgb_to_hex(r, g, b)


def polish_diff_highlight_colors(theme: Dict[str, Any]) -> tuple[str, str]:
    """润色差异高亮背景：删除区（error 色调）、新增区（success 色调），随主题背景与语义色混合。

    Returns:
        (bg_deleted, bg_added) 十六进制颜色
    """
    bg = theme.get("bg_secondary", theme.get("bg_color", "#252525"))
    err = theme.get("error_color", "#d32f2f")
    suc = theme.get("success_color", "#1a7f37")
    lum = _luminance(bg)
    if lum < 0.42:
        ratio = 0.36
    elif lum > 0.55:
        ratio = 0.15
    else:
        ratio = 0.24
    # 深色主题下语义色略提亮再叠，避免发灰、发暗
    if lum < 0.45:
        err_m = _lighten(err, 0.08)
        suc_m = _lighten(suc, 0.16)
    else:
        err_m = _lighten(err, 0.02)
        suc_m = _lighten(suc, 0.06)
    add_ratio = min(0.48, ratio + 0.06)
    return (
        _mix_hex(bg, err_m, ratio),
        _mix_hex(bg, suc_m, add_ratio),
    )


# ---------------------------------------------------------------------------
# 主题派生函数
# ---------------------------------------------------------------------------

def derive_theme(accent_color: str, bg_color: str) -> Dict[str, Any]:
    """根据强调色和背景色自动派生完整主题字典。

    通过 bg_color 的亮度自动判断深色/浅色变体，然后生成所有 ~30 个颜色键。
    """
    is_dark = _luminance(bg_color) < 0.5

    if is_dark:
        return {
            # 基础颜色
            'bg_color': bg_color,
            'bg_secondary': _darken(bg_color, 0.05),
            'border_color': _lighten(bg_color, 0.08),
            'shadow_color': (0, 0, 0, 100),
            # 文本颜色
            'text_primary': '#ffffff',
            'text_secondary': '#b0b0b0',
            'text_muted': '#888888',
            'text_placeholder': '#666666',
            # 强调色
            'accent_color': accent_color,
            'accent_hover': _lighten(accent_color, 0.10),
            'success_color': '#1a7f37',
            'warning_color': '#d29922',
            'error_color': '#ff6b6b',
            # 交互元素
            'button_bg': _lighten(bg_color, 0.08),
            'button_hover': _lighten(bg_color, 0.15),
            'button_active': _lighten(bg_color, 0.22),
            'input_bg': _darken(bg_color, 0.05),
            'input_border': _lighten(bg_color, 0.08),
            'input_focus': accent_color,
            # 滚动条
            'scrollbar_bg': bg_color,
            'scrollbar_handle': _lighten(bg_color, 0.22),
            'scrollbar_hover': _lighten(bg_color, 0.30),
            # 分隔器
            'splitter_color': _lighten(bg_color, 0.08),
            'splitter_hover': _lighten(bg_color, 0.22),
            # 原文/译文
            'original_bg': _darken(bg_color, 0.05),
            'original_text': '#aaaaaa',
            'result_text': '#ffffff',
            # 列表项
            'list_item_bg': _darken(bg_color, 0.05),
            'list_item_hover': _lighten(bg_color, 0.08),
            'list_item_selected': accent_color,
            # 分组框
            'group_title': accent_color,
            # 关闭按钮悬停
            'close_hover': '#ff6b6b',
        }
    else:
        return {
            # 基础颜色
            'bg_color': bg_color,
            'bg_secondary': _lighten(bg_color, 0.03),
            'border_color': _darken(bg_color, 0.10),
            'shadow_color': (0, 0, 0, 50),
            # 文本颜色
            'text_primary': '#333333',
            'text_secondary': '#666666',
            'text_muted': '#888888',
            'text_placeholder': '#aaaaaa',
            # 强调色
            'accent_color': accent_color,
            'accent_hover': _lighten(accent_color, 0.10),
            'success_color': '#1a7f37',
            'warning_color': '#d29922',
            'error_color': '#d32f2f',
            # 交互元素
            'button_bg': _darken(bg_color, 0.08),
            'button_hover': _darken(bg_color, 0.14),
            'button_active': _darken(bg_color, 0.20),
            'input_bg': _lighten(bg_color, 0.03),
            'input_border': _darken(bg_color, 0.10),
            'input_focus': accent_color,
            # 滚动条
            'scrollbar_bg': _darken(bg_color, 0.03),
            'scrollbar_handle': _darken(bg_color, 0.20),
            'scrollbar_hover': _darken(bg_color, 0.30),
            # 分隔器
            'splitter_color': _darken(bg_color, 0.10),
            'splitter_hover': _darken(bg_color, 0.14),
            # 原文/译文
            'original_bg': _darken(bg_color, 0.04),
            'original_text': '#555555',
            'result_text': '#333333',
            # 列表项
            'list_item_bg': _lighten(bg_color, 0.03),
            'list_item_hover': _darken(bg_color, 0.06),
            'list_item_selected': accent_color,
            # 分组框
            'group_title': accent_color,
            # 关闭按钮悬停
            'close_hover': '#ff6b6b',
        }


# ---------------------------------------------------------------------------
# 主题样式定义（保留原有手工调优的深色/浅色主题）
# ---------------------------------------------------------------------------

THEMES = {
    'dark': {
        # 基础颜色
        'bg_color': '#2d2d2d',
        'bg_secondary': '#252525',
        'border_color': '#3d3d3d',
        'shadow_color': (0, 0, 0, 100),

        # 文本颜色
        'text_primary': '#ffffff',
        'text_secondary': '#b0b0b0',
        'text_muted': '#888888',
        'text_placeholder': '#666666',

        # 强调色
        'accent_color': '#007AFF',     # 现代蓝
        'accent_hover': '#0A84FF',     # iOS 风格亮蓝
        'success_color': '#1a7f37',
        'warning_color': '#d29922',
        'error_color': '#ff6b6b',

        # 交互元素
        'button_bg': '#3d3d3d',
        'button_hover': '#4d4d4d',
        'button_active': '#5d5d5d',
        'input_bg': '#252525',
        'input_border': '#3d3d3d',
        'input_focus': '#007AFF',

        # 滚动条
        'scrollbar_bg': '#2d2d2d',
        'scrollbar_handle': '#5d5d5d',
        'scrollbar_hover': '#6d6d6d',

        # 分隔器
        'splitter_color': '#3d3d3d',
        'splitter_hover': '#5d5d5d',

        # 原文/译文
        'original_bg': '#252525',
        'original_text': '#aaaaaa',
        'result_text': '#ffffff',

        # 列表项
        'list_item_bg': '#252525',
        'list_item_hover': '#3d3d3d',
        'list_item_selected': '#007AFF',

        # 分组框
        'group_title': '#007AFF',

        # 关闭按钮悬停
        'close_hover': '#ff6b6b',
    },
    'light': {
        # 基础颜色
        'bg_color': '#f5f5f5',
        'bg_secondary': '#ffffff',
        'border_color': '#e0e0e0',
        'shadow_color': (0, 0, 0, 50),

        # 文本颜色
        'text_primary': '#333333',
        'text_secondary': '#666666',
        'text_muted': '#888888',
        'text_placeholder': '#aaaaaa',

        # 强调色
        'accent_color': '#007AFF',     # 现代蓝
        'accent_hover': '#0A84FF',     # iOS 风格亮蓝
        'success_color': '#1a7f37',
        'warning_color': '#d29922',
        'error_color': '#d32f2f',

        # 交互元素
        'button_bg': '#e0e0e0',
        'button_hover': '#d0d0d0',
        'button_active': '#c0c0c0',
        'input_bg': '#ffffff',
        'input_border': '#e0e0e0',
        'input_focus': '#007AFF',

        # 滚动条
        'scrollbar_bg': '#f0f0f0',
        'scrollbar_handle': '#c0c0c0',
        'scrollbar_hover': '#a0a0a0',

        # 分隔器
        'splitter_color': '#e0e0e0',
        'splitter_hover': '#d0d0d0',

        # 原文/译文
        'original_bg': '#ebebeb',
        'original_text': '#555555',
        'result_text': '#333333',

        # 列表项
        'list_item_bg': '#ffffff',
        'list_item_hover': '#e8e8e8',
        'list_item_selected': '#007AFF',

        # 分组框
        'group_title': '#007AFF',

        # 关闭按钮悬停
        'close_hover': '#ff6b6b',
    }
}

# ---------------------------------------------------------------------------
# 预置主题注册 (display_name, accent_color, bg_color)
# ---------------------------------------------------------------------------

_THEME_PRESETS = {
    'ocean_blue':   ('海洋蓝',   '#0078D4', '#1b2838'),
    'forest_green': ('森林绿',   '#2ea043', '#1a2b1a'),
    'royal_purple': ('皇家紫',   '#8b5cf6', '#1e1b2e'),
    'warm_orange':  ('暖橙',     '#f97316', '#2a1f14'),
    'rose_pink':    ('玫瑰粉',   '#e11d48', '#2a1520'),
    'mint_light':   ('薄荷浅色', '#10b981', '#f0fdf4'),
}

for _key, (_, _accent, _bg) in _THEME_PRESETS.items():
    THEMES[_key] = derive_theme(_accent, _bg)

# 主题显示名称映射（有序，用于设置界面）
THEME_DISPLAY_NAMES = OrderedDict([
    ('dark',         '深色'),
    ('light',        '浅色'),
    ('ocean_blue',   '海洋蓝'),
    ('forest_green', '森林绿'),
    ('royal_purple', '皇家紫'),
    ('warm_orange',  '暖橙'),
    ('rose_pink',    '玫瑰粉'),
    ('mint_light',   '薄荷浅色'),
    ('custom',       '自定义'),
])


# ---------------------------------------------------------------------------
# 配置读取辅助
# ---------------------------------------------------------------------------

def _get_config():
    """获取全局配置实例"""
    try:
        from ..config import get_config
        return get_config()
    except ImportError:
        from src.config import get_config
        return get_config()


def get_theme(theme_name: str = None) -> Dict[str, Any]:
    """获取主题配置

    Args:
        theme_name: 主题名称，如果为 None 则从配置读取。
                    支持所有预置主题名 + 'custom'（自定义主题）。

    Returns:
        主题字典
    """
    if theme_name is None:
        theme_name = _get_config().get('theme.popup_style', 'dark')

    if theme_name in THEMES:
        return THEMES[theme_name]
    elif theme_name == 'custom':
        config = _get_config()
        accent = config.get('theme.custom_accent', '#007AFF')
        bg = config.get('theme.custom_bg', '#2d2d2d')
        return derive_theme(accent, bg)
    else:
        return THEMES['dark']


def get_theme_name() -> str:
    """获取当前主题名称"""
    return _get_config().get('theme.popup_style', 'dark')


def is_dark_theme() -> bool:
    """判断是否为深色主题（基于当前主题背景色亮度）"""
    theme = get_theme()
    return _luminance(theme['bg_color']) < 0.5


def focus_ring_color(theme: Dict[str, Any] = None) -> str:
    """焦点框颜色：固定跟随强调色（原来的蓝色），不可自定义。

    输入框/译文框自绘描边与各处 QSS :focus 边框（含下拉框）共用此值。
    """
    t = theme if theme is not None else get_theme()
    return t['accent_color']


# 常用样式模板
def _with_alpha(color: str, alpha: float) -> str:
    """把主题色转成带透明度的 rgba() 字符串（alpha 0.0~1.0）。

    支持 #RGB / #RRGGBB / #RRGGBBAA 与 rgb()/rgba() 输入；
    alpha>=1 时原样返回，保证既有调用零变化。
    """
    if alpha >= 1.0:
        return color
    alpha = max(0.0, min(1.0, float(alpha)))
    c = (color or '').strip()
    if c.startswith('#'):
        h = c.lstrip('#')
        if len(h) == 3:
            h = ''.join(ch * 2 for ch in h)
        if len(h) in (6, 8):
            r = int(h[0:2], 16)
            g = int(h[2:4], 16)
            b = int(h[4:6], 16)
            base_a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
            return f'rgba({r}, {g}, {b}, {base_a * alpha:.3f})'
    if c.startswith('rgb'):
        inner = c[c.index('(') + 1:c.rindex(')')]
        parts = [p.strip() for p in inner.split(',')]
        if len(parts) >= 3:
            base_a = float(parts[3]) if len(parts) > 3 else 1.0
            return f'rgba({parts[0]}, {parts[1]}, {parts[2]}, {base_a * alpha:.3f})'
    return c


def contrast_text_on(bg_color: str, white_min_ratio: float = 3.5) -> str:
    """给定背景色，返回看得清的前景色（用于列表选中项等强调色底上的文字）。

    规则：白字对比度达到 white_min_ratio 就保留白字（维持既有观感），
    否则改用深色字。这样浅色/高亮强调色（薄荷绿 #10b981 白字仅 2.54:1、
    暖橙 #f97316 仅 2.80:1）不会再出现「白字糊在浅底上」的问题，
    而深蓝/玫红等本来就够深的强调色仍保持白字不变。

    自定义主题的任意强调色同样适用。
    """
    bg = (bg_color or '').strip()
    if not bg.startswith('#'):
        return '#ffffff'
    try:
        lum = _luminance(bg)
    except (ValueError, IndexError):
        return '#ffffff'

    def _ratio(l1: float, l2: float) -> float:
        hi, lo = max(l1, l2), min(l1, l2)
        return (hi + 0.05) / (lo + 0.05)

    white_ratio = _ratio(1.0, lum)
    if white_ratio >= white_min_ratio:
        return '#ffffff'
    dark = '#1a1a1a'
    dark_ratio = _ratio(_luminance(dark), lum)
    return dark if dark_ratio > white_ratio else '#ffffff'


def get_scrollbar_style(theme: Dict[str, Any], alpha: float = 1.0) -> str:
    """获取滚动条样式。

    alpha: 整体透明度系数（0.0~1.0），用于滚动条淡入淡出；
    默认 1.0 与历史行为完全一致。宽度占位始终 8px 不变。
    """
    sb_bg = _with_alpha(theme['scrollbar_bg'], alpha)
    sb_handle = _with_alpha(theme['scrollbar_handle'], alpha)
    sb_hover = _with_alpha(theme['scrollbar_hover'], alpha)
    return f"""
        QScrollBar:vertical {{
            background-color: {sb_bg};
            width: 8px;
            border-radius: {R_SMALL}px;
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background-color: {sb_handle};
            border-radius: {pill(8)}px;
            min-height: 20px;
            border: none;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: {sb_hover};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
            background-color: transparent;
            border: none;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background-color: transparent;
            border: none;
        }}
        QScrollBar:horizontal {{
            background-color: {sb_bg};
            height: 8px;
            border-radius: {R_SMALL}px;
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:horizontal {{
            background-color: {sb_handle};
            border-radius: {pill(8)}px;
            min-width: 20px;
            border: none;
        }}
        QScrollBar::handle:horizontal:hover {{
            background-color: {sb_hover};
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
            background-color: transparent;
            border: none;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background-color: transparent;
            border: none;
        }}
    """


def get_splitter_style(theme: Dict[str, Any]) -> str:
    """分隔条样式：与翻译窗口一致的主题色；纵向手柄（左右分栏）与横向手柄（上下分栏）分别指定宽高。"""
    c = theme["splitter_color"]
    h = theme["splitter_hover"]
    a = theme["button_active"]
    return f"""
        QSplitter::handle:horizontal {{
            background-color: {c};
            width: 6px;
            margin: 0px 2px;
            border-radius: {pill(6)}px;
        }}
        QSplitter::handle:horizontal:hover {{
            background-color: {h};
        }}
        QSplitter::handle:horizontal:pressed {{
            background-color: {a};
        }}
        QSplitter::handle:vertical {{
            background-color: {c};
            height: 6px;
            margin: 2px 0px;
            border-radius: {pill(6)}px;
        }}
        QSplitter::handle:vertical:hover {{
            background-color: {h};
        }}
        QSplitter::handle:vertical:pressed {{
            background-color: {a};
        }}
    """


def get_list_style(theme: Dict[str, Any]) -> str:
    """获取列表样式"""
    return f"""
        QListWidget {{
            background-color: {theme['list_item_bg']};
            border: 1px solid {theme['border_color']};
            border-radius: {R_SMALL}px;
            color: {theme['text_primary']};
            font-size: {TYPE_BODY}px;
            padding: 4px;
        }}
        QListWidget::item {{
            padding: 8px;
            border-radius: {R_SMALL}px;
            margin: 2px;
        }}
        QListWidget::item:selected {{
            background-color: {theme['list_item_selected']};
            color: {contrast_text_on(theme['list_item_selected'])};
        }}
        QListWidget::item:hover:!selected {{
            background-color: {theme['list_item_hover']};
        }}
        {get_scrollbar_style(theme)}
    """


def get_menu_style(theme: Dict[str, Any]) -> str:
    """获取菜单样式"""
    return f"""
        QMenu {{
            background-color: {theme['bg_color']};
            border: 1px solid {theme['border_color']};
            border-radius: {R_CARD}px;
            padding: 8px 4px;
        }}
        QMenu::item {{
            color: {theme['text_primary']};
            padding: 8px 24px 8px 8px;
            font-size: {TYPE_BODY}px;
            border-radius: {R_CTRL}px;
            margin: 2px 4px;
        }}
        QMenu::item:selected {{
            background-color: {theme['accent_color']};
            color: {contrast_text_on(theme['accent_color'])};
            border-radius: {R_CTRL}px;
        }}
        QMenu::item:disabled {{
            color: {theme['text_muted']};
        }}
        QMenu::separator {{
            height: 1px;
            background-color: {theme['border_color']};
            margin: 6px 12px;
        }}
        QMenu::icon {{
            padding-left: 8px;
        }}
    """


def get_combobox_style(theme: Dict[str, Any]) -> str:
    """获取下拉框样式"""
    return f"""
        QComboBox {{
            background-color: {theme['input_bg']};
            color: {theme['text_primary']};
            border: 1px solid {theme['input_border']};
            border-radius: {R_SMALL}px;
            padding: 6px 12px;
            font-size: {TYPE_BODY}px;
            outline: none;
        }}
        QComboBox:focus {{
            outline: none;
            border-color: {theme['accent_color']};
        }}
        QComboBox:hover {{
            border-color: {theme['accent_color']};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 20px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {theme['bg_color']};
            color: {theme['text_primary']};
            selection-background-color: {theme['accent_color']};
            selection-color: {contrast_text_on(theme['accent_color'])};
            border: 1px solid {theme['border_color']};
            outline: none;
        }}
        QComboBox QAbstractItemView::item {{
            border: none;
            padding: 2px;
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {theme['button_hover']};
            color: {theme['text_primary']};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {theme['accent_color']};
            color: {contrast_text_on(theme['accent_color'])};
        }}
    """


def get_lineedit_style(theme: Dict[str, Any]) -> str:
    """获取输入框样式"""
    return f"""
        QLineEdit {{
            background-color: {theme['input_bg']};
            border: 1px solid {theme['input_border']};
            border-radius: {R_SMALL}px;
            padding: 6px 12px;
            color: {theme['text_primary']};
            font-size: {TYPE_BODY}px;
        }}
        QLineEdit:focus {{
            border-color: {theme['input_focus']};
        }}
    """


def get_checkbox_style(theme: Dict[str, Any]) -> str:
    """获取复选框样式 - 使用图标而非默认指示器"""
    return f"""
        QCheckBox {{
            color: {theme['text_primary']};
            font-size: {TYPE_BODY}px;
            spacing: 8px;
            /* 指示器宽度为 0 后，Qt 仍在图标前保留 spacing(8px)，用负 margin 抵消，
               让图标与下方内容左对齐 */
            margin-left: -8px;
        }}
        QCheckBox::indicator {{
            width: 0px;
            height: 0px;
            margin: 0px;
            padding: 0px;
            border: none;
        }}
    """


def get_spinbox_style(theme: Dict[str, Any]) -> str:
    """获取数字输入框(SpinBox)样式 - 按钮部分样式"""
    return f"""
        QSpinBox {{
            background-color: {theme['input_bg']};
            border: 1px solid {theme['input_border']};
            border-radius: {R_CTRL}px;
            padding: 4px 8px;
            padding-right: 32px;
            color: {theme['text_primary']};
            font-size: {TYPE_BODY}px;
        }}
        QSpinBox:focus {{
            border-color: {theme['accent_color']};
        }}
        QSpinBox::up-button {{
            subcontrol-origin: border;
            subcontrol-position: right top;
            width: 24px;
            height: 14px;
            border: none;
            border-top-right-radius: 5px;
            border-left: 1px solid {theme['input_border']};
            background-color: transparent;
        }}
        QSpinBox::up-button:hover {{
            background-color: {theme['button_hover']};
        }}
        QSpinBox::up-button:pressed {{
            background-color: {theme['accent_color']};
        }}
        QSpinBox::down-button {{
            subcontrol-origin: border;
            subcontrol-position: right bottom;
            width: 24px;
            height: 14px;
            border: none;
            border-bottom-right-radius: 5px;
            border-left: 1px solid {theme['input_border']};
            background-color: transparent;
        }}
        QSpinBox::down-button:hover {{
            background-color: {theme['button_hover']};
        }}
        QSpinBox::down-button:pressed {{
            background-color: {theme['accent_color']};
        }}
    """


def get_hidden_scrollbar_style(theme: Dict[str, Any]) -> str:
    """获取隐藏滚动条的样式（用于流式输出时）。

    仅把滚动条组件透明化、保持与 get_scrollbar_style 相同的宽度占位，
    不把宽度设为 0：滚动条出现/消失会引起视口宽度变化→文本重排，
    重排后底部截断行的渲染缓存可能残留（同设置窗口滚动区修复模式）。
    """
    return f"""
        QScrollBar:vertical {{
            background-color: transparent;
            width: 8px;
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background-color: transparent;
            border: none;
            min-height: 20px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
            background-color: transparent;
            border: none;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background-color: transparent;
            border: none;
        }}
        QScrollBar:horizontal {{
            background-color: transparent;
            height: 8px;
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:horizontal {{
            background-color: transparent;
            border: none;
            min-width: 20px;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
            background-color: transparent;
            border: none;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background-color: transparent;
            border: none;
        }}
    """


# ---------------------------------------------------------------------------
# 主题变更信号管理器
# ---------------------------------------------------------------------------

from PyQt6.QtCore import QObject, pyqtSignal
from typing import Optional


class ThemeManager(QObject):
    """主题变更信号管理器（单例）
    
    各窗口通过 connect theme_changed 信号来自动响应主题切换，
    无需在 SettingsDialog 中手动枚举每个窗口。
    """
    theme_changed = pyqtSignal()
    
    _instance: Optional['ThemeManager'] = None
    
    @classmethod
    def instance(cls) -> 'ThemeManager':
        if cls._instance is None:
            cls._instance = ThemeManager()
        return cls._instance
    
    def notify_theme_changed(self):
        """发射主题变更信号"""
        self.theme_changed.emit()


def get_theme_manager() -> ThemeManager:
    """获取全局主题管理器"""
    return ThemeManager.instance()


# ---------------------------------------------------------------------------
# 设计代币：圆角 / 阴影 / 字号 / 间距 —— 全库唯一来源
# ---------------------------------------------------------------------------
# 圆角六档：指示条 / 小控件 / 标准控件 / 卡片容器 / 窗体弹窗 / pill(动态)。
# 历史上散落的 5(≡6)、12(≡10)、11/14/15(=高/2 的 pill)、3/4 handle(=宽/2)
# 已全部收敛到下列代币，禁止再写裸数字。
R_IND = 1     # 细指示条 / 进度条
R_SMALL = 4   # 小控件 / 图标按钮 / tooltip / 宽滚动条 handle
R_CTRL = 6    # 标准控件 / 按钮 / 输入框 / 菜单项
R_CARD = 8    # 卡片 / 容器 / 菜单外框
R_WIN = 10    # 窗体内容框 / 弹窗 / 气泡


def pill(size: float) -> float:
    """pill 圆角 = 尺寸/2。size 传设计高度(按钮)或宽度(滚动条/把手)。"""
    return size / 2.0


# 字号刻度（micro/caption/body/title/head/subhead/display）
TYPE_MICRO = 11
TYPE_CAPTION = 12
TYPE_BODY = 13
TYPE_TITLE = 14
TYPE_HEAD = 16
TYPE_SUBHEAD = 18
TYPE_DISPLAY = 20
SPACE = 4  # 间距网格单位（padding 一律偶数、优先 4 的倍数）


# 阴影三档 elevation：(blur, offsetY, alpha 系数)。颜色一律取 theme['shadow_color']，
# 禁止硬编码纯黑——暗色主题下硬黑阴影发脏。
SHADOW_LEVELS = {
    'low': (8, 2, 0.6),    # toast / 轻浮层
    'mid': (15, 2, 1.0),   # 主窗 / 二级窗
    'high': (20, 4, 1.0),  # 弹窗 / 单词卡 / 提醒
}


def apply_shadow(widget, theme: Dict[str, Any], level: str = 'mid'):
    """给 widget 挂统一 elevation 阴影，返回 effect 便于后续调整。"""
    from PyQt6.QtWidgets import QGraphicsDropShadowEffect
    from PyQt6.QtGui import QColor
    blur, dy, k = SHADOW_LEVELS[level]
    r, g, b, a = theme['shadow_color']
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(QColor(r, g, b, int(a * k)))
    widget.setGraphicsEffect(eff)
    return eff


def apply_placeholder_palette(theme: Dict[str, Any]) -> None:
    """把 text_placeholder 代币接进全局 QPalette（占位符颜色唯一来源）。

    QSS 无法表达占位符色；此前该代币定义了却从未被使用，暗色下占位符
    对比度听天由命。改 app palette 的 PlaceholderText role 全控件继承。
    """
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QPalette, QColor
    app = QApplication.instance()
    if app is None:
        return
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText,
                 QColor(theme['text_placeholder']))
    app.setPalette(pal)