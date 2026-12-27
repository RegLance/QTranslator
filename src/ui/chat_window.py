"""AI 对话窗口 - QTranslator

独立于翻译窗口的对话窗口（类似豆包 / Cherry Studio 的划词「AI 对话」入口）：
- 左侧会话列表：可新建 / 重命名 / 删除对话 session
- 会话上下文与 session 全部保存在本地（ChatStore → chat_sessions.json）
- 支持激活 Skill（SKILL.md 正文注入系统提示词）
- 支持 MCP 工具调用（官方 mcp SDK，工具在后台由 MCPClientManager 托管）
"""
try:
    from ..utils.i18n import t
except ImportError:
    from src.utils.i18n import t

import html
try:
    from ..utils import theme as _T
except ImportError:
    from src.utils import theme as _T
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import (Qt, QPoint, QRect, QThread, pyqtSignal, QTimer,
                          QEvent, QEasingCurve, QTimeLine, QSize)
try:
    from .anim_clock import (TICK_MS as _ANIM_TICK_MS, hold_timer_resolution,
                             release_timer_resolution)
except ImportError:
    from src.ui.anim_clock import (TICK_MS as _ANIM_TICK_MS, hold_timer_resolution,
                                   release_timer_resolution)
from PyQt6.QtGui import (QCursor, QIcon, QPainter, QPen, QColor,
                         QPainterPath, QImage, QPixmap)
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QTextBrowser, QPlainTextEdit, QMenu, QFrame,
    QToolButton, QInputDialog, QSplitter, QSplitterHandle, QStyle, QLineEdit,
    QStyledItemDelegate, QStyleOptionViewItem, QMessageBox, QCheckBox,
    QScrollBar, QScrollArea, QAbstractButton, QAbstractSlider,
    QAbstractScrollArea, QSizePolicy, QFileDialog, QAbstractItemView,
)
try:
    from .animated_button import AnimatedButton
except ImportError:
    from src.ui.animated_button import AnimatedButton
try:
    from .list_anim import fade_remove_row
except ImportError:
    from src.ui.list_anim import fade_remove_row

try:
    from .chat_images import (
        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
        exec_preview_with_fade,
        MAX_ATTACHMENTS, build_content, content_text, content_image_count,
        estimate_content_tokens, message_images, has_images_in,
        save_attachment, load_image, image_error_hint, make_attach_icon,
        BUBBLE_THUMB_MAX,
    )
except ImportError:
    from src.ui.chat_images import (
        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
        exec_preview_with_fade,
        MAX_ATTACHMENTS, build_content, content_text, content_image_count,
        estimate_content_tokens, message_images, has_images_in,
        save_attachment, load_image, image_error_hint, make_attach_icon,
        BUBBLE_THUMB_MAX,
    )

try:
    from ..config import get_config, APP_NAME
    from ..utils.logger import log_info, log_error, log_debug
    from ..utils.theme import get_theme
    from ..core.chat_store import get_chat_store
    from ..core.skills import get_skill_manager
    from ..core.skill_tools import get_skill_local_tools
    from ..core.mcp_client import get_mcp_manager, MCPToolInfo
except ImportError:
    from src.config import get_config, APP_NAME
    from src.utils.logger import log_info, log_error, log_debug
    from src.utils.theme import get_theme


def _chat_sb_builder(width: int):
    """chat 滚动条 QSS 的 alpha 版（供 scroll_fade 闲时淡显隐）。
    配色/圆角与翻译窗 get_scrollbar_style 同套：圆角轨道 + pill 把手。"""
    def build(th, a):
        track = _T._with_alpha(th['scrollbar_bg'], a)
        handle = _T._with_alpha(th['scrollbar_handle'], a)
        hover = _T._with_alpha(th['scrollbar_hover'], a)
        return f"""
            QScrollBar:vertical {{ background-color: {track}; width: {width}px; border-radius: {_T.R_SMALL}px; border: none; margin: 0px; }}
            QScrollBar::handle:vertical {{ background-color: {handle}; border-radius: {_T.pill(width)}px; min-height: 20px; border: none; }}
            QScrollBar::handle:vertical:hover {{ background-color: {hover}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; background: transparent; border: none; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """
    return build
    from src.core.chat_store import get_chat_store
    from src.core.skills import get_skill_manager
    from src.core.skill_tools import get_skill_local_tools
    from src.core.mcp_client import get_mcp_manager, MCPToolInfo

BASE_SYSTEM_PROMPT = (
    "你是 QTranslator 内置的 AI 助手，可以回答用户基于划词内容或自由输入的问题。"
    "请使用与用户相同的语言回答，回答简洁清晰，必要时使用 Markdown 格式。"
)

MAX_TOOL_ROUNDS = 5  # MCP 工具调用最大轮数，防止死循环


# ── Markdown -> Qt 富文本（Qt 仅支持 HTML 子集：
# https://doc.qt.io/qt-6/richtext-html-subset.html）──
_RE_HEADING = re.compile(r'^(#{1,4})\s+(.+)$')
_RE_HR = re.compile(r'^(-{3,}|\*{3,}|_{3,})$')
_RE_QUOTE = re.compile(r'^>\s?(.*)$')
_RE_UL = re.compile(r'^[-*+]\s+(.+)$')
_RE_OL = re.compile(r'^\d+[.)]\s+(.+)$')
_RE_TABLE_SEP_CELL = re.compile(r'^:?-+:?$')
_RE_INLINE_CODE = re.compile(r'`([^`\n]+)`')
_RE_LINK = re.compile(r'\[([^\]]+)\]\(([^)\s]+)\)')
_RE_BOLD = re.compile(r'\*\*(.+?)\*\*')
_RE_ITALIC = re.compile(r'\*([^\s*](?:[^*\n]*?[^\s*])?)\*')
_RE_STRIKE = re.compile(r'~~(.+?)~~')


def _inline_md(text: str) -> str:
    """行内 Markdown：链接/加粗/斜体/删除线/行内代码（入参须已 html 转义）"""
    codes: List[str] = []

    def _keep_code(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    text = _RE_INLINE_CODE.sub(_keep_code, text)
    text = _RE_LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', text)
    text = _RE_BOLD.sub(r'<b>\1</b>', text)
    text = _RE_ITALIC.sub(r'<i>\1</i>', text)
    text = _RE_STRIKE.sub(r'<s>\1</s>', text)
    for i, code in enumerate(codes):
        text = text.replace(
            f"\x00{i}\x00",
            f'<span style="font-family: Consolas, monospace; '
            f'background-color: rgba(128, 128, 128, 0.22);">{code}</span>')
    return text


def _blocks_to_html(text: str, keep_blanks: bool = False) -> str:
    """块级 Markdown：标题/列表/引用/表格/分隔线，其余按段落。
    F 排版精修：标题按七档字号刻度分级 + 上下留白、段落间段后距、列表项
    间距、引用缩进灰字、表头淡底加粗——配色全走 get_theme()（7 主题自适应）。
    keep_blanks=True（思考框）保持逐行 <br> 与忠实空行，不做段落化，
    确保流式纯文本 ↔ 定稿富文本逐行一致、切换不跳变。"""
    _th = get_theme()
    _c1 = _th['text_primary']
    _c2 = _th['text_secondary']
    _bd = _th['border_color']
    _bg2 = _th['bg_secondary']
    # 标题分级（_RE_HEADING 只认 1~4 级）：字号取自七档刻度，不写裸数字
    _h_px = {1: _T.TYPE_DISPLAY, 2: _T.TYPE_SUBHEAD,
             3: _T.TYPE_HEAD, 4: _T.TYPE_TITLE}
    parts: List[str] = []
    para: List[str] = []
    list_tag = ''

    def flush_para():
        if para:
            if keep_blanks:
                parts.append('<br>'.join(para))
            else:
                # 段落化 + 段后距：取代裸 <br> 拼接的「行行紧贴」
                parts.append('<p style="margin:0 0 8px 0;">'
                             + '<br>'.join(para) + '</p>')
            para.clear()

    def close_list():
        nonlocal list_tag
        if list_tag:
            parts.append(f'</{list_tag}>')
            list_tag = ''

    lines = text.split('\n')
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()

        if not stripped:
            flush_para()
            close_list()
            if keep_blanks:
                # 忠实保留空行：段落间 k 个空行 = k+1 个换行（含前行结尾的
                # 换行）；段首/段尾 k 个空行 = k 个换行。原实现每段间断恒定
                # 少 1 个换行，空行被吞，定稿纯文本→富文本切换时内容缩短、
                # 整段文字上跳
                j = i
                while j < len(lines) and not lines[j].strip():
                    j += 1
                _middle = bool(parts) and j < len(lines)
                parts.append('<br>' * (j - i + (1 if _middle else 0)))
                i = j
            else:
                if keep_blanks:
                    parts.append('<br>')
                # 段落化后段距由 <p> 段后距承担，空行不再补 <br>（否则双倍距）
                i += 1
            continue

        m = _RE_HEADING.match(stripped)
        if m:
            flush_para()
            close_list()
            lv = len(m.group(1))
            parts.append(
                f'<h{lv} style="margin:12px 0 6px 0;font-size:{_h_px[lv]}px;'
                f'font-weight:600;color:{_c1};">'
                f'{_inline_md(html.escape(m.group(2)))}</h{lv}>')
            i += 1
            continue

        if _RE_HR.match(stripped):
            flush_para()
            close_list()
            parts.append(f'<hr style="color:{_bd};">')
            i += 1
            continue

        m = _RE_QUOTE.match(stripped)
        if m:
            flush_para()
            close_list()
            parts.append(
                f'<blockquote style="margin:6px 0 8px 12px;color:{_c2};">'
                f'{_inline_md(html.escape(m.group(1)))}</blockquote>')
            i += 1
            continue

        # 表格：连续以 | 开头的行（首行为表头，|---| 分隔行跳过）
        if stripped.startswith('|') and i + 1 < len(lines) \
                and lines[i + 1].strip().startswith('|'):
            flush_para()
            close_list()
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(lines[i].strip())
                i += 1
            tbl = ['<table border="1" cellspacing="0" cellpadding="6" '
                   'style="margin:6px 0;">']
            for r_i, r in enumerate(rows):
                cells = [c.strip() for c in r.strip('|').split('|')]
                if all(_RE_TABLE_SEP_CELL.match(c) for c in cells if c):
                    continue
                if r_i == 0:
                    # 表头淡底加粗，与数据行拉开层次（F 排版）
                    tbl.append('<tr>' + ''.join(
                        f'<th bgcolor="{_bd}" style="font-weight:600;">'
                        f'{_inline_md(html.escape(c))}</th>' for c in cells
                    ) + '</tr>')
                else:
                    tbl.append('<tr>' + ''.join(
                        f'<td>{_inline_md(html.escape(c))}</td>' for c in cells
                    ) + '</tr>')
            tbl.append('</table>')
            parts.append(''.join(tbl))
            continue

        m = _RE_UL.match(stripped)
        if m:
            flush_para()
            if list_tag != 'ul':
                close_list()
                parts.append('<ul style="margin:4px 0 8px 0;">')
                list_tag = 'ul'
            parts.append(f'<li style="margin:0 0 4px 0;">'
                         f'{_inline_md(html.escape(m.group(1)))}</li>')
            i += 1
            continue

        m = _RE_OL.match(stripped)
        if m:
            flush_para()
            if list_tag != 'ol':
                close_list()
                parts.append('<ol style="margin:4px 0 8px 0;">')
                list_tag = 'ol'
            parts.append(f'<li style="margin:0 0 4px 0;">'
                         f'{_inline_md(html.escape(m.group(1)))}</li>')
            i += 1
            continue

        if list_tag:
            close_list()
        para.append(_inline_md(html.escape(lines[i])))
        i += 1

    flush_para()
    close_list()
    return ''.join(parts)


def _cap_code_lines(text: str, cap: int = 60):
    """超长代码块折叠：每个 ``` 围栏只保留前 cap 行，返回 (折叠后文本, 折叠行数)。
    200 行代码的 QTextDocument 布局一次 ~160ms（会话点击卡顿根因）；
    首屏只布局 cap 行，其余由「展开」按钮按需付出代价。"""
    out = []
    in_fence = False
    n = 0
    hidden = 0
    total = 0
    for ln in text.split('\n'):
        if ln.strip().startswith('```'):
            if in_fence and hidden:
                out.append(f'… 已折叠 {hidden} 行')
                total += hidden
            in_fence = not in_fence
            n = 0
            hidden = 0
            out.append(ln)
            continue
        if in_fence:
            n += 1
            if n <= cap:
                out.append(ln)
            else:
                hidden += 1
        else:
            out.append(ln)
    if hidden:
        out.append(f'… 已折叠 {hidden} 行')
        total += hidden
    return '\n'.join(out), total


def _code_header_html(lang: str, href: str = '') -> str:
    """E 代码块抬头条（mac 窗口味）：红黄绿三点 + 语言名左、复制右。
    QLabel 富文本不能嵌按钮，用单行两格表格承载；复制仍是 copycode: 锚点，
    点击后就地变 ✓。href 为空（流式期）只留三点+语言名，不留点不动的死链接；
    抬头常驻使流式↔定稿高度一致，不因补锚点而跳一下。
    注：Qt 富文本不认 border-radius / padding（实测），内边距靠 cellpadding。"""
    th = get_theme()
    _c2 = th['text_secondary']
    # 抬头与代码体同属一张卡：抬头比代码体略深一档，做出「标题栏」层次
    _bd = th['border_color']
    _bg = (_T._darken(_bd, 0.05) if _T._luminance(_bd) > 0.5
           else _T._lighten(_bd, 0.06))
    _fs = _T.TYPE_CAPTION
    name = html.escape(lang) if lang else t('代码')
    # macOS 交通灯三色（语义固定色，不随主题变，深浅色下都辨识）
    # 三点用 caption 字号：跟语言名/复制同高，抬头行高不被正文 15px 撑高
    dots = (f'<span style="font-size:{_fs}px;">'
            '<span style="color:#FF5F57;">&#9679;</span>&nbsp;'
            '<span style="color:#FEBC2E;">&#9679;</span>&nbsp;'
            '<span style="color:#28C840;">&#9679;</span></span>')
    left = (f'{dots}&nbsp;&nbsp;<span style="color:{_c2};'
            f'font-size:{_fs}px;">{name}</span>')
    right = ''
    if href:
        right = (f'<a href="{href}" style="color:{th["accent_color"]};'
                 f'text-decoration:none;font-size:{_fs}px;">{t("复制代码")}</a>')
    else:
        # 流式期占位：与锚点同字号的空格，抬头行高与定稿一致（不跳 12px）
        right = f'<span style="font-size:{_fs}px;">&nbsp;</span>'
    return (
        f'<table width="100%" cellspacing="0" cellpadding="2" bgcolor="{_bg}" '
        f'style="margin:0;">'
        # 单元格自身也设 caption 字号：否则继承气泡正文 15px，行盒被撑高、
        # 12px 的三点/文字坐在基线上 → 抬头偏高且上方留白多
        f'<tr><td style="font-size:{_fs}px;">{left}</td>'
        f'<td style="font-size:{_fs}px;">'
        f'<p style="text-align:right;margin:0;">{right}</p></td>'
        f'</tr></table>')


def _format_content(text: str, keep_blanks: bool = False,
                    code_copy: bool = True) -> str:
    """Markdown → Qt 富文本 HTML：代码块 / 标题 / 列表 / 引用 / 表格 / 行内样式；
    keep_blanks=True 时忠实保留段落间空行（思考框定稿与流式纯文本逐行一致）；
    code_copy=False 用于流式高频更新（该阶段 QLabel 禁交互，链接点不动，
    不留死按钮；定稿后恢复）"""
    segments = text.split('```')
    parts = []
    for idx, seg in enumerate(segments):
        if idx % 2 == 0:
            parts.append(_blocks_to_html(seg, keep_blanks))
        else:
            # 语言名只认 fence 的 info string（```python 的 python）：split
            # 后 odd 段若不以换行开头即带 info；裸 ``` 的首行是代码本体，
            # 旧版「首行短就当语言吃掉」会把 x=1 这类代码误显示成抬头语言
            # 且少一行代码（review P2-4）
            _has_info = bool(seg) and not seg.startswith('\n')
            seg2 = seg.strip('\n')
            lines = seg2.split('\n') if seg2 else []
            lang = ''
            if _has_info and lines and lines[0].strip():
                _tok = lines[0].strip().split()[0]
                if len(_tok) <= 20:
                    lang = _tok
                    lines = lines[1:]
            # white-space: pre-wrap 保留代码换行缩进，超宽行在气泡内自动折行；
            # 裸 <pre> 按单行布局，超出气泡宽度的部分会在右缘被裁掉（回复被截断）
            code = chr(10).join(lines)
            # 抬头条：语言名左 + 「复制代码」锚点右（copycode: 协议承载代码本体）
            _href = ''
            if code_copy:
                from urllib.parse import quote
                _href = 'copycode:' + quote(code, safe='')
            head = _code_header_html(lang, _href)
            # 代码体底色/等宽字体走内联样式：Qt QSS 选择器管不到富文本
            # 子元素（#bubbleAssistant pre 那条实测不生效），内联才真上色
            _code_bg = get_theme()['border_color']
            # 代码体也装进单格表格：富文本不认 pre 的 padding，靠 cellpadding
            # 才有内边距（否则代码贴着灰底边缘，观感「原始」）
            parts.append(
                head
                + f'<table width="100%" cellspacing="0" cellpadding="8" '
                  f'bgcolor="{_code_bg}" style="margin:0;"><tr><td>'
                  '<pre style="white-space: pre-wrap; margin:0; '
                  'font-family: Consolas, monospace;">'
                + html.escape(code) + '</pre></td></tr></table>'
            )
    return ''.join(parts)


# ── 上下文压缩策略 ──
# 移植开源方案：LangChain 的 ConversationSummaryBufferMemory（MIT 许可）摘要缓冲模式：
# 最近的消息原文保留，较早的消息被滚动摘要压缩。
# token 计数优先用 OpenAI 开源的 tiktoken（已安装时），否则退化为 CJK 启发式估算。
CONTEXT_USAGE_RATIO = 0.7   # 上下文超过约 70% 模型窗口时触发压缩


def _split_think_tags(text: str):
    """把 <think>...</think> 内嵌思考拆成 (思考, 正文)。

    MiniMax 等模型不走 reasoning_content 字段，而是把思考以 <think> 标签
    形式混在正文里返回——不拆分的话标签会原样显示给用户。
    支持多段 think；未闭合的 <think> 视为其后全部是思考。
    无标签时返回 ('', 原文)。"""
    if not text or '<think>' not in text.lower():
        return '', text
    lower = text.lower()
    parts = []
    reasons = []
    pos = 0
    n = len(text)
    while pos < n:
        i = lower.find('<think>', pos)
        if i < 0:
            parts.append(text[pos:])
            break
        parts.append(text[pos:i])
        j = lower.find('</think>', i + 7)
        if j < 0:
            reasons.append(text[i + 7:])
            break
        reasons.append(text[i + 7:j])
        pos = j + 8
    return '\n'.join(r.strip() for r in reasons if r.strip()), \
        ''.join(parts).strip()
KEEP_RECENT_RATIO = 0.5     # 压缩后最近消息保留约 50% 窗口预算
MIN_KEEP_RECENT = 4         # 最近至少保留 4 条消息不参与摘要
SUMMARY_PROMPT = (
    "你是对话归档员。请把下面的对话历史压缩成一段简洁、完整的摘要，"
    "保留关键事实、决定、用户需求与未完成事项，"
    "使用与对话相同的语言，只输出摘要本身。"
)

_tiktoken_enc = None
_tiktoken_tried = False


def estimate_tokens(text: str) -> int:
    """token 估算：优先 tiktoken（cl100k_base），否则 CJK≈1 token/字、其它≈4 字符/token"""
    global _tiktoken_enc, _tiktoken_tried
    if not text:
        return 0
    if not _tiktoken_tried:
        _tiktoken_tried = True
        try:
            import tiktoken
            _tiktoken_enc = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _tiktoken_enc = None
    if _tiktoken_enc is not None:
        try:
            return len(_tiktoken_enc.encode(text))
        except Exception:
            pass
    cjk = sum(1 for c in text
              if '\u4e00' <= c <= '\u9fff' or '\u3000' <= c <= '\u303f'
              or '\u3040' <= c <= '\u30ff' or '\uac00' <= c <= '\ud7af')
    return cjk + (len(text) - cjk + 3) // 4


def _estimate_api_tokens(messages: List[Dict[str, Any]]) -> int:
    """估算上下文 token：图片按固定成本计，绝不把 base64 当文本估算"""
    return sum(estimate_content_tokens(m.get('content'), estimate_tokens) + 4
               for m in messages)


class ChatWorker(QThread):
    """对话请求后台线程（上下文压缩 / 流式输出 / MCP 工具调用循环）"""

    chunk = pyqtSignal(str)          # 流式文本片段
    reasoning_chunk = pyqtSignal(str)  # 思考模型的思考内容片段（reasoning_content）
    tool_info = pyqtSignal(str)      # MCP 工具调用过程提示
    confirm_request = pyqtSignal(str, str)  # 技能脚本执行确认请求（技能名, 描述）
    finished_ok = pyqtSignal(str, str)  # 完成，(完整文本, 完整思考内容)
    failed = pyqtSignal(str)         # 失败，错误信息
    context_compressed = pyqtSignal(str, str, int)  # (session_id, 新摘要, 覆盖条数)

    def __init__(self, session_id: str, system_prompt: str,
                 history: List[Dict[str, str]], summary: str, summary_count: int,
                 model: str, client_kwargs: Dict[str, Any], context_limit: int,
                 tools: Optional[List[MCPToolInfo]] = None,
                 skill_tools=None):
        super().__init__()
        self._session_id = session_id
        self._system_prompt = system_prompt
        self._history = history
        self._summary = summary or ""
        self._summary_count = max(0, int(summary_count or 0))
        self._model = model
        self._client_kwargs = client_kwargs
        self._context_limit = max(4096, int(context_limit or 32768))
        self._tools = tools or []
        self._skill_tools = skill_tools
        self._cancelled = False
        self._messages: List[Dict[str, Any]] = []
        self._reasoning_full = ""  # 思考模型累积的完整思考内容
        # <think> 标签流式解析状态（思考内嵌正文的模型，如 MiniMax）
        self._think_state = 'normal'
        self._think_buf = ""

    def cancel(self):
        self._cancelled = True

    # ---------------- 技能脚本执行确认（阻塞等待主窗口弹窗结果） ----------------
    def ask_user_confirm(self, skill_name: str, desc: str) -> bool:
        self._confirm_ok = False
        self._confirm_event = threading.Event()
        log_info(f"[Confirm] 后台线程等待用户确认: {skill_name}")
        self.confirm_request.emit(skill_name, desc)
        if not self._confirm_event.wait(120):
            log_info(f"[Confirm] 等待确认超时(120s)按拒绝处理: {skill_name}")
            return False  # 超时按拒绝处理
        log_info(f"[Confirm] 收到确认结果: {skill_name} ok={self._confirm_ok}")
        return self._confirm_ok

    def deliver_confirm(self, ok: bool):
        self._confirm_ok = bool(ok)
        if getattr(self, "_confirm_event", None):
            self._confirm_event.set()

    def run(self):
        try:
            from openai import OpenAI
            client = OpenAI(**self._client_kwargs)

            # 按模型上下文窗口做摘要缓冲压缩（不限消息条数）
            self._messages = self._build_context(client)

            if self._tools or self._skill_tools:
                self._run_with_tools(client)
            else:
                self._run_stream(client)
        except Exception as e:
            if not self._cancelled:
                self.failed.emit(str(e))

    # ---------------- 上下文压缩（摘要缓冲模式） ----------------
    def _build_context(self, client) -> List[Dict[str, Any]]:
        """组装发送给模型的上下文；估算超窗口阈值时压缩较早消息为滚动摘要"""
        history = self._history[self._summary_count:]
        api_messages = [{"role": "system", "content": self._system_prompt}]
        if self._summary:
            api_messages.append({
                "role": "system",
                "content": f"以下是之前与用户对话的摘要：\n{self._summary}",
            })
        api_messages += history

        budget = int(self._context_limit * CONTEXT_USAGE_RATIO)
        if len(history) <= MIN_KEEP_RECENT or _estimate_api_tokens(api_messages) <= budget:
            return api_messages

        # 确定切分点：从后往前累计，保留最近消息（至少 MIN_KEEP_RECENT 条）
        keep_budget = int(budget * KEEP_RECENT_RATIO)
        keep_from = len(history)
        acc = 0
        for i in range(len(history) - 1, -1, -1):
            kept = len(history) - keep_from
            t = estimate_content_tokens(history[i].get('content'), estimate_tokens)
            if kept >= MIN_KEEP_RECENT and acc + t > keep_budget:
                break
            acc += t
            keep_from = i
        if keep_from <= 0:
            return api_messages  # 全部都是近期消息，无法再压缩

        old_msgs = history[:keep_from]
        new_summary = self._summarize(client, self._summary, old_msgs)
        if not new_summary or self._cancelled:
            return api_messages

        covered = self._summary_count + keep_from
        self._summary = new_summary
        self._summary_count = covered
        self.context_compressed.emit(self._session_id, new_summary, covered)
        log_info(f"对话上下文已压缩: 摘要覆盖前 {covered} 条消息，摘要 {len(new_summary)} 字")

        return [
            {"role": "system", "content": self._system_prompt},
            {"role": "system", "content": f"以下是之前与用户对话的摘要：\n{new_summary}"},
        ] + history[keep_from:]

    def _summarize(self, client, old_summary: str, messages: List[Dict[str, str]]) -> str:
        """调用模型把较早的对话历史压缩为摘要（非流式）"""
        lines = []
        if old_summary:
            lines.append(f"已有摘要：\n{old_summary}")
        lines.append("新增对话：")
        for m in messages:
            role_label = "用户" if m.get('role') == 'user' else "助手"
            # 多模态消息只取文本段摘要；图片以 [图片 N 张] 标记，
            # 不把 base64 塞进摘要请求（既超长又无意义）
            body = content_text(m.get('content', ''))
            n_img = content_image_count(m.get('content'))
            if n_img:
                body = (body + '\n' if body else '') + t('[图片 {0} 张]', n_img)
            lines.append(f"{role_label}: {body}")
        try:
            resp = client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SUMMARY_PROMPT},
                    {"role": "user", "content": "\n".join(lines)},
                ],
                stream=False,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            log_error(f"上下文压缩失败，按原上下文发送: {e}")
            return ""

    # ---------------- 纯流式（无工具） ----------------
    def _run_stream(self, client):
        stream = client.chat.completions.create(
            model=self._model,
            messages=self._messages,
            stream=True,
        )
        full_text = ""
        for chunk in stream:
            if self._cancelled:
                return
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            # 思考模型的思考过程（reasoning_content），与正文分开流式输出
            reasoning = getattr(delta, 'reasoning_content', None)
            if reasoning:
                self._reasoning_full += reasoning
                self.reasoning_chunk.emit(reasoning)
            if delta.content:
                full_text += delta.content
                self._feed_content(delta.content)
        self._feed_content(None)  # 冲刷缓冲：残留的部分标签按正文输出
        self.finished_ok.emit(full_text, self._reasoning_full)

    def _feed_content(self, text):
        """正文流状态机：把 <think>...</think> 内嵌思考拆到 reasoning 通道。

        标签可能跨 chunk 分裂（如 '<th' + 'ink>'），尾部疑似部分标签先
        留在缓冲等下一块；text=None 表示流结束，冲刷全部缓冲。"""
        if text is None:
            if self._think_buf:
                self._emit_body(self._think_buf)
                self._think_buf = ""
            self._think_state = 'normal'
            return
        self._think_buf += text
        while True:
            if self._think_state == 'normal':
                idx = self._think_buf.lower().find('<think>')
                if idx >= 0:
                    if idx:
                        self._emit_body(self._think_buf[:idx])
                    self._think_buf = self._think_buf[idx + 7:]
                    self._think_state = 'think'
                    if not self._reasoning_full:
                        log_info('[Chat] 检测到内嵌 <think> 标签（思考混在正文中）')
                    continue
                hold = self._partial_suffix_len(self._think_buf, '<think>')
                if hold:
                    self._emit_body(self._think_buf[:-hold])
                    self._think_buf = self._think_buf[-hold:]
                else:
                    self._emit_body(self._think_buf)
                    self._think_buf = ""
                return
            else:
                idx = self._think_buf.lower().find('</think>')
                if idx >= 0:
                    if idx:
                        self._emit_think(self._think_buf[:idx])
                    self._think_buf = self._think_buf[idx + 8:]
                    self._think_state = 'normal'
                    continue
                hold = self._partial_suffix_len(self._think_buf, '</think>')
                if hold:
                    self._emit_think(self._think_buf[:-hold])
                    self._think_buf = self._think_buf[-hold:]
                else:
                    self._emit_think(self._think_buf)
                    self._think_buf = ""
                return

    @staticmethod
    def _partial_suffix_len(buf: str, tag: str) -> int:
        """buf 尾部与 tag 前缀重叠的长度（如 buf 以 '<thi' 结尾对 '<think>' 返回 4）"""
        low = buf.lower()
        for k in range(min(len(tag) - 1, len(low)), 0, -1):
            if low.endswith(tag[:k]):
                return k
        return 0

    def _emit_body(self, text: str):
        if text:
            self.chunk.emit(text)

    def _emit_think(self, text: str):
        if text:
            self._reasoning_full += text
            self.reasoning_chunk.emit(text)

    # ---------------- 带 MCP 工具调用（非流式循环） ----------------
    def _run_with_tools(self, client):
        # OpenAI function name 仅允许 [a-zA-Z0-9_-]，用「服务器__工具名」映射
        name_map: Dict[str, MCPToolInfo] = {}
        openai_tools = []
        for tool in self._tools:
            safe_server = re.sub(r'[^a-zA-Z0-9_-]', '_', tool.server)
            fn_name = f"{safe_server}__{tool.name}"[:64]
            name_map[fn_name] = tool
            tool_def = tool.to_openai_tool()
            tool_def['function']['name'] = fn_name
            openai_tools.append(tool_def)

        # 技能本地执行工具（read_skill_file / run_skill_script）
        local_tools = set()
        if self._skill_tools is not None:
            for tool_def in self._skill_tools.openai_tools():
                local_tools.add(tool_def['function']['name'])
                openai_tools.append(tool_def)

        msgs = list(self._messages)
        manager = get_mcp_manager()
        answer = ""

        for _ in range(MAX_TOOL_ROUNDS):
            if self._cancelled:
                return
            resp = client.chat.completions.create(
                model=self._model,
                messages=msgs,
                tools=openai_tools,
            )
            msg = resp.choices[0].message
            # 思考模型的思考过程（非流式响应中在 message.reasoning_content）
            rc = getattr(msg, 'reasoning_content', None)
            if rc:
                if not self._reasoning_full:
                    log_info(f'[Chat] reasoning_content 非流式到达 (len={len(rc)})')
                self._reasoning_full += rc
                # 分块 emit 模拟流式思考显示
                for _ri in range(0, len(rc), 30):
                    if self._cancelled:
                        return
                    self.reasoning_chunk.emit(rc[_ri:_ri + 30])
                    time.sleep(0.01)
            tool_calls = getattr(msg, 'tool_calls', None)
            if not tool_calls:
                answer = msg.content or ""
                break

            # 记录 assistant 的 tool_calls
            msgs.append({
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments or "{}",
                        },
                    } for tc in tool_calls
                ],
            })

            # 逐个执行工具
            for tc in tool_calls:
                if self._cancelled:
                    return
                tool_info = name_map.get(tc.function.name)
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except Exception:
                    args = {}
                if tc.function.name in local_tools:
                    self.tool_info.emit(t('调用技能本地工具 {0} ...', tc.function.name))
                    result = self._skill_tools.call(tc.function.name, args)
                elif not tool_info:
                    result = t('[未知工具 {0}]', tc.function.name)
                else:
                    self.tool_info.emit(t('调用 MCP 工具 {0}/{1} ...', tool_info.server, tool_info.name))
                    try:
                        result = manager.call_tool(tool_info.server, tool_info.name, args)
                    except Exception as e:
                        result = t('[工具调用失败: {0}]', e)
                msgs.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result[:20000],
                })
        else:
            answer = answer or t('[已达到最大工具调用轮数]')

        if not answer:
            answer = t('[模型未返回内容]')
        # 思考内嵌正文的模型（MiniMax 等）：把 <think> 段拆到思考框；
        # 已有 reasoning_content 的模型不重复拆
        if not self._reasoning_full:
            _think_part, _body_part = _split_think_tags(answer)
            if _think_part:
                log_info(f'[Chat] 非流式响应拆出内嵌思考 (len={len(_think_part)})')
                self._reasoning_full = _think_part
                for _ri in range(0, len(_think_part), 30):
                    if self._cancelled:
                        return
                    self.reasoning_chunk.emit(_think_part[_ri:_ri + 30])
                    time.sleep(0.01)
                answer = _body_part or t('[模型未返回正文]')
        # 非流式路径：分块 emit 模拟流式显示（API 已一次性返回，
        # 逐块呈现避免整段瞬间弹出的突兀感）
        for _ri in range(0, len(answer), 20):
            if self._cancelled:
                return
            self.chunk.emit(answer[_ri:_ri + 20])
            time.sleep(0.015)
        self.finished_ok.emit(answer, self._reasoning_full)


class _InlineRenameEdit(QLineEdit):
    """会话列表行内重命名编辑框：Esc 取消（cancelled 信号）。"""
    cancelled = pyqtSignal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        # Qt 的 editingFinished 在失焦时仅当「内容改过」才发：点了铅笔但没
        # 打字就点别处会不收尾，编辑框永久卡在行里（用户实机截图）。
        # 这里失焦一律补发；_commit 有按框的 _rename_done 守卫，重复发不会二次提交。
        self.editingFinished.emit()


#: 「贴底」判定阈值（px）：离底超过它才显「回到底部」浮标 / 才算用户离开跟随。
#: 用户最终定 60（40 太敏感、150 太钝，均已废弃）
_NEAR_BOTTOM_PX = 60


class SessionItemDelegate(QStyledItemDelegate):
    """会话条目绘制：QSS 负责底色/边框/文字，这里在条目右侧叠加重命名（上）
    与垃圾桶删除（下）两个图标，各占右 zone 的上/下半"""

    #: 垃圾桶图标 + 两侧留白的总占位宽度（_reload_session_list 计算标题省略宽度时同步使用）
    DELETE_ZONE_WIDTH = 26
    #: 右 zone 内上下两个图标块的总高（上=重命名，下=删除；间距 10px 防误触）
    ICON_BLOCK_H = 40

    @classmethod
    def icon_block_top(cls, rect):
        return rect.top() + max(0, (rect.height() - cls.ICON_BLOCK_H) // 2)

    @classmethod
    def hit_icon(cls, rect, pos):
        """右 zone 内命中判定：返回 'rename' / 'delete' / None"""
        if pos.x() < rect.right() - cls.DELETE_ZONE_WIDTH:
            return None
        return 'rename' if pos.y() < cls.icon_block_top(rect) + cls.ICON_BLOCK_H // 2 else 'delete'

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        # 选中态微动画：accent 淡底 + 左侧 2px 竖条滑到选中行（清单 7）
        if index.row() == getattr(self, '_sel_row', -1):
            from PyQt6.QtCore import QRectF
            th = get_theme()
            acc = QColor(th['accent_color'])
            p = getattr(self, '_sel_p', 1.0)
            bgc = QColor(acc)
            bgc.setAlphaF(0.10 * p)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bgc)
            painter.drawRoundedRect(option.rect.adjusted(2, 1, -2, -1), 6, 6)
            bar_y = getattr(self, '_bar_y', None)
            if bar_y is not None:
                painter.setClipRect(option.rect)
                painter.setBrush(acc)
                bh = 16
                painter.drawRoundedRect(
                    QRectF(option.rect.left() + 3, bar_y + (option.rect.height() - bh) / 2.0, 2, bh), 1, 1)
            painter.restore()
        # QPalette.text 是方法（返回 QBrush），必须 text() 调用，
        # 直接 .text 拿到的是绑定方法对象，运行期 AttributeError 崩溃
        color = QColor(option.palette.text().color())
        # 条目底色较深时（选中态等）跟随文字色，保证图标可见
        r = option.rect
        # 未读点：左留白内 accent 小圆点（QSS item 左 padding 12px，点占 4..10，
        # 不挤文字也不碰右 zone 图标）；垂直对齐标题行中线
        if index.data(Qt.ItemDataRole.UserRole + 3):
            from PyQt6.QtCore import QRectF
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(get_theme()['accent_color']))
            cy = r.top() + 8 + option.fontMetrics.height() / 2.0
            painter.drawEllipse(QRectF(r.left() + 4, cy - 3, 6, 6))
            painter.restore()
        icon_w = 14
        x = r.right() - 8 - icon_w
        y0 = self.icon_block_top(r)
        painter.drawPixmap(x, y0 + 1, 14, 14, ChatWindow._create_rename_icon(color))
        painter.drawPixmap(x, y0 + 25, 14, 14, ChatWindow._create_trash_icon(color))

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), 44))
        return size


class SessionListWidget(QListWidget):
    """会话列表：拖拽排序时保持置顶组在顶部——置顶项不可拖出置顶组、
    非置顶项不可拖入置顶组（用户反馈「置顶的还能被拖下来」）。"""

    def dropEvent(self, event):
        sel = self.selectedItems()
        src = sel[0] if sel else self.currentItem()
        if src is not None:
            pinned_count = sum(
                1 for i in range(self.count())
                if self.item(i).data(Qt.ItemDataRole.UserRole + 2))
            idx = self.indexAt(event.position().toPoint())
            if idx.isValid():
                row = idx.row() + (
                    1 if self.dropIndicatorPosition()
                    == QAbstractItemView.DropIndicatorPosition.BelowItem else 0)
            else:
                row = self.count()
            src_pinned = bool(src.data(Qt.ItemDataRole.UserRole + 2))
            if (src_pinned and row >= pinned_count) or \
                    (not src_pinned and row < pinned_count):
                event.ignore()
                return
        super().dropEvent(event)


class StayOpenMenu(QMenu):
    """勾选类条目点击后菜单留在原地不收起，方便连续切换多个工具。

    Qt 菜单默认触发任何条目即关闭，且没有开关可留；这里拦截
    勾选条目（checkable）的鼠标/回车激活：手动翻转勾选态、不下传基类，
    菜单便不会收起。普通条目仍按常规行为点击后关闭。
    """

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            act = self.actionAt(event.position().toPoint())
            if act is not None and act.isEnabled() and act.isCheckable():
                act.toggle()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            act = self.activeAction()
            if act is not None and act.isEnabled() and act.isCheckable():
                act.toggle()
                return
        super().keyPressEvent(event)


class _ReserveWidget(QWidget):
    """流式思考增长占位：高度 = max(0, 上限 - 思考框当前高度)。
    sizeHint 直接引用思考框高度，与思考框在同一遍布局中定稿"""

    def __init__(self, scroll, cap: int, parent=None):
        super().__init__(parent)
        self._rs = scroll
        self._cap = cap
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(1, max(0, self._cap - self._rs.minimumHeight()))

    def heightForWidth(self, w):
        return self.sizeHint().height()


_REASON_COLLAPSED_LINES = 3  # 折叠保留行数（不清空，方便扫一眼最后思考）
_REASON_EXPANDED_LINES = 12  # 展开封顶行数（框内滚动，不全撑开推走正文）
_REASON_STREAM_LINES = 5  # 流式期封顶行数（保持原观感与跟随锁）


class _EdgeFade(QWidget):
    """消息区顶/底渐变遮罩（Lobe ScrollShadow 取向）：该方向有溢出时淡入、
    贴边淡出，提示「还有内容」。仅叠加绘制渐变，不对滚动内容用 opacity
    effect、不引入 QSS 圆角裁剪遮罩；鼠标穿透不影响选择/滚动。"""

    def __init__(self, parent, top: bool):
        super().__init__(parent)
        self._top = top
        self._alpha = 0.0
        self._anim = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def set_alpha(self, a: float):
        a = max(0.0, min(1.0, a))
        self._alpha = a
        self.setVisible(a > 0.01)
        self.update()

    def paintEvent(self, e):
        if self._alpha <= 0.01:
            return
        from PyQt6.QtGui import QPainter, QColor, QLinearGradient
        bg = get_theme()['bg_color']
        p = QPainter(self)
        g = QLinearGradient(0, 0, 0, self.height())
        c0 = QColor(bg)
        c0.setAlphaF(self._alpha)
        c1 = QColor(bg)
        c1.setAlphaF(0.0)
        if self._top:
            g.setColorAt(0.0, c0)
            g.setColorAt(1.0, c1)
        else:
            g.setColorAt(0.0, c1)
            g.setColorAt(1.0, c0)
        p.fillRect(self.rect(), g)
        p.end()


class _FocusGlow(QWidget):
    """D 输入框聚焦光晕：聚焦时沿输入框圆角边框内侧散出一圈极淡 accent
    柔光（160ms 淡入、失焦淡出）。自绘同心圆角环、越往内越淡，不用
    opacity effect、不加 QSS 圆角裁剪遮罩（分数 DPI 安全）；鼠标穿透，
    不影响输入/选择/拖拽。光带落在输入框 padding 内，不压文字。"""

    _BAND = 6          # 光带宽度（逻辑像素，≤ 输入框 8px 上下 padding）
    _PEAK_ALPHA = 0.26  # 贴边框处峰值透明度（极淡，不抢文字）

    def __init__(self, parent):
        super().__init__(parent)
        self._alpha = 0.0
        self._radius = _T.R_WIN
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def set_alpha(self, a: float):
        a = max(0.0, min(1.0, float(a)))
        self._alpha = a
        vis = a > 0.01
        if vis != self.isVisible():
            self.setVisible(vis)
            # 显式重绘父区：隐藏/显示瞬间若父 backingstore 残留旧合成像素，
            # 贴底滚轮不再产生 valueChanged/重绘 → 残影常亮（实机「末行半阴影、
            # 上滚再下滚才消失」）。父区 update 保证擦除/补画立即发生
            p = self.parentWidget()
            if p is not None:
                p.update(self.geometry())
        self.update()

    def paintEvent(self, e):
        if self._alpha <= 0.01:
            return
        from PyQt6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        col = QColor(get_theme()['accent_color'])
        n = self._BAND
        for k in range(n):
            # k=0 紧贴边框最亮，向内平方衰减 → 柔和光晕而非硬描边
            f = (1.0 - k / n) ** 2
            col.setAlphaF(min(1.0, self._PEAK_ALPHA * self._alpha * f))
            p.setPen(QPen(col, 1))
            off = k + 0.5
            r = QRectF(self.rect()).adjusted(off, off, -off, -off)
            rad = max(1.0, self._radius - k)
            p.drawRoundedRect(r, rad, rad)
        p.end()


class _BubbleRow(QWidget):
    """消息气泡行：悬停时在右上角显示回退按钮（悬浮定位，不入布局，
    不影响气泡宽度度量）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover_btn: Optional[QPushButton] = None

    def set_hover_button(self, btn: QPushButton):
        self._hover_btn = btn
        btn.setParent(self)
        btn.hide()
        self._layout_btn()

    def _layout_btn(self):
        if self._hover_btn is not None:
            self._hover_btn.move(
                max(self.width() - self._hover_btn.width() - 5, 0),
                max(self.height() - self._hover_btn.height() - 2, 0))
            self._hover_btn.raise_()

    def enterEvent(self, event):
        if self._hover_btn is not None:
            self._hover_btn.show()
            self._layout_btn()
        super().enterEvent(event)

    def leaveEvent(self, event):
        # 移入子控件（气泡文字/按钮）同样触发 leave：
        # 光标真正离开本行区域才隐藏
        if self._hover_btn is not None and self._hover_btn.isVisible():
            if not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
                self._hover_btn.hide()
        super().leaveEvent(event)

    def resizeEvent(self, event):
        self._layout_btn()
        super().resizeEvent(event)


class _SmoothWheelScroll(QScrollArea):
    """滚轮平滑滚动：滚轮输入累加为目标偏移，QTimeLine 逐帧缓动推进
    （OutQuad），替代默认阶梯式 singleStep 跳变。动画中再滚轮则从
    当前值重定目标续接，手感连贯。程序化跳底前须先 stopSmooth()，
    否则动画残留会把滚动值拉回旧目标。"""

    # 滚轮速度旋钮（子类可覆写）：单次滚轮输入的距离倍率、动画时长夹取区间
    _wheel_step = 1.0
    _wheel_dur = (120, 260)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._smooth_tl = None   # 滚动动画 QTimeLine
        self._smooth_target = 0  # 累加的滚动目标值
        self._smooth_res_held = False  # 是否持有 Windows 1ms 定时器分辨率

    def _release_smooth_res(self):
        if self._smooth_res_held:
            self._smooth_res_held = False
            release_timer_resolution()

    def stopSmooth(self):
        if self._smooth_tl is not None:
            self._smooth_tl.stop()
            self._smooth_tl = None
        self._release_smooth_res()

    def smoothWheel(self, delta: int):
        bar = self.verticalScrollBar()
        # 触摸板 pixelDelta 细粒度小步累加；鼠标滚轮一格 ±120
        step = int(round(-delta * self._wheel_step))
        base = self._smooth_target \
            if self._smooth_tl is not None else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), base + step))
        if target == bar.value():
            self.stopSmooth()
            return
        self._smooth_target = target
        if self._smooth_tl is not None:
            self._smooth_tl.stop()
        self._release_smooth_res()
        # 时长随距离伸缩：短程迅捷、长程不拖沓；节拍跟随全局动画时钟
        # （QTimeLine 默认 33ms 仅约 30 帧/秒，达不到 120fps 下限）
        dist = abs(target - bar.value())
        dur = max(self._wheel_dur[0], min(self._wheel_dur[1], dist * 3 // 2))
        tl = QTimeLine(dur, self)
        tl.setUpdateInterval(_ANIM_TICK_MS)
        tl.setFrameRange(bar.value(), target)
        tl.setEasingCurve(QEasingCurve(QEasingCurve.Type.OutQuad))
        tl.frameChanged.connect(bar.setValue)
        tl.finished.connect(self._on_smooth_done)
        self._smooth_tl = tl
        # QTimeLine 不走 PreciseAnimDriver，需自行持有 1ms 分辨率
        self._smooth_res_held = True
        hold_timer_resolution()
        tl.start()

    def _on_smooth_done(self):
        self._smooth_tl = None
        self._release_smooth_res()


class _InputResizeHandle(QFrame):
    """输入框顶部拖拽条：按住上下拖动调整输入框高度（64~420px，默认 96）。"""

    _MIN_H = 64
    _MAX_H = 420

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("inputResizeHandle")
        self._target: Optional[QPlainTextEdit] = None
        self._dragging = False
        self._start_y = 0
        self._start_h = 0

    def attach(self, target: QPlainTextEdit) -> None:
        self._target = target

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._target is not None:
            self._dragging = True
            self._start_y = e.globalPosition().toPoint().y()
            self._start_h = self._target.height()
            self.grabMouse()  # 拖出控件外仍能收到移动与释放
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._dragging and self._target is not None:
            # 向上拖 → 输入框变高；向下拖 → 变矮
            delta = self._start_y - e.globalPosition().toPoint().y()
            new_h = max(self._MIN_H, min(self._start_h + delta, self._MAX_H))
            self._target.setFixedHeight(new_h)
            # 拖拽高度记为自动长高的下限：内容自适应只往上顶，不压回用户拖的高度
            w = self.parent()
            if w is not None and hasattr(w, '_input_floor_h'):
                w._input_floor_h = new_h
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self._dragging = False
            self.releaseMouse()
            e.accept()
            return
        super().mouseReleaseEvent(e)


class _ReasoningScroll(_SmoothWheelScroll):
    """思考框滚动区：流式瞬时长高（平滑动画读起来像「新行滑动」，已停用）"""

    # 滚轮节奏比主消息区慢：内容短、行距密，快了容易滚过头
    _wheel_step = 0.6
    _wheel_dur = (150, 320)

    def __init__(self, parent=None):
        super().__init__(parent)
        # 框高始终由 min==max 钳定（折叠/动画均为固定值），垂直方向必须
        # 声明 Fixed：默认 Expanding 会沿 expandingDirections 一路上传染到行
        # 布局，消息区剩余空间会被分进本行、沉淀到思考块标题行，「思考过程」
        # 被垂直拉伸居中而悬空（内容越短越明显，首条消息必现）
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self._grow_anim = None  # QTimeLine 增长动画（见 animateToHeight）
        self._grow_res_held = False  # 是否持有 Windows 1ms 定时器分辨率
        self._animate_grow = False  # 长高动画开关（恒 False：动画读起来像新行滑动）
        self._reserve_w = None  # 引用本框高度的流式占位 widget
        self._user_collapsed = False  # 用户手动折叠（折叠期间不参与自适应）
        self._fit_h = 0  # 最近一次自适应算出的高度（展开时恢复用）

    def wheelEvent(self, ev):
        """滚轮到边界即停：内容滚到底/顶后吞掉滚轮事件，不再外传给
        主消息区（默认行为会继续滚动外层界面，阅读思考内容时易误触）。
        内容不足 5 行（无滚动余量）时不拦截，照常传给外层。"""
        bar = self.verticalScrollBar()
        if bar.maximum() > bar.minimum():
            delta = ev.pixelDelta().y() if not ev.pixelDelta().isNull() \
                else ev.angleDelta().y()
            if (delta < 0 and bar.value() >= bar.maximum()) or \
                    (delta > 0 and bar.value() <= bar.minimum()):
                ev.accept()
                return
            if delta != 0:
                self.smoothWheel(delta)
                ev.accept()
                return
        super().wheelEvent(ev)

    def applyHeight(self, h):
        """设置固定高度；同时使引用本框高度的占位重新度量。
        占位的 sizeHint 直接引用框高，两者在同一遍布局中一起定稿，
        容器总高严格恒定（避免两次布局间的中间态引起滚动 range 抖动）"""
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)
            if self._reserve_w is not None:
                self._reserve_w.updateGeometry()

    def animateToHeight(self, target: int, interval_ms: int = 0):
        """从当前高度平滑过渡到 target；动画中再次调用则重定目标续接。
        不用 QPropertyAnimation：其帧更新在上一帧布局定稿前触发，直接设高
        会带着旧占位高度先做一轮布局（总高瞬间 ±数像素、标题一帧抖动）。
        改用 0ms 定时器逐帧推进：posted timer 先于动画 update 事件触发，
        框高与占位高在同一事件内同步设置，布局生效时两者皆为新值。

        interval_ms: 帧间隔；0 用 QTimeLine 默认（约 33ms），
        手动折叠/展开传 8 以贴齐高刷新率（机制不变，只提帧）。
        """
        cur = self.minimumHeight()
        if target == cur:
            return
        if self._grow_anim is not None:
            self._grow_anim.stop()
        self._release_grow_res()
        # 时长随增幅伸缩：约 6ms/px，夹在 80~220ms，逐行增长时衔接连贯
        dur = max(80, min(220, abs(target - cur) * 6))
        tl = QTimeLine(dur, self)
        if interval_ms > 0:
            tl.setUpdateInterval(interval_ms)
        tl.setFrameRange(cur, target)
        tl.setEasingCurve(QEasingCurve(QEasingCurve.Type.OutQuad))
        tl.frameChanged.connect(self.applyHeight)
        tl.finished.connect(lambda: self.applyHeight(target))
        tl.finished.connect(self._release_grow_res)
        self._grow_anim = tl
        self._grow_res_held = True
        hold_timer_resolution()
        tl.start()

    def _release_grow_res(self):
        if self._grow_res_held:
            self._grow_res_held = False
            release_timer_resolution()


class _ToolStatusChip(QLabel):
    """工具调用状态提示：浮于消息区视口左下角的穿透式小标签。

    不进任何布局、不改任何控件高度 → 对消息区高度/滚动逻辑零影响；
    淡入淡出走颜色 alpha（不用 QGraphicsOpacityEffect，避免分数 DPI 伪影），
    旋转帧给出「仍在工作」的可见信号，静默 3.5s 或对话结束后淡出。
    """

    _FRAMES = ('⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏')

    def __init__(self, viewport, theme):
        super().__init__(viewport)
        self.setObjectName("toolStatusChip")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._theme = theme
        self._text = ""
        self._phase = 0
        self._alpha = 0.0
        self._drv = None
        self._spin = QTimer(self)
        self._spin.setInterval(110)
        self._spin.timeout.connect(self._tick)
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(3500)
        self._idle.timeout.connect(self.fade_out)
        viewport.installEventFilter(self)
        self.hide()

    def set_theme(self, theme):
        self._theme = theme
        self._restyle()

    def show_info(self, text: str):
        text = (text or '').strip().replace('\n', ' ')
        if len(text) > 60:
            text = text[:59] + '…'
        self._text = text
        self._phase = 0
        self._restyle()
        self.show()
        self.raise_()
        self._spin.start()
        self._idle.start()
        self._fade_to(1.0)

    def _tick(self):
        self._phase = (self._phase + 1) % len(self._FRAMES)
        self._restyle()

    def _restyle(self):
        try:
            from ..utils.theme import _with_alpha
        except ImportError:
            from src.utils.theme import _with_alpha
        th = self._theme
        a = self._alpha
        self.setStyleSheet(
            "#toolStatusChip {"
            f" background-color: {_with_alpha(th['bg_color'], 0.92 * a)};"
            f" border: 1px solid {_with_alpha(th['border_color'], a)};"
            f" border-radius: {_T.R_WIN}px; color: {_with_alpha(th['text_secondary'], a)};"
            " font-size: " + str(_T.TYPE_CAPTION) + "px; padding: 4px 12px; }")
        self.setText(f"{self._FRAMES[self._phase]}  {self._text}")
        self.adjustSize()
        self._reposition()

    def _reposition(self):
        try:
            vp = self.parentWidget()
            if vp is None:
                return
            self.move(12, max(0, vp.height() - self.height() - 12))
        except RuntimeError:
            pass

    def _set_alpha(self, v):
        self._alpha = max(0.0, min(1.0, float(v)))
        self._restyle()

    def _fade_to(self, target: float, on_done=None):
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        stop_driver(self._drv)
        self._drv = None
        if abs(self._alpha - target) < 0.01:
            self._set_alpha(target)
            if on_done:
                on_done()
            return
        self._drv = animate_float(self, self._alpha, target, 140,
                                  self._set_alpha, on_finished=on_done)

    def fade_out(self):
        self._spin.stop()
        self._idle.stop()

        def done():
            self._drv = None
            self.hide()

        self._fade_to(0.0, done)

    def hide_now(self):
        self._spin.stop()
        self._idle.stop()
        try:
            from .anim_clock import stop_driver
        except ImportError:
            from src.ui.anim_clock import stop_driver
        stop_driver(self._drv)
        self._drv = None
        self._alpha = 0.0
        self.hide()

    def eventFilter(self, obj, event):
        try:
            if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
                if self.isVisible():
                    self._reposition()
        except RuntimeError:
            pass
        return False


class ChatWindow(QWidget):
    """AI 对话独立窗口"""

    closed = pyqtSignal()
    # MCP 连接状态事件（后台线程经此信号转发回主线程刷新菜单）
    _mcp_status_sig = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("ChatWindow")
        self.setWindowTitle(t('{0} - AI 对话', APP_NAME))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        # 用时置顶、切走降级（全应用统一策略）：唤起时短暂置顶抢前台，
        # 失焦即降级为普通窗口，不常驻置顶。「始终置顶」设置只控制翻译窗口。
        try:
            from ..utils.window_front import install_activation_topmost
        except ImportError:
            from src.utils.window_front import install_activation_topmost
        install_activation_topmost(self)
        # Windows 手势（Win+方向键贴靠/最大化、任务栏最小化），与翻译窗口一致
        self._enable_windows_window_management()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(720, 480)
        self.resize(920, 640)

        self._config = get_config()
        self._store = get_chat_store()
        self._theme = get_theme()

        # 任务栏图标：与翻译窗口保持一致（assets/icon.png）
        self._set_window_icon()

        # MCP 连接状态：「连接中」标记 + 后台事件监听（经 pyqtSignal 切回主线程）
        self._mcp_connecting = False
        self._mcp_status_sig.connect(self._on_mcp_status_event)
        get_mcp_manager().add_status_listener(self._mcp_status_sig.emit)

        # 拖动状态
        self._is_dragging = False
        self._drag_start_pos: Optional[QPoint] = None
        self._drag_window_start_pos: Optional[QPoint] = None

        # 最大化状态（标题栏按钮 / 双击标题栏 / Win+方向键共用）
        self._is_maximized = False
        self._normal_geometry: Optional[QRect] = None

        # 边缘缩放状态（无框窗口拖拽边缘调整大小）
        self._resize_edge = 0
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geo: Optional[QRect] = None

        self._current_session_id: Optional[str] = None
        self._worker: Optional[ChatWorker] = None
        # 后台生成完成（含失败落库）的会话 id：条目画未读点，切到该会话即清
        self._unread_sessions: set = set()
        self._trusted_skills: set = set()  # 本会话勾选过「不再询问」的技能
        self._stream_buffer = ""
        self._reasoning_buffer = ""  # 思考模型的流式思考内容缓冲
        self._reason_follow = True  # 思考框折叠时是否跟随到底
        self._main_follow = True  # 主消息区是否自动跟随到底
        # 自动跟随总开关（顶栏「跟随」按钮，持久化）：关闭后流式输出
        # 不再自动滚到底，用户可安静阅读；「回到底部」浮标始终可用
        self._auto_follow = bool(self._config.get('chat.auto_follow', True))
        # eased 追底：流式期间滚动值用 120ms OutCubic 追新底，不再硬跳
        self._main_follow_driver = None
        self._main_auto_scrolling = False
        self._reason_follow_driver = None
        self._reason_auto_scrolling = False

        self._setup_ui()
        self._apply_theme()
        self._applied_theme_signature = self._theme_signature()
        try:
            from .entrance import install_entrance
        except ImportError:
            from src.ui.entrance import install_entrance
        install_entrance(self)

        # 主题切换时立即刷新（否则切主题后窗口仍是旧样式）
        try:
            from ..utils.theme import get_theme_manager
        except ImportError:
            from src.utils.theme import get_theme_manager
        get_theme_manager().theme_changed.connect(self._apply_theme)

        # 语言切换：即时重设文案（窗口尺寸不变）
        try:
            from ..utils.i18n import get_i18n_manager
        except ImportError:
            from src.utils.i18n import get_i18n_manager
        get_i18n_manager().language_changed.connect(self.retranslate_ui)

        # 气泡最大宽在渲染时按当时聊天区宽度定死，窗口变宽后防抖重排气泡
        self._last_render_width = 0
        self._relayout_timer = QTimer(self)
        # 慢响应「正在进行」指示：发送后到首个 chunk 之间显示思考气泡
        # （呼吸光标 + 正在思考… + 秒数），每秒刷一次秒数
        self._pending_t0 = 0.0
        self._pending_timer = QTimer(self)
        self._pending_timer.setInterval(1000)
        self._pending_timer.timeout.connect(self._tick_pending)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(200)
        self._relayout_timer.timeout.connect(self._relayout_on_resize)
        # 会话条目标题当前截断宽度（_reload_session_list 更新，resize 时对比）
        self._session_list_title_w = 0

        # 流式刷新节流：chunk 先入缓冲，合并后最多约 50 次/秒刷新气泡。
        # singleShot 合并自保：单次刷新耗时变长时后续 chunk 自动合并、
        # 实际频率自然回落，长回复的全量富文本重排不会堆积卡死
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(20)
        self._flush_timer.timeout.connect(self._update_stream_display)

        # 已取消但仍在跑的 worker：保持引用直到结束，防止 QThread 运行中被回收 abort
        self._zombie_workers: List[ChatWorker] = []

        # 切会话时不取消生成：把在跑 worker 挂到后台按会话累积，切回再接管
        self._bg_workers: Dict[str, ChatWorker] = {}
        self._bg_text: Dict[str, str] = {}
        self._bg_reason: Dict[str, str] = {}

        # 鼠标追踪：未按键时也响应移动，及时切换边缘缩放光标
        self.setMouseTracking(True)
        self._content_frame.setMouseTracking(True)
        self._title_bar.setMouseTracking(True)
        self._side_panel.setMouseTracking(True)
        # 子控件占据整个窗口，边缘按下/悬停事件到不了窗口自身，
        # 通过事件过滤器在内容容器及其全部后代上拦截处理。
        # 必须装到每个后代：会话列表/消息视图等控件会自行接受鼠标移动
        # 事件不向上传播，只装在容器上会漏掉它们所在区域（如左边缘）
        self._content_frame.installEventFilter(self)
        for _w in self.findChildren(QWidget):
            if _w is not self._input_edit:
                _w.installEventFilter(self)

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------
    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._content_frame = QFrame()
        self._content_frame.setObjectName("chatContentFrame")
        outer.addWidget(self._content_frame)

        root = QVBoxLayout(self._content_frame)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 标题栏 ----
        self._title_bar = QFrame()
        self._title_bar.setObjectName("chatTitleBar")
        self._title_bar.setFixedHeight(36)
        title_layout = QHBoxLayout(self._title_bar)
        title_layout.setContentsMargins(12, 0, 8, 0)

        self._title_label = QLabel(t('{0} · AI 对话', APP_NAME))
        self._title_label.setObjectName("chatTitleLabel")
        title_layout.addWidget(self._title_label)
        title_layout.addStretch()

        # 最小化 / 最大化 / 关闭按钮（与翻译窗口完全一致：22x22 圆形 hover）
        self._minimize_btn = AnimatedButton("─")
        self._minimize_btn.setObjectName("chatMinimizeBtn")
        self._minimize_btn.setFixedSize(22, 22)
        self._minimize_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._minimize_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._minimize_btn.setToolTip(t('最小化'))
        self._minimize_btn.clicked.connect(self._on_minimize_clicked)
        title_layout.addWidget(self._minimize_btn)

        self._maximize_btn = AnimatedButton("□")
        self._maximize_btn.setObjectName("chatMaximizeBtn")
        self._maximize_btn.setFixedSize(22, 22)
        self._maximize_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._maximize_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._maximize_btn.setToolTip(t('最大化 / 还原'))
        self._maximize_btn.clicked.connect(self._toggle_maximize)
        title_layout.addWidget(self._maximize_btn)

        self._close_btn = AnimatedButton("×")
        self._close_btn.setObjectName("chatCloseBtn")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_btn.clicked.connect(self._on_close_clicked)
        title_layout.addWidget(self._close_btn)
        root.addWidget(self._title_bar)

        # ---- 主体：左侧会话列表 + 右侧对话区（分割线可左右拖动） ----
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setObjectName("chatSplitter")
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(6)
        self._splitter.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # 左侧（独立侧边栏容器，单独底色）
        self._side_panel = QFrame()
        self._side_panel.setObjectName("chatSidePanel")
        self._side_panel.setMinimumWidth(160)
        side = QVBoxLayout(self._side_panel)
        side.setContentsMargins(10, 10, 8, 10)
        side.setSpacing(8)

        self._new_session_btn = AnimatedButton(t('＋ 新建对话'))
        self._new_session_btn.setObjectName("newSessionBtn")
        self._new_session_btn.setMinimumHeight(36)
        self._new_session_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        # clicked 信号带 checked=False 参数，直连会把 select 覆盖成 False
        # （新建后不切换、需手动点列表）→ 用 lambda 隔离信号参数
        self._new_session_btn.clicked.connect(lambda: self._on_new_session())
        side.addWidget(self._new_session_btn)

        self._session_search = QLineEdit()
        self._session_search.setObjectName("sessionSearch")
        self._session_search.setPlaceholderText(t('搜索会话'))
        self._session_search.setClearButtonEnabled(True)
        self._session_search.textChanged.connect(self._on_session_search_changed)
        side.addWidget(self._session_search)

        self._session_list = SessionListWidget()
        self._session_list.setObjectName("sessionList")
        self._session_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._session_list.customContextMenuRequested.connect(self._on_session_context_menu)
        self._session_list.itemClicked.connect(self._on_session_item_clicked)
        # 拖拽调整排列位置（搜索过滤时禁用，避免对子集排序写回全量 order）
        self._session_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self._session_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._session_list.setMovement(QListWidget.Movement.Snap)
        self._session_list.model().rowsMoved.connect(self._on_session_rows_moved)
        # 垃圾桶删除按钮等条目装饰由委托绘制（文字/边框仍走 QSS）
        self._session_list.setItemDelegate(SessionItemDelegate(self._session_list))
        self._session_list.currentRowChanged.connect(self._animate_session_selection)
        # 高亮随按住拖动移动时右侧同步切换（修复「焦点在别的会话、右侧仍是初始会话」）
        self._session_list.currentRowChanged.connect(self._on_session_current_changed)
        side.addWidget(self._session_list, 1)

        self._splitter.addWidget(self._side_panel)

        # 右侧容器
        right_widget = QWidget()
        right_widget.setObjectName("chatRightPanel")
        right_widget.setMinimumWidth(380)
        right = QVBoxLayout(right_widget)
        right.setContentsMargins(12, 10, 12, 12)
        right.setSpacing(10)

        # 右侧顶栏：技能 + MCP
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self._skill_label = QLabel(t('技能:'))
        self._skill_combo = QToolButton()
        self._skill_combo.setObjectName("skillBtn")
        self._skill_combo.setText(t('无技能'))
        self._skill_combo.setMinimumHeight(28)
        self._skill_combo.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._skill_combo.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._skill_menu = QMenu(self._skill_combo)
        self._skill_combo.setMenu(self._skill_menu)
        top_bar.addWidget(self._skill_label)
        top_bar.addWidget(self._skill_combo)

        top_bar.addStretch()

        self._mcp_btn = QToolButton()
        self._mcp_btn.setObjectName("mcpBtn")
        self._mcp_btn.setText("MCP")
        self._mcp_btn.setMinimumHeight(28)
        self._mcp_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._mcp_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._mcp_menu = StayOpenMenu(self._mcp_btn)
        self._mcp_btn.setMenu(self._mcp_menu)
        top_bar.addWidget(self._mcp_btn)

        self._follow_btn = AnimatedButton(t('跟随'))
        self._follow_btn.setObjectName("followBtn")
        self._follow_btn.setMinimumHeight(28)
        self._follow_btn.setCheckable(True)
        self._follow_btn.setChecked(self._auto_follow)
        self._follow_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._follow_btn.setToolTip(t('自动跟随滚动：开启时流式输出自动滚到底；关闭后可安静阅读，用「回到底部」浮标手动回到最新'))
        self._follow_btn.toggled.connect(self._on_follow_toggled)
        top_bar.addWidget(self._follow_btn)

        self._clear_ctx_btn = AnimatedButton(t('清空上下文'))
        self._clear_ctx_btn.setObjectName("clearCtxBtn")
        self._clear_ctx_btn.setMinimumHeight(28)
        self._clear_ctx_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._clear_ctx_btn.clicked.connect(self._on_clear_context)
        top_bar.addWidget(self._clear_ctx_btn)

        right.addLayout(top_bar)

        # 消息区（控件式气泡：QSS 支持圆角，Qt 富文本不支持 border-radius）
        self._message_scroll = _SmoothWheelScroll()
        self._message_scroll.setObjectName("messageView")
        self._message_scroll.setWidgetResizable(True)
        self._message_scroll.setFrameShape(QFrame.Shape.NoFrame)
        # 纵向滚动条常驻：AsNeeded 会在流式内容越过视口高度时弹出滚动条、
        # 视口收窄 8px、全部气泡重排（用户感知「整段文字跳一下」，首条
        # 对话必越阈值故易复现）；禁用态由 QSS 设为透明，空闲不可见但
        # 宽度恒定 → 永不重排
        self._message_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._message_container = QWidget()
        self._message_container.setObjectName("messageContainer")
        self._message_layout = QVBoxLayout(self._message_container)
        self._message_layout.setContentsMargins(4, 10, 10, 10)
        self._message_layout.setSpacing(10)
        self._message_scroll.setWidget(self._message_container)
        # 会话视图缓存：内容/宽度未变时切回直接重挂已布局好的容器，
        # 避免重复建几百个富文本气泡再走一轮 Qt 布局（长代码会话卡顿根因）
        self._view_cache = {}
        _mbar = self._message_scroll.verticalScrollBar()
        _mbar.rangeChanged.connect(self._on_main_range_changed)
        _mbar.valueChanged.connect(self._on_main_scroll_moved)
        # B 滚动边缘渐变遮罩：顶/底溢出方向淡入提示（叠加绘制，非 opacity effect）
        self._fade_top = _EdgeFade(self._message_scroll.viewport(), True)
        self._fade_bottom = _EdgeFade(self._message_scroll.viewport(), False)
        _mbar.rangeChanged.connect(self._update_edge_fades)
        _mbar.valueChanged.connect(self._update_edge_fades)
        self._message_scroll.viewport().installEventFilter(self)
        # 「回到底部」浮标：离开底部时出现在消息区右下角（滚动条左侧），
        # 点击平滑回底并恢复跟随；不进布局，随视口尺寸/滚动位置定位
        self._jump_btn = AnimatedButton('↓ ' + t('回到底部'), self._message_scroll)
        self._jump_btn.setObjectName("jumpBottomBtn")
        self._jump_btn.setFixedHeight(28)
        self._jump_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._jump_btn.setToolTip(t('回到最新消息'))
        self._jump_btn.clicked.connect(self._jump_to_bottom)
        self._jump_btn.hide()
        # 未读小圆点：上滚阅读期间来了新内容 → 浮标右上角 accent 圆点，
        # 回底/贴底即清（鼠标穿透，不挡点击）
        self._jump_dot = QWidget(self._jump_btn)
        self._jump_dot.setFixedSize(8, 8)
        self._jump_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._jump_dot.hide()
        self._jump_unread = False
        self._jump_seen_max = 0
        self._jump_in_drv = None
        self._jump_baseline_pending = False
        self._stream_label: Optional[QLabel] = None  # 流式输出中的气泡正文
        self._stream_reason_label: Optional[QLabel] = None  # 流式思考块内容
        self._stream_reason_scroll: Optional[QScrollArea] = None
        self._stream_row: Optional[QWidget] = None  # 流式输出所在的行容器
        self._stream_reserve = None  # (占位 spacer, 5行上限高)：思考增长补偿

        # 气泡文本拖动选择自动滚动：选中文字拖出消息区视口边缘时持续滚动
        # （气泡是 QLabel 而非 QTextEdit，无原生边缘自动滚动，需手动实现）
        self._selection_scroll_timer = QTimer(self)
        self._selection_scroll_timer.setInterval(25)
        self._selection_scroll_timer.timeout.connect(self._bubble_autoscroll_tick)
        self._selection_scroll_dir = 0   # 0 停止 / -1 向上 / +1 向下
        self._selection_scroll_step = 0  # 每 tick 滚动像素

        right.addWidget(self._message_scroll, 1)

        # 输入区：拖拽条 + 输入框 + 右下角浮动发送图标
        input_bar = QHBoxLayout()
        input_bar.setSpacing(6)
        self._input_box = QWidget()
        input_box_layout = QVBoxLayout(self._input_box)
        input_box_layout.setContentsMargins(0, 0, 0, 0)
        input_box_layout.setSpacing(2)

        # 输入框顶部拖拽条：按住上下拖动调整输入框高度
        self._input_resize_handle = _InputResizeHandle(self)
        self._input_resize_handle.setFixedHeight(12)  # 加宽命中区（原 6 难选中）
        self._input_resize_handle.setCursor(Qt.CursorShape.SizeVerCursor)
        input_box_layout.addWidget(self._input_resize_handle)

        # 待发送图片缩略图条（有附件时才显示，位于输入框上方）
        self._attach_strip = AttachmentStrip(self._input_box)
        self._attach_strip.changed.connect(self._update_attach_state)
        input_box_layout.addWidget(self._attach_strip)

        # 上下文 / token 用量可视化（估算 / 模型窗口 · 占比；达压缩阈值告警色）
        self._ctx_usage_label = QLabel("")
        self._ctx_usage_label.setObjectName("ctxUsage")
        self._ctx_usage_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        input_box_layout.addWidget(self._ctx_usage_label)

        self._input_edit = ChatInputEdit()
        self._input_edit.setObjectName("chatInput")
        # 显式 IBeam 文本光标（悬停逻辑不覆盖这里，防止被窗口边缘光标切换污染）
        self._input_edit.setCursor(Qt.CursorShape.IBeamCursor)
        self._input_edit.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        # 初始高度 96px（用户反馈 64 偏小）；底部预留悬浮按钮带（图片左下/发送
        # 右下），文字区止于按钮上方；左右不留整列空白（用户反馈左侧空一条浪费）
        self._input_edit.setFixedHeight(96)
        self._input_edit.setViewportMargins(0, 0, 0, 36)
        self._input_edit.installEventFilter(self)
        # 输入框随内容长高（默认 96 只露一行、换行顶掉首行的问题）：
        # 下限 = 默认 96 或用户拖拽高度，上限 = 拖拽条上限 420
        self._input_floor_h = 96
        self._input_edit.document().documentLayout().documentSizeChanged.connect(
            self._fit_input_height)
        # 粘贴图片 / 拖拽图片文件 → 进缩略图条（不插入富文本）
        self._input_edit.image_pasted.connect(self._attach_image)
        self._input_edit.files_dropped.connect(self._attach_files)
        input_box_layout.addWidget(self._input_edit)
        self._input_resize_handle.attach(self._input_edit)
        # 滚动条闲时淡显隐（与翻译窗同套行为；chat 自定义 QSS 用 alpha builder）
        try:
            from .scroll_fade import attach_scroll_fade
        except ImportError:
            from src.ui.scroll_fade import attach_scroll_fade
        attach_scroll_fade(self._session_list, builder=_chat_sb_builder(6))
        attach_scroll_fade(self._message_scroll, builder=_chat_sb_builder(12))
        attach_scroll_fade(self._input_edit, builder=_chat_sb_builder(6))
        # 输入框滚动条显隐（内容溢出/收回）时重定位发送图标，避免压住滚动条。
        # rangeChanged 先于滚动条可见性更新，故下一帧再定位
        self._input_edit.verticalScrollBar().rangeChanged.connect(
            lambda *a: QTimer.singleShot(0, self._position_send_btn))
        self._message_scroll.viewport().installEventFilter(self)

        # 发送图标按钮：浮于输入框右下角（不进布局，Resize 时定位）
        self._send_btn = AnimatedButton(self._input_box)
        self._send_btn.setObjectName("sendBtn")
        self._send_btn.setFixedSize(30, 30)
        self._send_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._send_btn.setToolTip(t('发送'))
        self._send_btn.clicked.connect(self._on_send_clicked)
        # 图片附件按钮：浮于输入框左下角（与发送图标对称）
        self._attach_btn = AnimatedButton(self._input_box)
        self._attach_btn.setObjectName("attachBtn")
        self._attach_btn.setFixedSize(30, 30)
        self._attach_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._attach_btn.setToolTip(t('添加图片（也可 Ctrl+V 粘贴或拖拽图片文件）'))
        self._attach_btn.clicked.connect(self._on_attach_clicked)
        self._input_box.installEventFilter(self)
        # D 聚焦光晕：叠在输入框上的柔光环（鼠标穿透），随输入框几何走。
        # 不改布局边距/按钮定位（O8 锁按钮坐标），光带落在 padding 内不压字。
        self._input_glow = _FocusGlow(self._input_box)
        self._input_glow_drv = None
        # 光晕须盖在输入框之上才可见（输入框底不透明），但让发送/图片按钮
        # 压在光晕之上，避免柔光糊住图标
        self._input_glow.raise_()
        self._send_btn.raise_()
        self._attach_btn.raise_()

        input_bar.addWidget(self._input_box, 1)
        right.addLayout(input_bar)

        self._splitter.addWidget(right_widget)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([220, 700])
        # 拖动分割条改变侧栏宽度时，按新宽度重排会话条目标题省略
        self._splitter.splitterMoved.connect(self._on_splitter_moved)
        root.addWidget(self._splitter, 1)

    # ------------------------------------------------------------------
    # 主题
    # ------------------------------------------------------------------
    def _theme_signature(self):
        """影响样式的主题签名（主题名 + 自定义色 + 字号）"""
        return (
            self._config.get('theme.popup_style', 'dark'),
            self._config.get('theme.custom_accent', '#007AFF'),
            self._config.get('theme.custom_bg', '#2d2d2d'),
            self._config.get('font.size', 15),
        )

    def retranslate_ui(self):
        """语言切换：重设对话窗口静态文案（窗口尺寸不变）。"""
        if not hasattr(self, '_title_label'):
            return
        self.setWindowTitle(t('{0} - AI 对话', APP_NAME))
        self._title_label.setText(t('{0} · AI 对话', APP_NAME))
        self._minimize_btn.setToolTip(t('最小化'))
        self._maximize_btn.setToolTip(t('最大化 / 还原'))
        self._new_session_btn.setText(t('＋ 新建对话'))
        self._skill_label.setText(t('技能:'))
        self._clear_ctx_btn.setText(t('清空上下文'))
        self._send_btn.setToolTip(t('发送'))
        # 技能按钮 / MCP 按钮按当前状态重设
        self._update_skill_button(self._current_skill_name())
        self._update_mcp_btn_text()


    def _apply_theme(self):
        try:
            from .anim_clock import crossfade_repaint
        except ImportError:
            from src.ui.anim_clock import crossfade_repaint
        crossfade_repaint(self, self._apply_theme_impl)
        # 字号/字体随主题变化后按新 fontMetrics 重算输入框高度
        QTimer.singleShot(0, self._fit_input_height)

    def _apply_theme_impl(self):
        self._theme = get_theme(self._config.get('theme.popup_style', 'dark'))
        t = self._theme
        _chip = getattr(self, '_tool_chip', None)
        if _chip is not None:
            try:
                _chip.set_theme(t)
            except RuntimeError:
                self._tool_chip = None
        bg = t['bg_color']
        bg2 = t['bg_secondary']
        border = t['border_color']
        text1 = t['text_primary']
        text2 = t['text_secondary']
        accent = t['accent_color']
        # 气泡描边：通用 border_color 在浅色主题下过淡（用户反馈对话框颜色太淡），
        # 改用 text_secondary 半透明混色；0.35 为「比原 border 实、比 0.5 淡」的折中
        bubble_border = _T._with_alpha(text2, 0.35)
        font_size = self._config.get('font.size', 15)

        self._content_frame.setStyleSheet(f"""
            #chatContentFrame {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: {_T.R_WIN}px;
            }}
        """)
        self._title_bar.setStyleSheet(f"""
            #chatTitleBar {{ background-color: {bg2}; border-top-left-radius: 10px; border-top-right-radius: 10px; }}
            #chatTitleLabel {{ color: {text1}; font-size: {_T.TYPE_BODY}px; font-weight: 600; background: transparent; }}
            #chatMinimizeBtn {{
                background-color: transparent; color: {t['text_muted']}; border: none;
                border-radius: {_T.pill(22)}px; font-size: {_T.TYPE_CAPTION}px; font-weight: bold;
            }}
            #chatMinimizeBtn:hover {{
                background-color: {t['button_hover']}; color: {text1};
            }}
            #chatMaximizeBtn {{
                background-color: transparent; color: {t['text_muted']}; border: none;
                border-radius: {_T.pill(22)}px; font-size: {_T.TYPE_CAPTION}px; font-weight: bold;
                padding-bottom: 2px;
            }}
            #chatMaximizeBtn:hover {{
                background-color: {t['button_hover']}; color: {text1};
            }}
            #chatCloseBtn {{
                background-color: transparent; color: {t['text_muted']}; border: none;
                border-radius: {_T.pill(22)}px; font-size: {_T.TYPE_TITLE}px; font-weight: bold;
                padding-bottom: 1px;
            }}
            #chatCloseBtn:hover {{
                background-color: {t['close_hover']}; color: #ffffff;
            }}
        """)
        self._side_panel.setStyleSheet(f"""
            #chatSidePanel {{
                background-color: {bg2};
                border-bottom-left-radius: 10px;
            }}
        """)
        self._splitter.setStyleSheet(f"""
            #chatSplitter::handle {{ background-color: {bg}; }}
            #chatSplitter::handle:hover {{ background-color: {text2}; }}
            #chatSplitter::handle:pressed {{ background-color: {text1}; }}
        """)
        # 条目透明底：文字色按侧栏背景亮度自动选黑/白，避免深色底黑字看不清
        item_text = getattr(self, '_session_item_text_color', None) or self._contrast_color(bg2)
        self._session_list.setStyleSheet(f"""
            #sessionList {{
                background-color: transparent; border: none; color: {item_text};
                font-size: {max(font_size - 2, 12)}px; outline: none;
            }}
            #sessionList::item {{
                padding: 8px 12px; border-radius: {_T.R_CARD}px; margin: 1px 2px;
                color: {item_text};
            }}
            #sessionList::item:selected {{ background-color: transparent; color: {item_text}; border: none; }}
            #sessionList::item:hover:!selected {{ border: 1px solid {border}; }}
            #sessionList QScrollBar:vertical {{
                background: transparent; width: 6px; margin: 2px;
            }}
            #sessionList QScrollBar::handle:vertical {{
                background: {border}; border-radius: {_T.pill(6)}px; min-height: 24px;
            }}
            #sessionList QScrollBar::handle:vertical:hover {{ background: {text2}; }}
            #sessionList QScrollBar::add-line:vertical, #sessionList QScrollBar::sub-line:vertical {{ height: 0; }}
            #sessionList QScrollBar::add-page:vertical, #sessionList QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)
        self._session_search.setStyleSheet(f"""
            #sessionSearch {{
                background: {bg2}; color: {item_text};
                border: 1px solid {border}; border-radius: {_T.R_SMALL}px;
                padding: 4px 8px; font-size: {max(font_size - 2, 12)}px;
            }}
            #sessionSearch:focus {{ border: 1px solid {accent}; }}
        """)
        self._load_earlier_style = f"""
            #loadEarlier {{
                background: transparent; color: {text2};
                border: 1px solid {border}; border-radius: {_T.pill(14)}px;
                padding: 4px 16px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #loadEarlier:hover {{ color: {accent}; border-color: {accent}; }}
        """
        self._new_session_btn.setStyleSheet(f"""
            #newSessionBtn {{
                background-color: transparent; color: {text1};
                border: 1px solid {border}; border-radius: {_T.R_CARD}px;
                font-size: {_T.TYPE_BODY}px; font-weight: 600;
            }}
            #newSessionBtn:hover {{ background-color: {t['button_hover']}; }}
            #newSessionBtn:pressed {{ background-color: {t['button_hover']}; }}
        """)
        self._skill_combo.setStyleSheet(f"""
            #skillBtn {{
                background-color: {bg2}; color: {text1};
                border: 1px solid {border}; border-radius: {_T.pill(28)}px;
                padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #skillBtn:hover {{ border-color: {text2}; color: {text1}; }}
            #skillBtn::menu-indicator {{ image: none; }}
        """)
        self._mcp_btn.setStyleSheet(f"""
            #mcpBtn {{
                background-color: {bg2}; color: {text1};
                border: 1px solid {border}; border-radius: {_T.pill(28)}px;
                padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #mcpBtn:hover {{ border-color: {text2}; color: {text1}; }}
            #mcpBtn::menu-indicator {{ image: none; }}
        """)
        self._clear_ctx_btn.setStyleSheet(f"""
            #clearCtxBtn {{
                background-color: transparent; color: {text2};
                border: 1px solid {border}; border-radius: {_T.pill(28)}px;
                padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #clearCtxBtn:hover {{ color: {text1}; border-color: {text2}; }}
        """)
        from ..utils.theme import _with_alpha
        self._follow_btn.setStyleSheet(f"""
            #followBtn {{
                background-color: transparent; color: {text2};
                border: 1px solid {border}; border-radius: {_T.pill(28)}px;
                padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #followBtn:hover {{ color: {text1}; border-color: {text2}; }}
            #followBtn:checked {{
                color: {t['accent_color']}; border-color: {t['accent_color']};
                background-color: {_with_alpha(t['accent_color'], 0.12)};
            }}
        """)
        self._jump_btn_style = f"""
            #jumpBottomBtn {{
                background-color: {bg2}; color: {text1};
                border: 1px solid {border}; border-radius: {_T.pill(28)}px;
                padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
            }}
            #jumpBottomBtn:hover {{
                border-color: {t['accent_color']}; color: {t['accent_color']};
            }}
        """
        self._jump_btn.setStyleSheet(self._jump_btn_style)
        _dot = getattr(self, '_jump_dot', None)
        if _dot is not None:
            _dot.setStyleSheet(
                f"background-color: {accent}; border-radius: {_T.pill(8)}px;")
        self._message_scroll.setStyleSheet(f"""
            #messageView {{
                background-color: {bg}; border: none;
            }}
            #messageContainer {{ background: transparent; }}
            #messageView QScrollBar:vertical {{
                background-color: {t['scrollbar_bg']}; width: 12px;
                border-radius: {_T.R_SMALL}px; border: none; margin: 0px;
            }}
            #messageView QScrollBar::handle:vertical {{
                background-color: {t['scrollbar_handle']};
                border-radius: {_T.pill(12)}px; min-height: 20px; border: none;
            }}
            #messageView QScrollBar::handle:vertical:hover {{ background-color: {t['scrollbar_hover']}; }}
            #messageView QScrollBar::add-line:vertical, #messageView QScrollBar::sub-line:vertical {{ height: 0; }}
            #messageView QScrollBar::add-page:vertical, #messageView QScrollBar::sub-page:vertical {{ background: transparent; }}
            #messageView QScrollBar:vertical:disabled {{ background: transparent; }}
            #messageView QScrollBar::handle:vertical:disabled {{ background: transparent; }}
            #bubbleUser {{
                background-color: {_with_alpha(accent, 0.14)}; color: {text1};
                border: none; border-radius: {_T.R_WIN}px;
                padding: 8px 12px; font-size: {font_size}px;
                font-family: 'Microsoft YaHei';
            }}
            #bubbleAssistant {{
                background-color: transparent; color: {text1};
                border: none; padding: 0px;
                font-size: {font_size}px;
                font-family: 'Microsoft YaHei';
            }}
            #bubbleMeta {{
                color: {text2}; font-size: {_T.TYPE_CAPTION}px;
            }}
            /* 代码体底色/等宽字体不走 QSS：Qt 样式表管不到富文本子元素
               （#bubbleAssistant pre 实测不生效），真生效的是 _format_content
               里的内联 bgcolor/Consolas（review P2-3 删死规则） */
            #bubbleAssistant QLabel {{ background: transparent; }}
            #bubbleReasoning {{
                background-color: transparent;
                border: 1px dashed {border};
                border-radius: {_T.R_WIN}px;
            }}
            #bubbleReasoning QLabel {{ background: transparent; }}
            #bubbleContentText {{ color: {text1}; font-size: {font_size}px; }}
            #reasoningTitle {{
                color: {text2}; font-size: {_T.TYPE_CAPTION}px; background: transparent;
            }}
            #reasoningToggle {{
                color: {text2}; background: transparent; border: none;
                font-size: {_T.TYPE_CAPTION}px; padding: 0 4px;
            }}
            #reasoningToggle:hover {{ color: {text1}; }}
            #reasoningContent {{
                color: {text2}; background: transparent;
                font-size: {max(font_size - 1, 12)}px;
            }}
            #reasoningScroll {{ background: transparent; border: none; }}
            #reasoningScroll QScrollBar:vertical {{
                background: transparent; width: 6px; margin: 1px;
            }}
            #reasoningScroll QScrollBar::handle:vertical {{
                background: {border}; border-radius: {_T.pill(6)}px; min-height: 20px;
            }}
            #reasoningScroll QScrollBar::handle:vertical:hover {{ background: {text2}; }}
            #reasoningScroll QScrollBar::add-line:vertical, #reasoningScroll QScrollBar::sub-line:vertical {{ height: 0; }}
            #reasoningScroll QScrollBar::add-page:vertical, #reasoningScroll QScrollBar::sub-page:vertical {{ background: transparent; }}
            #emptyTitle {{
                color: {text1}; font-size: {_T.TYPE_DISPLAY}px; font-weight: 700; background: transparent;
            }}
            #emptyHint {{
                color: {text2}; font-size: {_T.TYPE_CAPTION}px; background: transparent;
            }}
            #emptyChip {{
                background-color: {bg2}; color: {text2};
                border: 1px solid {border}; border-radius: {_T.pill(14)}px;
                padding: 6px 16px; font-size: {_T.TYPE_BODY}px;
            }}
            #emptyChip:hover {{ border-color: {accent}; color: {accent}; }}
        """)
        self._input_edit.setStyleSheet(f"""
            #chatInput {{
                background: {bg2}; color: {text1};
                border: 1px solid {border}; border-radius: {_T.R_WIN}px;
                padding: 8px 12px; font-size: {font_size}px;
                selection-background-color: {accent}; selection-color: {_T.contrast_text_on(accent)};
            }}
            #chatInput:focus {{ border: 2px solid {accent}; padding: 8px 8px; }}
            #chatInput QScrollBar:vertical {{
                background: transparent; width: 6px; margin: 2px;
            }}
            #chatInput QScrollBar::handle:vertical {{
                background: {border}; border-radius: {_T.pill(6)}px; min-height: 20px;
            }}
            #chatInput QScrollBar::add-line:vertical, #chatInput QScrollBar::sub-line:vertical {{ height: 0; }}
            #chatInput QScrollBar::add-page:vertical, #chatInput QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)
        self._send_btn.setStyleSheet(f"""
            #sendBtn {{
                background-color: transparent; border: none;
                border-radius: {_T.pill(30)}px;
            }}
            #sendBtn:hover {{ background-color: {t['button_hover']}; }}
            #sendBtn:pressed {{ background-color: {t['button_hover']}; }}
            #sendBtn:disabled {{ background-color: transparent; }}
        """)
        self._attach_btn.setStyleSheet(f"""
            #attachBtn {{
                background-color: transparent; border: none;
                border-radius: {_T.pill(30)}px;
            }}
            #attachBtn:hover {{ background-color: {t['button_hover']}; }}
            #attachBtn:pressed {{ background-color: {t['button_hover']}; }}
            #attachBtn:disabled {{ background-color: transparent; }}
        """)
        self._attach_icon = make_attach_icon(text1)
        self._attach_icon_disabled = make_attach_icon(border)
        self._attach_btn.setIconSize(QSize(18, 18))
        self._attach_btn.setIcon(
            self._attach_icon if self._attach_btn.isEnabled() else self._attach_icon_disabled)
        self._attach_strip.set_theme(t)
        self._input_resize_handle.setStyleSheet(f"""
            #inputResizeHandle {{ background: transparent; }}
            #inputResizeHandle:hover {{ background: {border}; border-radius: {_T.pill(6)}px; }}
        """)
        # 纸飞机发送图标随主题重建：常态用主文字色，禁用态用边框色变淡
        self._send_icon = self._make_send_icon(text1)
        self._send_icon_disabled = self._make_send_icon(border)
        self._stop_icon = self._make_stop_icon(text1)
        self._send_btn.setIconSize(QSize(18, 18))
        self._send_btn.setIcon(
            self._stop_icon if getattr(self, '_send_is_stop', False)
            else self._send_icon)
        self._position_send_btn()
        self._skill_label.setObjectName("skillLabel")
        self._skill_label.setStyleSheet(
            f"#skillLabel {{ color: {text2}; font-size: {_T.TYPE_CAPTION}px; background: transparent; }}")

        # 已存在的思考框同步新主题虚线色（其 QSS 直接设在控件上，不随祖先刷新）
        for _rb in self.findChildren(QFrame, "bubbleReasoning"):
            _rb.setStyleSheet(self._reasoning_qss(t))

        # 侧栏背景亮度决定的条目文字色（供渲染委托的垃圾桶图标跟随）
        self._session_item_text_color = self._contrast_color(bg2)

        # 消息区里烘焙进 HTML/inline QSS 的颜色（复制代码锚点 accent、加载更早/
        # 展开按钮、回退按钮）不随祖先 QSS 跟色：换主题/字号后清缓存并重渲染
        # 当前会话（review P4）。流式中不重建，避免丢流式行。
        for _e in list(getattr(self, '_view_cache', {}).values()):
            if _e['container'] is not getattr(self, '_message_container', None):
                _e['container'].deleteLater()
        self._view_cache = {}
        if (getattr(self, '_current_session_id', None)
                and not (self._worker and self._worker.isRunning())):
            self._render_messages()

    @staticmethod
    def _contrast_color(bg_hex: str) -> str:
        """按背景色 BT.601 亮度自动选对比文字色：深色背景白字、浅色背景黑字"""
        fallback_bg = '#2d2d2d'
        try:
            c = QColor(bg_hex)
            if not c.isValid():
                c = QColor(fallback_bg)
        except Exception:
            c = QColor(fallback_bg)
        lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
        return '#ffffff' if lum < 140 else '#1f1f1f'

    @staticmethod
    def _create_rename_icon(color: QColor):
        """绘制铅笔重命名图标（斜笔杆 + 笔尖 + 底部横线），与垃圾桶同风格同尺寸"""
        from PyQt6.QtGui import QPixmap
        from PyQt6.QtCore import QPointF
        pixmap = QPixmap(16, 16)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color, 1.3, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def line(x1, y1, x2, y2):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # 笔杆（斜向平行四边形）
        line(9.6, 2.8, 12.2, 5.4)
        line(9.6, 2.8, 4.4, 8.0)
        line(12.2, 5.4, 7.0, 10.6)
        # 笔尖
        line(4.4, 8.0, 3.6, 11.4)
        line(7.0, 10.6, 3.6, 11.4)
        # 底部横线（编辑基线）
        line(3.5, 13.4, 12.5, 13.4)
        painter.end()
        return pixmap

    @staticmethod
    def _create_trash_icon(color: QColor):
        """绘制垃圾桶删除图标（桶盖 + 桶身 + 内部纹理），仿翻译窗口 _create_copy_icon 风格"""
        from PyQt6.QtGui import QPixmap
        from PyQt6.QtCore import QPointF
        pixmap = QPixmap(16, 16)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color, 1.3, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def line(x1, y1, x2, y2):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # 提手
        line(6.5, 2.5, 9.5, 2.5)
        # 桶盖
        line(3.5, 4.5, 12.5, 4.5)
        # 桶身（上宽下窄收口）
        line(4.8, 4.5, 5.6, 13.0)
        line(11.2, 4.5, 10.4, 13.0)
        line(5.6, 13.0, 10.4, 13.0)
        # 内部纹理
        line(7.0, 7.0, 7.0, 11.0)
        line(9.0, 7.0, 9.0, 11.0)
        painter.end()
        return pixmap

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


    # ------------------------------------------------------------------
    # 窗口显示 / 拖动
    # ------------------------------------------------------------------
    def show_window(self):
        # 主题/字号变更后重新应用样式（跟随设置）
        sig = self._theme_signature()
        if sig != self._applied_theme_signature:
            self._apply_theme()
            self._applied_theme_signature = sig
        self._refresh_skills()
        self._refresh_mcp_menu()
        if self.isMinimized():
            # 从最小化唤醒：先还原，否则窗口仍缩在任务栏
            self.showNormal()
        self.show()
        # show() 之后侧栏视口宽度才真实：按实际宽度省略会话标题。
        # show 前刷新用的是退化宽度，长标题会先被重度截断、随后防抖
        # relayout 再按真实宽度重刷（肉眼可见「截断后恢复」）；
        # 选中同步（_ensure_session）也依赖列表先就绪
        self._reload_session_list()
        # 进窗口即看到当前会话：它的未读点清掉（后台其它会话的点保留）
        if self._current_session_id:
            self._mark_session_unread(self._current_session_id, False)
        # 首次打开：show() 之后布局才有真实视口宽度，此时再渲染消息，
        # 气泡直接按正确宽度定稿；在 show 前渲染会按退化宽度排版，
        # 随后 resize 防抖再重排 → 首次进入消息区肉眼可见「调整一下」
        if self._current_session_id is None:
            self._ensure_session()
        # 进入窗口时选中态同步：show 前布局宽度退化，选中条位置要在
        # 布局定稿后（下一帧）再算一次，否则首进窗口条目无选中高亮
        QTimer.singleShot(0, lambda: self._sync_session_selection_instant(
            self._session_list.currentRow()))
        # 布局定稿后按真实 chrome 校正输入框高度（show 前 viewport 尺寸退化，
        # 自适应量 chrome 会失真；可见后的首次 docSizeChanged 也可能早于布局）
        QTimer.singleShot(0, self._fit_input_height)
        # 唤醒时刻短暂置前一次（统一策略：Win32 短暂 TOPMOST→NOTOPMOST 抢前台）
        try:
            from ..utils.window_front import bring_to_front_once
        except ImportError:
            from src.utils.window_front import bring_to_front_once
        bring_to_front_once(self)

    def show_with_text(self, text: str, skill: str = ""):
        """从划词工具栏唤起：预填选中文本，可选激活指定技能"""
        self.show_window()
        if skill:
            self._activate_skill(skill)
        if text:
            self._input_edit.setPlainText(text.strip())
            self._input_edit.setFocus()

    def append_action_result(self, action_name: str, selected_text: str, result: str):
        """自定义工具栏功能的执行结果展示在对话窗口中"""
        self.show_window()
        sid = self._current_session_id
        if not sid:
            return
        quote = selected_text.strip()
        if len(quote) > 200:
            quote = quote[:200] + "…"
        self._store.append_message(sid, 'user', t('[自定义功能: {0}]\n{1}', action_name, quote))
        self._store.append_message(sid, 'assistant', result or "（已执行，无返回内容）")
        self._render_messages()

    def _on_minimize_clicked(self):
        self.showMinimized()

    def _toggle_maximize(self):
        """最大化/还原：标题栏按钮与双击标题栏共用（行为同翻译窗口）"""
        if self._is_maximized:
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)
            else:
                self.showNormal()
            self._is_maximized = False
            self._maximize_btn.setText("□")
        else:
            self._normal_geometry = self.geometry()
            screen = QApplication.screenAt(self.geometry().center())
            if screen is None:
                screen = QApplication.primaryScreen()
            if screen:
                self.setGeometry(screen.availableGeometry())
                self._is_maximized = True
                self._maximize_btn.setText("❐")

    def _enable_windows_window_management(self):
        """Windows 上启用 Win+方向键贴靠/最大化与任务栏最小化（同翻译窗口）"""
        try:
            if not sys.platform.startswith("win"):
                return
            import ctypes
            hwnd = int(self.winId())
            GWL_STYLE = -16
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
            # WS_THICKFRAME/WS_MAXIMIZEBOX 让 Windows 识别该无边框窗口
            # 可贴靠/最大化，因而支持 Win+方向键等系统窗口管理快捷键
            WS_THICKFRAME = 0x00040000
            WS_MINIMIZEBOX = 0x00020000
            WS_MAXIMIZEBOX = 0x00010000
            WS_SYSMENU = 0x00080000
            new_style = style | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)
            # 通知 Windows 重新计算非客户区样式，否则快捷键可能不立即生效
            ctypes.windll.user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)  # NOMOVE|NOSIZE|NOZORDER|NOACTIVATE|FRAMECHANGED
        except Exception:
            pass

    def _on_close_clicked(self):
        self.hide()
        self.closed.emit()

    def closeEvent(self, event):
        """点系统关闭也仅隐藏，保留会话状态"""
        event.ignore()
        self.hide()
        self.closed.emit()

    def leaveEvent(self, event):
        """鼠标离开窗口时恢复默认光标（同翻译窗口）"""
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().leaveEvent(event)

    def hideEvent(self, event):
        """窗口隐藏时清理拖拽/缩放状态与残留鼠标抓取，避免全应用输入被锁"""
        self._is_dragging = False
        self._resize_edge = 0
        self._resize_start_geo = None
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self.releaseMouse()
        self._stop_bubble_autoscroll()  # 隐藏时停掉气泡选择自动滚动
        super().hideEvent(event)

    def changeEvent(self, event):
        """Win+方向键等系统快捷键触发的窗口状态变化：同步最大化标记与按钮图标"""
        if event.type() == QEvent.Type.WindowStateChange:
            state = self.windowState()
            if state & Qt.WindowState.WindowMaximized:
                self._is_maximized = True
                self._maximize_btn.setText("❐")
            elif self._is_maximized and state == Qt.WindowState.WindowNoState:
                self._is_maximized = False
                self._maximize_btn.setText("□")
        super().changeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 宽度变化→历史行换行改变，冻结的旧高度失效：解除，下次 flush 按新宽重冻
        self._release_hist_labels()
        # 尺寸变化停止后（拖拽边缘/最大化）再重排，避免频繁重建气泡
        self._relayout_timer.start()

    def _relayout_on_resize(self):
        """窗口尺寸稳定后按新聊天区宽度重排气泡"""
        # 宽度变化会改变输入框换行 → 先按新宽度重算输入框高度
        self._fit_input_height()
        # 窗口 resize 会压缩/拉伸侧栏但不触发 splitterMoved，
        # 截断宽度需按新的列表宽度重算，否则窄窗下条目右侧被截
        sl_w = self._session_list.viewport().width()
        new_title_w = max(sl_w - SessionItemDelegate.DELETE_ZONE_WIDTH - 16, 48)
        if sl_w > 50 and new_title_w != self._session_list_title_w:
            self._reload_session_list()
        vp_w = self._message_scroll.viewport().width()
        if vp_w < 50:
            return  # 最小化等退化尺寸不处理
        m = self._message_layout.contentsMargins()
        usable = max(vp_w - m.left() - m.right(), 200)
        if usable == self._last_render_width:
            return
        if self._worker and self._worker.isRunning():
            return  # 流式输出中不打断，结束后会重渲染
        self._render_messages()

    # ------------------------------------------------------------------
    # 窗口拖动 / 边缘缩放
    # ------------------------------------------------------------------
    _EDGE_LEFT, _EDGE_RIGHT, _EDGE_TOP, _EDGE_BOTTOM = 1, 2, 4, 8
    _RESIZE_BORDER = 15  # 左/下边缘命中区域（像素，与翻译窗口一致）
    _RESIZE_BORDER_TOP = 6  # 顶边收窄：避免吃掉标题栏拖拽区（用户反馈顶边太大）
    _RESIZE_BORDER_RIGHT = 15  # 右边命中区：恢复最初宽度（用户反馈加宽后太宽）

    def _edge_at(self, pos) -> int:
        """返回鼠标位置命中的边缘位组合（可为角）"""
        r = self.rect()
        edge = 0
        if pos.x() <= r.left() + self._RESIZE_BORDER:
            edge |= self._EDGE_LEFT
        elif pos.x() >= r.right() - self._RESIZE_BORDER_RIGHT:
            edge |= self._EDGE_RIGHT
        if pos.y() <= r.top() + self._RESIZE_BORDER_TOP:
            edge |= self._EDGE_TOP
        elif pos.y() >= r.bottom() - self._RESIZE_BORDER:
            edge |= self._EDGE_BOTTOM
        return edge

    def _resize_cursor(self, edge: int):
        L, R, T, B = self._EDGE_LEFT, self._EDGE_RIGHT, self._EDGE_TOP, self._EDGE_BOTTOM
        if edge in (L, R):
            return Qt.CursorShape.SizeHorCursor
        if edge in (T, B):
            return Qt.CursorShape.SizeVerCursor
        if edge in (L | T, R | B):
            return Qt.CursorShape.SizeFDiagCursor
        if edge in (R | T, L | B):
            return Qt.CursorShape.SizeBDiagCursor
        return Qt.CursorShape.ArrowCursor

    def _interactive_child_at(self, pos) -> bool:
        """窗口坐标 pos 下是否为交互控件（可选文本气泡 / 列表 / 滚动区 / 按钮 / 输入框）。
        这类控件上的按下交给控件自己处理，不拦截成边缘缩放，
        否则贴边的会话列表条目、气泡内边距等会被误拦成窗口缩放"""
        w = self._content_frame.childAt(pos)
        while w is not None and w is not self._content_frame:
            if isinstance(w, (QAbstractScrollArea, QAbstractButton)):
                return True
            if isinstance(w, QLabel) and (
                w.textInteractionFlags()
                & Qt.TextInteractionFlag.TextSelectableByMouse
            ):
                return True
            w = w.parentWidget()
        return False

    def _resize_blocked_child_at(self, pos) -> bool:
        """边缘缩放的真正禁区：滚动条/按钮/可选文本。

        滚动区视口（消息区/会话列表/输入框的 viewport）不算禁区——它们贴边，
        若整体拒绝缩放会出现「悬停显示缩放光标但拖不动」的死区（用户反馈）。
        视口边缘按下优先缩放；滚动条仍保留滚动、按钮保留点击、文本保留选择。
        """
        w = self._content_frame.childAt(pos)
        while w is not None and w is not self._content_frame:
            if isinstance(w, (QAbstractButton, QAbstractSlider)):
                return True
            if isinstance(w, QLabel) and (
                w.textInteractionFlags()
                & Qt.TextInteractionFlag.TextSelectableByMouse
            ):
                return True
            w = w.parentWidget()
        return False

    def _do_resize(self, gpos: QPoint):
        """根据拖动位移重算窗口几何（不小于最小尺寸）"""
        start = self._resize_start_geo
        geo = QRect(start)
        dx = gpos.x() - self._resize_start_pos.x()
        dy = gpos.y() - self._resize_start_pos.y()
        min_w, min_h = self.minimumWidth(), self.minimumHeight()

        if self._resize_edge & self._EDGE_RIGHT:
            geo.setWidth(max(min_w, start.width() + dx))
        if self._resize_edge & self._EDGE_BOTTOM:
            geo.setHeight(max(min_h, start.height() + dy))
        if self._resize_edge & self._EDGE_LEFT:
            new_w = max(min_w, start.width() - dx)
            geo.setRect(start.right() - new_w + 1, geo.y(), new_w, geo.height())
        if self._resize_edge & self._EDGE_TOP:
            new_h = max(min_h, start.height() - dy)
            geo.setRect(geo.x(), start.bottom() - new_h + 1, geo.width(), new_h)
        self.setGeometry(geo)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            edge = self._edge_at(pos)
            if edge and not self._is_maximized:
                # 边缘/角落：进入缩放模式（最大化时不可缩放）
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = self.geometry()
                self.setCursor(self._resize_cursor(edge))
                self.grabMouse()  # 拖出窗口外仍能收到移动与释放
            elif self._title_bar.geometry().contains(pos):
                # 双击标题栏切换最大化：须先于原生 caption 拖拽拦截
                # （模态移动循环会吞掉 Qt 双击事件）
                try:
                    from .win_snap import title_double_click
                except ImportError:
                    from src.ui.win_snap import title_double_click
                if title_double_click(self, pos):
                    self._toggle_maximize()
                    return
                # 交给 Windows 原生标题栏拖拽 → 贴边 Snap / Win11 布局可用
                # （最大化时原生拖拽会自动还原并跟随）；失败回退手动拖拽
                try:
                    from .win_snap import start_caption_drag
                except ImportError:
                    from src.ui.win_snap import start_caption_drag
                if not start_caption_drag(self):
                    if not self._is_maximized:
                        self._is_dragging = True
                        self._drag_start_pos = event.globalPosition().toPoint()
                        self._drag_window_start_pos = self.pos()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        gpos = event.globalPosition().toPoint()
        if self._resize_edge and self._resize_start_geo is not None:
            self._do_resize(gpos)
        elif self._is_dragging and self._drag_start_pos:
            delta = gpos - self._drag_start_pos
            self.move(self._drag_window_start_pos + delta)
        elif event.buttons() == Qt.MouseButton.NoButton:
            # 悬停时切换边缘光标（最大化状态无边缘缩放）
            if self._is_maximized:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            else:
                self.setCursor(self._resize_cursor(self._edge_at(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        was_moving = self._is_dragging or bool(self._resize_edge)
        self._is_dragging = False
        self._resize_edge = 0
        self._resize_start_geo = None
        if was_moving and (self._stream_buffer or self._reasoning_buffer):
            # 拖动期间暂停的流式刷新，松手后一次性补上
            self._schedule_flush()
        # 必须与 grabMouse 配对：Qt 显式抓取不会在松手时自动解除，
        # 漏掉 releaseMouse 会让本窗口永久窃取全应用鼠标输入（所有按钮点不了）
        self.releaseMouse()
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        """双击标题栏切换最大化/还原（同翻译窗口）"""
        if event.button() == Qt.MouseButton.LeftButton and \
                self._title_bar.geometry().contains(event.position().toPoint()):
            self._toggle_maximize()
            return
        super().mouseDoubleClickEvent(event)

    def eventFilter(self, obj, event):
        # 用户滚轮立即接管：取消 eased 追底，跟随意图交还给 valueChanged 判定
        if event.type() == QEvent.Type.Wheel:
            if obj is self._message_scroll.viewport():
                self._cancel_main_follow_anim()
                # 贴底滚轮 value 不变 → valueChanged 不发射 → 遮罩不被重新
                # 评估；显式刷一次，任何残留状态都随用户滚轮自愈
                self._update_edge_fades()
            else:
                rs = self._stream_reason_scroll
                if rs is not None and obj is rs.viewport():
                    self._cancel_reason_follow_anim()
        # 视口尺寸变化 → 重定位顶底渐变遮罩
        if obj is self._message_scroll.viewport() \
                and event.type() == QEvent.Type.Resize:
            self._update_edge_fades()
        # 发送图标跟随输入区尺寸变化固定在右下角
        if obj is self._input_box and event.type() == QEvent.Type.Resize:
            self._position_send_btn()
        # 气泡文本拖动选择：拖出消息区视口边缘时自动滚动（QLabel 无原生行为）
        if obj.property("chatBubble") and event.type() == QEvent.Type.MouseMove \
                and event.buttons() & Qt.MouseButton.LeftButton:
            self._update_bubble_autoscroll(event)
            return False
        if obj.property("chatBubble") and event.type() == QEvent.Type.MouseButtonRelease:
            self._stop_bubble_autoscroll()
            return False
        is_child = (
            isinstance(obj, QWidget)
            and obj is not self._input_edit
            and not isinstance(obj, QSplitterHandle)
            and self._content_frame.isAncestorOf(obj)
        )
        # 悬停光标切换跳过带专用光标的控件：输入框及其 viewport 保留
        # IBeam 文本光标、发送按钮保留手型、拖拽条保留上下调整光标
        has_own_cursor = (
            isinstance(obj, QWidget)
            and (self._input_edit.isAncestorOf(obj)
                 or obj is self._input_edit
                 or obj is self._send_btn
                 or obj is getattr(self, '_attach_btn', None)
                 or obj is getattr(self, '_attach_strip', None)
                 or (getattr(self, '_attach_strip', None) is not None
                     and self._attach_strip.isAncestorOf(obj))
                 or obj is self._input_resize_handle)
        )
        is_hover_target = (is_child or obj is self._input_edit) and not has_own_cursor

        # 子控件（内容容器及其后代、输入框）上的边缘按下：子控件占满窗口，
        # 不拦截的话边缘按下事件到不了窗口，缩放无法启动。
        # 输入框贴底边，必须纳入拦截，否则底边/底角选不中（用户反馈边缘难选）
        if (
            (is_child or obj is self._content_frame
             or obj is self._input_edit
             or self._input_edit.isAncestorOf(obj))
            and not isinstance(obj, (QAbstractButton, QAbstractSlider))
            and event.type() == event.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            pos = self.mapFromGlobal(obj.mapToGlobal(event.position().toPoint()))
            edge = self._edge_at(pos)
            if edge and not self._is_maximized and not self._resize_blocked_child_at(pos):
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = self.geometry()
                self.setCursor(self._resize_cursor(edge))
                self.grabMouse()  # 拖出控件/窗口外仍能收到移动与释放
                return True

        # 悬停同步缩放光标；边缘命中优先于控件自有光标（输入框贴底边也要
        # 显示缩放光标），离开边缘立即还原（行为同翻译窗口）
        if (is_child or obj is self._content_frame
                or obj is self._input_edit
                or self._input_edit.isAncestorOf(obj)) \
                and event.type() == event.Type.MouseMove \
                and not self._resize_edge and not self._is_dragging:
            pos = self.mapFromGlobal(obj.mapToGlobal(event.position().toPoint()))
            edge = self._edge_at(pos)
            if edge and not self._is_maximized \
                    and not self._resize_blocked_child_at(pos):
                cursor = self._resize_cursor(edge)
                self.setCursor(QCursor(cursor))
                obj.setCursor(QCursor(cursor))
            elif is_hover_target:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
                obj.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        elif is_hover_target and event.type() == event.Type.Leave:
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            obj.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

        if obj is self._message_scroll.viewport() \
                and event.type() == event.Type.Resize:
            # 视口尺寸变化会改 range 但与新增内容无关：标记基线待定，
            # 期间的 rangeChanged 不点亮未读且持续重基水位（review P2-2）
            self._jump_baseline_pending = True
            self._update_jump_btn()
            QTimer.singleShot(0, self._finish_jump_baseline)

        # D 聚焦光晕：输入框尺寸/位置变化时同步光晕几何；聚焦/失焦淡入淡出
        if (obj is self._input_box or obj is self._input_edit) \
                and event.type() == event.Type.Resize:
            self._position_input_glow()
        if obj is self._input_edit and event.type() == event.Type.FocusIn:
            self._animate_input_glow(1.0)
        if obj is self._input_edit and event.type() == event.Type.FocusOut:
            self._animate_input_glow(0.0)

        if obj is self._input_edit and event.type() == event.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    return False  # Shift+Enter 换行
                self.send_message()
                return True
            if event.key() == Qt.Key.Key_Escape:
                # 输入框聚焦时 Esc = 停止生成（Open WebUI 同款固定快捷键）
                if self._worker is not None and self._worker.isRunning():
                    self._stop_generation()
                    return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # D 输入框聚焦光晕
    # ------------------------------------------------------------------
    def _position_input_glow(self):
        """光晕与输入框同几何（画在边框内侧），随内容长高/拖拽实时跟随"""
        glow = getattr(self, '_input_glow', None)
        if glow is None:
            return
        glow.setGeometry(self._input_edit.geometry())
        glow.raise_()
        self._send_btn.raise_()
        self._attach_btn.raise_()

    def _animate_input_glow(self, target: float):
        """聚焦 160ms 淡入 / 失焦 140ms 淡出（PreciseAnimDriver 手动 scrub）"""
        glow = getattr(self, '_input_glow', None)
        if glow is None:
            return
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        from PyQt6 import sip
        if self._input_glow_drv is not None:
            stop_driver(self._input_glow_drv)
            self._input_glow_drv = None
        if abs(glow._alpha - target) < 0.01:
            glow.set_alpha(target)
            return
        self._position_input_glow()
        _start = glow._alpha
        _ms = 160 if target > 0 else 140

        def _apply(v):
            if sip.isdeleted(glow):
                return
            glow.set_alpha(float(v))

        def _done():
            self._input_glow_drv = None
            if not sip.isdeleted(glow):
                glow.set_alpha(target)

        self._input_glow_drv = animate_float(
            self, _start, target, _ms, _apply, on_finished=_done)

    # ------------------------------------------------------------------
    # 发送图标按钮
    # ------------------------------------------------------------------
    def _position_send_btn(self):
        """发送图标固定在输入框右下角，图片附件图标固定在左下角。
        输入框出现纵向滚动条时再左让一条滚动条宽，避免图标压在滚动条上
        （用户实机反馈重叠）；滚动条显隐由 rangeChanged 触发重定位。"""
        w = self._input_box.width()
        h = self._input_box.height()
        bw = self._send_btn.width()
        bh = self._send_btn.height()
        _sb = self._input_edit.verticalScrollBar()
        if _sb.isVisible():
            # 以滚动条实际左缘为界再留 4px，图标绝不压条
            _limit = _sb.mapTo(self._input_box, QPoint(0, 0)).x() - 4
        else:
            _limit = w - 8
        self._send_btn.move(_limit - bw, h - bh - 6)
        self._send_btn.raise_()
        ab = getattr(self, '_attach_btn', None)
        if ab is not None:
            ab.move(8, h - ab.height() - 6)
            ab.raise_()

    # ------------------------------------------------------------------
    # 气泡拖动选择自动滚动
    # ------------------------------------------------------------------
    def _update_bubble_autoscroll(self, event):
        """气泡选中文字拖出消息区视口边缘：按超出量持续自动滚动"""
        vp = self._message_scroll.viewport()
        y = vp.mapFromGlobal(event.globalPosition().toPoint()).y()
        vp_h = vp.height()
        if y < 0:
            direction = -1
            over = -y
        elif y > vp_h:
            direction = 1
            over = y - vp_h
        else:
            self._stop_bubble_autoscroll()
            return
        self._selection_scroll_dir = direction
        # 越靠外越快：4~48px/25ms，手感接近 QTextEdit 边缘拖动选择
        self._selection_scroll_step = max(4, min(48, over // 4))
        self._selection_scroll_timer.start()

    def _stop_bubble_autoscroll(self):
        """停止气泡拖动选择的自动滚动"""
        self._selection_scroll_dir = 0
        self._selection_scroll_timer.stop()

    def _bubble_autoscroll_tick(self):
        """自动滚动定时器每 tick：按方向滚动消息区（先停平滑动画防拉回）"""
        if self._selection_scroll_dir == 0:
            self._selection_scroll_timer.stop()
            return
        bar = self._message_scroll.verticalScrollBar()
        self._message_scroll.stopSmooth()
        target = bar.value() + self._selection_scroll_dir * self._selection_scroll_step
        target = max(bar.minimum(), min(bar.maximum(), target))
        if target != bar.value():
            bar.setValue(target)

    def _make_send_icon(self, color: str) -> QIcon:
        """自绘纸飞机发送图标（QPainterPath，随主题色重建）"""
        from PyQt6.QtGui import QPixmap
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        path = QPainterPath()
        path.moveTo(12, 32)   # 左尖
        path.lineTo(52, 14)   # 上翼
        path.lineTo(38, 32)   # 内凹
        path.lineTo(52, 50)   # 下翼
        path.closeSubpath()
        p.drawPath(path)
        p.end()
        return QIcon(pm)

    def _make_stop_icon(self, color: str) -> QIcon:
        """自绘停止图标（圆角实心方块，生成期替换纸飞机）"""
        from PyQt6.QtGui import QPixmap
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(20, 20, 24, 24, 4, 4)
        p.end()
        return QIcon(pm)

    def _on_send_clicked(self):
        """发送键 dual-mode：空闲=发送，生成中=停止（保留已生成的部分）"""
        if getattr(self, '_send_is_stop', False):
            self._stop_generation()
        else:
            self.send_message()

    def _stop_generation(self):
        """用户主动停止：把已流出的部分定稿保存，再取消 worker。
        与切会话/关窗的 _cancel_worker（丢弃未完成输出）区分。"""
        sid = self._current_session_id
        partial = self._stream_buffer
        reasoning = self._reasoning_buffer
        if sid and (partial.strip() or reasoning.strip()):
            self._store.update_last_assistant_message(sid, partial, reasoning)
        self._cancel_worker()

    def _set_send_enabled(self, enabled: bool):
        """发送/附件按钮状态：生成中发送键切换为「停止」（仍可点击），
        附件键禁用；空闲恢复纸飞机。"""
        self._send_is_stop = not enabled
        self._send_btn.setEnabled(True)
        if hasattr(self, '_send_icon'):
            if enabled:
                self._send_btn.setIcon(self._send_icon)
                self._send_btn.setToolTip(t('发送'))
            else:
                self._send_btn.setIcon(
                    getattr(self, '_stop_icon', self._send_icon_disabled))
                self._send_btn.setToolTip(t('停止生成'))
        ab = getattr(self, '_attach_btn', None)
        if ab is not None:
            ab.setEnabled(enabled)
            if hasattr(self, '_attach_icon'):
                ab.setIcon(self._attach_icon if enabled else self._attach_icon_disabled)

    # ------------------------------------------------------------------
    # 图片附件
    # ------------------------------------------------------------------
    def _update_attach_state(self):
        """附件数变化时刷新按钮提示"""
        n = self._attach_strip.count()
        self._attach_btn.setToolTip(
            t('已添加 {0} 张图片（最多 {1} 张）', n, MAX_ATTACHMENTS) if n
            else t('添加图片（也可 Ctrl+V 粘贴或拖拽图片文件）'))

    def _attach_image(self, image):
        """收到一张图片（粘贴/截图/选择文件）→ 进缩略图条"""
        if image is None or image.isNull():
            return
        if self._worker and self._worker.isRunning():
            return
        if not self._attach_strip.add_image(image):
            self._show_tool_status(
                t('最多同时发送 {0} 张图片', MAX_ATTACHMENTS)
                if self._attach_strip.count() >= MAX_ATTACHMENTS
                else t('图片无效，无法添加'))
            return
        self._input_edit.setFocus()

    def _attach_files(self, paths):
        if self._worker and self._worker.isRunning():
            return
        if self._attach_strip.add_files(paths):
            self._input_edit.setFocus()

    def _on_attach_clicked(self):
        """附件按钮菜单：选择文件 / 粘贴剪贴板 / 截图"""
        if self._worker and self._worker.isRunning():
            return
        menu = QMenu(self)
        menu.addAction(t('选择图片文件…'), self._pick_image_files)
        menu.addAction(t('粘贴剪贴板图片'), self._paste_clipboard_image)
        menu.addAction(t('截图'), self._capture_screenshot)
        menu.exec(QCursor.pos())

    def _pick_image_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, t('选择图片'), '',
            t('图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;所有文件 (*)'))
        if paths:
            self._attach_files(paths)

    def _paste_clipboard_image(self):
        md = QApplication.clipboard().mimeData()
        if md.hasImage():
            img = md.imageData()
            if isinstance(img, QPixmap):
                img = img.toImage()
            self._attach_image(img)
            return
        urls = ChatInputEdit._image_urls(md)
        if urls:
            self._attach_files(urls)
            return
        self._show_tool_status(t('剪贴板里没有图片'))

    def _capture_screenshot(self):
        """框选截屏（隐藏本窗口避免入镜），结果进缩略图条"""
        try:
            from .screenshot import capture_region
        except ImportError:
            from src.ui.screenshot import capture_region
        img = capture_region(hide_windows=[self])
        if img is not None and not img.isNull():
            self._attach_image(img)

    # ------------------------------------------------------------------
    # 会话管理
    # ------------------------------------------------------------------
    def _ensure_session(self):
        sessions = self._store.list_sessions()
        if sessions:
            self._select_session(sessions[0]['id'])
        else:
            self._on_new_session(select=True)

    def _fill_session_item(self, item, s):
        """按当前侧栏宽度填条目两行文本/tooltip/数据（重刷与行内重命名收尾共用）"""
        title = (s.get('title') or t('新对话')).strip() or t('新对话')
        pinned = bool(s.get('pinned'))
        pin_prefix = "📌 " if pinned else ""
        fm = self._session_list.fontMetrics()
        title_w = getattr(self, '_session_list_title_w', 160)
        avail = title_w - (fm.horizontalAdvance(pin_prefix) if pinned else 0)
        elided = fm.elidedText(title, Qt.TextElideMode.ElideRight, max(avail, 24))
        try:
            when = datetime.fromtimestamp(s.get('updated_at', 0) / 1000).strftime('%m-%d %H:%M')
        except Exception:
            when = ""
        item.setText(f"{pin_prefix}{elided}\n{when}")
        item.setToolTip(title)
        item.setData(Qt.ItemDataRole.UserRole, s['id'])
        item.setData(Qt.ItemDataRole.UserRole + 1, title)  # 完整标题（重命名预填用）
        item.setData(Qt.ItemDataRole.UserRole + 2, pinned)  # 置顶标记（委托画📌）
        item.setData(Qt.ItemDataRole.UserRole + 3,
                     s['id'] in getattr(self, '_unread_sessions', ()))  # 未读点

    def _mark_session_unread(self, sid, unread=True):
        """后台会话落新消息 → 条目未读点；切到该会话/进窗口看到它 → 清。

        只改该行数据 role + 视口重绘，不整表重刷（重刷会销毁行内重命名编辑框）"""
        if unread:
            self._unread_sessions.add(sid)
        else:
            self._unread_sessions.discard(sid)
        for i in range(self._session_list.count()):
            it = self._session_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == sid:
                it.setData(Qt.ItemDataRole.UserRole + 3, bool(unread))
                break
        self._session_list.viewport().update()

    def _reload_session_list(self):
        current_sid = self._current_session_id
        # 标题按侧栏当前可视宽度省略（预留垃圾桶按钮区与条目内边距），避免条目超宽截断圆角
        list_w = max(self._session_list.viewport().width(), 100)
        title_w = max(list_w - SessionItemDelegate.DELETE_ZONE_WIDTH - 16, 48)
        self._session_list_title_w = title_w
        fm = self._session_list.fontMetrics()
        self._session_list.clear()
        query = getattr(self, '_session_search_text', '')
        for s in self._store.list_sessions():
            title = (s.get('title') or t('新对话')).strip() or t('新对话')
            if query and query not in title.casefold():
                continue
            item = QListWidgetItem()
            self._fill_session_item(item, s)
            self._session_list.addItem(item)
            if s['id'] == current_sid:
                # clear() 会丢 currentRow：用 setCurrentItem 恢复，
                # 否则发送/定稿重刷列表后选中条消失（看起来没焦点）。
                # 重刷不是用户切换：屏蔽信号走瞬时同步，不启动滑条动画
                self._session_list.blockSignals(True)
                self._session_list.setCurrentItem(item)
                self._session_list.blockSignals(False)
        # 重刷后布局未定稿，visualItemRect 可能还是空：下一帧再同步一次
        # 选中条位置，保证 accent 条落在正确行
        self._sync_session_selection_instant(self._session_list.currentRow())
        QTimer.singleShot(0, lambda: self._sync_session_selection_instant(
            self._session_list.currentRow()))
        # 布局定稿后按真实 chrome 校正输入框高度（show 前 viewport 尺寸退化，
        # 自适应量 chrome 会失真；可见后的首次 docSizeChanged 也可能早于布局）
        QTimer.singleShot(0, self._fit_input_height)

    def _on_splitter_moved(self, pos, index):
        """拖动分割条调整侧栏宽度后，按新宽度重排会话条目的标题省略"""
        self._reload_session_list()
        self._relayout_timer.start()

    def _on_new_session(self, select: bool = True):
        session = self._store.create_session()
        self._reload_session_list()
        if select:
            self._select_session(session['id'])

    def _on_session_item_clicked(self, item: QListWidgetItem):
        # 点击条目右 zone：上半铅笔 → 行内重命名，下半垃圾桶 → 删除；其余区域切换会话
        rect = self._session_list.visualItemRect(item)
        if rect.isValid():
            hit = SessionItemDelegate.hit_icon(
                rect, self._session_list.viewport().mapFromGlobal(QCursor.pos()))
            if hit == 'delete':
                self._delete_session(item.data(Qt.ItemDataRole.UserRole))
                return
            if hit == 'rename':
                self._begin_inline_rename(item.data(Qt.ItemDataRole.UserRole))
                return
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid and sid != self._current_session_id:
            self._select_session(sid)

    def _on_session_current_changed(self, row):
        """高亮行变化（含按住拖动扫过）即切换右侧会话，保持焦点与内容一致。
        重刷列表时 setCurrentItem 已 blockSignals，不会误触发；
        点在垃圾桶删除区时不切换（随后 itemClicked 走删除）。"""
        if row < 0:
            return
        item = self._session_list.item(row)
        if item is None:
            return
        rect = self._session_list.visualItemRect(item)
        if rect.isValid() and SessionItemDelegate.hit_icon(
                rect, self._session_list.viewport().mapFromGlobal(QCursor.pos())) is not None:
            return  # 右 zone 图标点击由 itemClicked 处理，不触发切换
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid and sid != self._current_session_id:
            self._select_session(sid)

    def _on_session_search_changed(self, text):
        self._session_search_text = (text or '').strip().casefold()
        # 过滤态下拖拽排序会对子集写回 order，禁用
        self._session_list.setDragEnabled(not self._session_search_text)
        self._reload_session_list()

    def _on_session_rows_moved(self, *args):
        """拖拽落点后把可见顺序写回存储（搜索态已禁用拖拽，此处必为全量）；
        下一帧重刷让视觉与存储排序（置顶组优先）一致"""
        ids = [self._session_list.item(i).data(Qt.ItemDataRole.UserRole)
               for i in range(self._session_list.count())]
        self._store.reorder_sessions(ids)
        QTimer.singleShot(0, self._reload_session_list)

    def _on_load_earlier(self):
        """「加载更早消息」：扩大首屏窗口并重渲染，滚到顶看旧消息"""
        self._msg_render_limit = getattr(self, '_msg_render_limit', 60) + 60
        self._render_messages()
        self._message_scroll.verticalScrollBar().setValue(0)

    def _refresh_ctx_usage(self):
        """上下文 token 用量可视化：估算当前会话上下文 / 配置窗口 · 占比。
        与 ChatWorker 同口径（图片按固定成本、摘要计入），≥70% 用告警色。"""
        lbl = getattr(self, '_ctx_usage_label', None)
        if lbl is None:
            return
        sid = self._current_session_id
        if not sid:
            lbl.setText("")
            return
        msgs = self._store.get_context_messages(sid)
        summary = (self._store.get_session(sid) or {}).get('summary') or ''
        toks = _estimate_api_tokens(msgs) + (estimate_tokens(summary) + 4 if summary else 0)
        limit = max(4096, int(self._config.get('chat.model_context_limit', 32768)))
        pct = min(100, int(toks * 100 / limit))

        def _k(n):
            return f"{n / 1000:.1f}k" if n >= 1000 else str(n)

        th = get_theme()
        col = th.get('warning_color', th['accent_color']) if pct >= 70 else th['text_muted']
        lbl.setText(t('上下文 {0} / {1} · {2}%', _k(toks), _k(limit), pct))
        lbl.setStyleSheet(
            f"color: {col}; font-size: {_T.TYPE_CAPTION}px; background: transparent;")

    def _sync_session_selection_instant(self, row):
        """瞬时同步选中条（重刷列表/进窗口用）：不启动动画驱动，
        避免静置期仍持有系统定时器精度（A10 口径）。"""
        dlg = self._session_list.itemDelegate()
        item = self._session_list.item(row) if row >= 0 else None
        dlg._sel_row = row
        if item is None:
            dlg._sel_p = 0.0
            dlg._bar_y = None
        else:
            dlg._sel_p = 1.0
            dlg._bar_y = float(self._session_list.visualItemRect(item).top())
        self._session_list.viewport().update()

    def _animate_session_selection(self, row):
        """选中行背景 120ms 淡入 + 左侧 accent 条 160ms 滑过去。"""
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        dlg = self._session_list.itemDelegate()
        item = self._session_list.item(row) if row >= 0 else None
        new_top = float(self._session_list.visualItemRect(item).top()) if item is not None else None
        old_top = getattr(dlg, '_bar_y', None)
        dlg._sel_row = row
        for drv in getattr(dlg, '_sel_drvs', ()):
            stop_driver(drv)
        drvs = []
        if new_top is None:
            dlg._sel_p = 0.0
            dlg._bar_y = None
            self._session_list.viewport().update()
            return
        if old_top is None:
            old_top = new_top
            dlg._sel_p = 1.0
        else:
            dlg._sel_p = 0.0
            drvs.append(animate_float(dlg, 0.0, 1.0, 120,
                                      lambda v: setattr(dlg, '_sel_p', v)))
        drvs.append(animate_float(dlg, old_top, new_top, 160,
                                  lambda v: setattr(dlg, '_bar_y', v)))
        dlg._sel_drvs = drvs
        # 每帧重绘视口（动画最长 160ms，220ms 后停刷新计时器）
        tick = QTimer(self)
        tick.setInterval(8)
        tick.timeout.connect(self._session_list.viewport().update)
        tick.start()
        QTimer.singleShot(220, lambda: (tick.stop(), tick.deleteLater()))

    def _delete_session(self, sid):
        if not sid:
            return
        self._unread_sessions.discard(sid)
        _e = self._view_cache.pop(sid, None)
        if _e is not None and _e['container'] is not self._message_container:
            _e['container'].deleteLater()

        def finish():
            self._store.delete_session(sid)
            if sid == self._current_session_id:
                self._current_session_id = None
            self._reload_session_list()
            self._ensure_session()

        row = next((i for i in range(self._session_list.count())
                    if self._session_list.item(i).data(Qt.ItemDataRole.UserRole) == sid),
                   None)
        if row is None or not self._session_list.isVisible():
            finish()
            return
        fade_remove_row(self._session_list, row, finish,
                        text_color=get_theme()['text_primary'],
                        collapse=False)  # 只淡出不缩高度（用户反馈删除会「缩一下」）

    def _select_session(self, session_id: str):
        # 切会话不取消生成：在跑 worker 挂后台继续，切回再接管（用户反馈
        # 「切走再切回像被取消」）。仅用户主动停止/关窗才 _cancel_worker。
        self._detach_worker_to_bg()
        # 切到该会话即视为已读：清未读点（只改该行，不整表重刷）
        self._mark_session_unread(session_id, False)
        # 切会话时丢弃未发送的图片附件，避免误发到别的会话
        _strip = getattr(self, '_attach_strip', None)
        if _strip is not None:
            _strip.clear()
        self._current_session_id = session_id
        self._msg_render_limit = 60  # 切会话重置首屏窗口
        session = self._store.get_session(session_id)
        skill_name = session.get('skill', '') if session else ''
        self._update_skill_button(skill_name)
        # 同步列表选中态：必须 setCurrentItem（只 setSelected 不会改
        # currentRow，委托的 accent 条/淡底靠 currentRowChanged 驱动，
        # 于是新建/进入窗口时条目看起来「没焦点」）
        for i in range(self._session_list.count()):
            item = self._session_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == session_id:
                self._session_list.setCurrentItem(item)
                self._session_list.scrollToItem(item)
                break
        # 切会话即已读：清浮标未读态；新会话 range 与旧会话无关，基线待定
        # 期间的 rangeChanged 不点亮（review P2-2，避免带着旧水位误点亮）
        self._jump_unread = False
        self._jump_baseline_pending = True
        self._render_messages()
        QTimer.singleShot(0, self._finish_jump_baseline)
        self._update_jump_dot()
        self._reattach_bg(session_id)
        self._refresh_ctx_usage()

    def _on_session_context_menu(self, pos):
        item = self._session_list.itemAt(pos)
        if not item:
            return
        sid = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        is_pinned = bool((self._store.get_session(sid) or {}).get('pinned'))
        pin_act = menu.addAction(t('取消置顶') if is_pinned else t('置顶'))
        rename_act = menu.addAction(t('重命名'))
        delete_act = menu.addAction(t('删除'))
        chosen = menu.exec(self._session_list.mapToGlobal(pos))
        if chosen == pin_act:
            self._store.set_session_pinned(sid, not is_pinned)
            self._reload_session_list()
        elif chosen == rename_act:
            self._begin_inline_rename(sid)
        elif chosen == delete_act:
            self._delete_session(sid)

    def _begin_inline_rename(self, sid):
        """行内重命名：右键菜单或条目右上铅笔图标共用。Esc 取消、回车/失焦提交"""
        # 旧编辑框无需在这里预收尾：新框 setFocus 会让旧框失焦自行提交，其收尾
        # 只就地更新该行、不整表重刷，不会伤到新框（review P2）
        session = self._store.get_session(sid) or {}
        old_title = (session.get('title') or t('新对话')).strip() or t('新对话')
        item = next((self._session_list.item(i)
                     for i in range(self._session_list.count())
                     if self._session_list.item(i).data(Qt.ItemDataRole.UserRole) == sid), None)
        if item is None:
            return
        th = get_theme()
        ed = _InlineRenameEdit(old_title)
        ed.setStyleSheet(
            f"QLineEdit {{ background: {th['input_bg']}; color: {th['text_primary']}; "
            f"border: 1px solid {th['accent_color']}; border-radius: {_T.R_SMALL}px; "
            f"padding: 2px 6px; font-size: {_T.TYPE_BODY}px; }}")
        # 守卫按框而非全局：两个编辑框短暂并存时（旧框待收尾、新框已开），
        # 旧框失焦提交不能把新框的提交守卫一并关掉
        def _commit():
            if getattr(ed, '_rename_done', False):
                return
            ed._rename_done = True
            txt = ed.text().strip()
            if txt and txt != old_title:
                self._store.rename_session(sid, txt)
            self._schedule_rename_teardown(ed)

        def _cancel():
            if getattr(ed, '_rename_done', False):
                return
            ed._rename_done = True
            self._schedule_rename_teardown(ed)

        ed.cancelled.connect(_cancel)
        ed.editingFinished.connect(_commit)
        self._session_list.setItemWidget(item, ed)
        ed.setFocus()
        ed.selectAll()

    def _schedule_rename_teardown(self, ed):
        # 失焦提交发生在 focusOutEvent 栈内：同步 removeItemWidget/clear 会删掉
        # 正在执行事件的编辑框（use-after-free），推到下一帧收尾
        QTimer.singleShot(0, lambda: self._teardown_rename(ed))

    def _teardown_rename(self, ed):
        if getattr(ed, '_rename_torn', False):
            return
        ed._rename_torn = True
        # 先脱离 viewport 所有权：removeItemWidget/clear 会自行销毁 item
        # widget，若再叠一个 deleteLater 就是双重释放（实机崩溃）
        ed.setParent(None)
        # 按身份反查 item：不持旧 item 引用（提交与收尾之间列表可能被别的路径
        # 重刷，旧 item 已销毁，直接用会 RuntimeError）。就地更新该行而不整表
        # 重刷：重刷会销毁其它行正开着的编辑框（review P2）
        removed = False
        try:
            for i in range(self._session_list.count()):
                it = self._session_list.item(i)
                if self._session_list.itemWidget(it) is ed:
                    # removeItemWidget 会自行销毁旧 widget：之后再叠
                    # deleteLater 就是双重释放（第二次 deferred delete 落在
                    # 已释放内存上，硬崩溃）
                    self._session_list.removeItemWidget(it)
                    removed = True
                    s = self._store.get_session(it.data(Qt.ItemDataRole.UserRole))
                    if s:
                        self._fill_session_item(it, s)
                    break
        except RuntimeError:
            pass
        if not removed:
            ed.deleteLater()

    def _on_clear_context(self):
        if self._current_session_id:
            self._cancel_worker()
            self._store.clear_messages(self._current_session_id)
            # 上下文从零开始：会话名一并重置，滚动摘要同步清空避免残留旧语境
            self._store.rename_session(self._current_session_id, t('新对话'))
            self._store.set_session_summary(self._current_session_id, "", 0)
            self._reload_session_list()
            self._render_messages()

    # ------------------------------------------------------------------
    # Skills
    # ------------------------------------------------------------------
    def _refresh_skills(self):
        self._skill_menu.clear()
        manager = get_skill_manager()
        skills = manager.load_skills()

        # 技能执行总开关（与 MCP 菜单的"启用 MCP 工具"对应）
        enable_act = self._skill_menu.addAction(t('启用技能执行'))
        enable_act.setCheckable(True)
        enable_act.setChecked(self._config.get('skills.enabled', False))
        enable_act.toggled.connect(self._on_toggle_skills_enabled)
        self._skill_menu.addSeparator()

        none_act = self._skill_menu.addAction(t('无技能'))
        none_act.setCheckable(True)
        current = self._current_skill_name()
        none_act.setChecked(not current)
        none_act.triggered.connect(lambda: self._activate_skill(""))

        if skills:
            self._skill_menu.addSeparator()
        for skill in skills:
            label = skill.name + (f"（{skill.description[:20]}）" if skill.description else "")
            act = self._skill_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(current == skill.name)
            act.triggered.connect(lambda checked=False, n=skill.name: self._activate_skill(n))

        self._skill_menu.addSeparator()
        open_dir_act = self._skill_menu.addAction(t('打开 skills 目录…'))
        open_dir_act.triggered.connect(
            lambda: os.startfile(str(manager.skills_dir))
        )
        # 技能按钮宽度按全部已知技能名预留，切换技能不跳宽
        try:
            from .busy import reserve_width
        except ImportError:
            from src.ui.busy import reserve_width
        reserve_width(self._skill_combo,
                      [t('无技能')] + [t('技能: {0}', s.name) for s in skills])

    def _current_skill_name(self) -> str:
        session = self._store.get_session(self._current_session_id) if self._current_session_id else None
        return (session or {}).get('skill', '')

    def _update_skill_button(self, skill_name: str):
        label = t('技能: {0}', skill_name) if skill_name else t('无技能')
        self._skill_combo.setText(label)
        # 换技能不换宽度：预留已知文案最大需求
        try:
            from .busy import reserve_width
        except ImportError:
            from src.ui.busy import reserve_width
        reserve_width(self._skill_combo, [label, t('无技能')])

    def _activate_skill(self, skill_name: str):
        if self._current_session_id:
            self._store.set_session_skill(self._current_session_id, skill_name)
        self._update_skill_button(skill_name)
        self._refresh_skills()
        if skill_name:
            log_info(f"对话激活技能: {skill_name}")

    # ------------------------------------------------------------------
    # MCP 菜单
    # ------------------------------------------------------------------
    def _refresh_mcp_menu(self):
        self._mcp_menu.clear()
        manager = get_mcp_manager()

        enable_act = self._mcp_menu.addAction(t('启用 MCP 工具'))
        enable_act.setCheckable(True)
        enable_act.setChecked(self._config.get('mcp.enabled', False))
        enable_act.toggled.connect(self._on_toggle_mcp_enabled)

        self._mcp_menu.addSeparator()

        if not manager.available:
            self._mcp_menu.addAction(t('未安装 mcp 包（pip install mcp）')).setEnabled(False)
        elif self._mcp_connecting or manager.reconnecting:
            self._mcp_menu.addAction(t('⏳ 正在连接 MCP 服务器…')).setEnabled(False)
        else:
            statuses = manager.server_statuses()
            if not statuses:
                self._mcp_menu.addAction(t('未配置 MCP 服务器')).setEnabled(False)
            disabled_tools = set(self._config.get('mcp.disabled_tools', []) or [])
            tools_by_server = {}
            for tool in manager.list_tools():
                tools_by_server.setdefault(tool.server, []).append(tool)
            for st in statuses:
                if st.connected:
                    server_tools = tools_by_server.get(st.name, [])
                    sub = StayOpenMenu(
                        t('✓ {0}（{1} 个工具）', st.name, len(server_tools)), self._mcp_menu)
                    self._mcp_menu.addMenu(sub)
                    if not server_tools:
                        sub.addAction(t('（无工具）')).setEnabled(False)
                    for tool in server_tools:
                        tid = f"{tool.server}/{tool.name}"
                        act = sub.addAction(tool.name)
                        act.setCheckable(True)
                        act.setChecked(tid not in disabled_tools)
                        act.setToolTip((tool.description or "").strip() or t('（无描述）'))
                        act.toggled.connect(
                            lambda checked, _tid=tid: self._on_toggle_mcp_tool(_tid))
                else:
                    label = f"✗ {st.name}：{st.error[:30] or t('连接失败')}"
                    act = self._mcp_menu.addAction(label)
                    act.setEnabled(False)
                    # 完整失败原因悬停可见（详细错误也已写入日志）
                    act.setToolTip(st.error or t('连接失败'))

        self._mcp_menu.addSeparator()
        reconnect_act = self._mcp_menu.addAction(t('重新连接'))
        reconnect_act.triggered.connect(self._on_mcp_reconnect)
        open_cfg_act = self._mcp_menu.addAction(t('打开配置文件…'))
        open_cfg_act.triggered.connect(
            lambda: os.startfile(str(manager.config_path))
        )

        self._update_mcp_btn_text()

    def _update_mcp_btn_text(self):
        """按钮计数只统计启用中的工具；停用某工具后数字随之变化"""
        manager = get_mcp_manager()
        tools = manager.list_tools()
        _disabled = set(self._config.get('mcp.disabled_tools', []) or [])
        enabled_tools = [tool for tool in tools
                         if f"{tool.server}/{tool.name}" not in _disabled]
        if self._mcp_connecting or manager.reconnecting:
            self._mcp_btn.setText(t('MCP（连接中…）'))
        else:
            self._mcp_btn.setText(
                t('MCP（{0}）', len(enabled_tools)) if enabled_tools else "MCP")
        # 计数/连接中换文案不换宽度：按最大可能计数预留
        try:
            from .busy import reserve_width
        except ImportError:
            from src.ui.busy import reserve_width
        reserve_width(self._mcp_btn,
                      ['MCP', t('MCP（连接中…）'), t('MCP（{0}）', len(tools))])

    def _on_toggle_mcp_enabled(self, checked: bool):
        self._config.set('mcp.enabled', checked)
        self._config.save()

    def _on_toggle_skills_enabled(self, checked: bool):
        self._config.set('skills.enabled', checked)
        self._config.save()
        self._refresh_skills()

    def _on_toggle_mcp_tool(self, tool_id: str):
        """启用/停用单个 MCP 工具（停用后不再注入给模型），持久保存"""
        disabled = list(self._config.get('mcp.disabled_tools', []) or [])
        if tool_id in disabled:
            disabled.remove(tool_id)
            log_info(f"MCP 工具启用: {tool_id}")
        else:
            disabled.append(tool_id)
            log_info(f"MCP 工具停用: {tool_id}")
        self._config.set('mcp.disabled_tools', disabled)
        self._config.save()
        # 勾选状态已由点击本身翻转，菜单保持展开，只需更新按钮计数
        self._update_mcp_btn_text()

    def _on_mcp_reconnect(self):
        manager = get_mcp_manager()
        if manager.reconnecting:
            return
        # 立即进入「连接中」状态；完成后 done 事件自动回主线程刷新最终结果。
        # reconnect() 内部会在未启动时自动走首次启动流程，不能再额外调 start()，
        # 否则两条连接流程并发（重复拉起子进程）
        self._mcp_connecting = True
        self._refresh_mcp_menu()
        manager.reconnect()

    def _on_mcp_status_event(self, event: str):
        """MCP 后台线程的连接状态事件（经信号已切回主线程），实时刷新菜单与按钮"""
        if event.startswith("done:"):
            self._mcp_connecting = False
        self._refresh_mcp_menu()

    # ------------------------------------------------------------------
    # 消息渲染与发送
    # ------------------------------------------------------------------
    def _use_suggestion(self, text: str):
        self._input_edit.setPlainText(text)
        self._input_edit.setFocus()

    def _stash_current_scroll(self):
        """脱挂当前容器前把阅读位置/贴底态记进它自己的缓存条目（review P3）。
        布局此刻已结算，读值才准；建容器当帧读是未结算旧值。"""
        owner = next((k for k, v in self._view_cache.items()
                      if v['container'] is self._message_container), None)
        if owner is None:
            return
        b = self._message_scroll.verticalScrollBar()
        self._view_cache[owner]['scroll'] = b.value()
        self._view_cache[owner]['at_bottom'] = b.value() >= b.maximum() - 30

    def _render_messages(self, streaming_extra: str = "", streaming_reasoning: str = "",
                         force_scroll: bool = False, reasoning_plain: bool = False):
        # 重建会销毁思考框等滚动条：先停掉挂在旧滚动条上的追底动画，
        # 否则动画回调访问已删除的 QScrollBar（切会话时崩溃）。
        self._cancel_main_follow_anim()
        self._cancel_reason_follow_anim()
        self._release_hist_labels()   # 重建将销毁旧标签，先解除高度冻结
        session = self._store.get_session(self._current_session_id) if self._current_session_id else None
        messages = (session or {}).get('messages', [])
        # C 入场动效仅针对「同会话新增消息」（发送/定稿）：全量重渲染不逐条
        # 动画；切会话即使消息数变多也不动画（review P2-1：旧版只比条数，
        # 切到更长会话会让历史末行误淡入）
        _animate_new = (
            self._current_session_id == getattr(self, '_prev_render_sid', None)
            and len(messages) > getattr(self, '_prev_render_count', 0))
        self._prev_render_sid = self._current_session_id
        self._prev_render_count = len(messages)
        self._last_hist_row = None
        self._last_hist_lbl = None

        # 只有用户停留在底部附近时才自动跟随滚动（修复生成时向上滚动导致的闪烁）
        bar = self._message_scroll.verticalScrollBar()
        stick = force_scroll or bar.value() >= bar.maximum() - 30

        # 计算视口宽度，用于限制气泡最大宽（避免 QLabel 富文本因无宽度
        # 约束而撑宽容器 → 水平溢出 → 文字被截断）
        vp_w = self._message_scroll.viewport().width()
        layout_margins = self._message_layout.contentsMargins()
        usable = max(vp_w - layout_margins.left() - layout_margins.right(), 200)
        self._last_render_width = usable

        # 会话视图缓存命中：内容/宽度/生成态都没变 → 直接重挂已布局好的
        # 容器并恢复滚动位置，零重建（长代码会话反复点击不再卡）
        sid = self._current_session_id
        pending = (self._worker is not None and self._worker.isRunning()
                   and not streaming_extra.strip() and not streaming_reasoning.strip())
        streaming = bool(streaming_extra or streaming_reasoning or pending)
        if not streaming:
            self._stream_row_animated = False
        # 签名含首屏窗口 limit 与主题/字号：点「加载更早」只改 limit、换主题
        # 只改样式，消息本身没变，若不入签名会被缓存命中吞掉重建（review P1/P4）
        limit = getattr(self, '_msg_render_limit', 60)
        sig = (len(messages),
               sum(len(m.get('content', '') or '') for m in messages),
               sum(len(m.get('reasoning', '') or '') for m in messages),
               usable, limit, self._theme_signature(),
               bool(self._worker and self._worker.isRunning()))
        cache = self._view_cache
        if not streaming and sid in cache and cache[sid]['sig'] == sig:
            e = cache[sid]
            # 重挂后 e['container'] 恒等于当前容器：是否脱挂须在重挂前记
            _was_detached = e['container'] is not self._message_container
            if _was_detached:
                self._stash_current_scroll()
                self._message_scroll.takeWidget()
                self._message_container = e['container']
                self._message_layout = self._message_container.layout()
                self._message_scroll.setWidget(self._message_container)
            self._stream_label = None
            self._stream_reason_label = None
            self._stream_reason_scroll = None
            self._stream_row = None
            self._stream_reserve = None
            # 容器已按同宽度布局过：不再 activate（会重算富文本 document
            # 布局，长代码一次 ~170ms）；setWidget 后滚动范围即有效
            bar = self._message_scroll.verticalScrollBar()
            # 贴底与否用该会话自己脱离时的记录：stick 变量算自「切走会话」的
            # 滚动条（短会话恒贴底），用它会把阅读位置强行滚到底（review P3）
            if _was_detached:
                _at_bottom = e.get('at_bottom', True)
                _pos = e['scroll']
            else:
                _at_bottom = bar.value() >= bar.maximum() - 30
                _pos = bar.value()
            bar.setValue(bar.maximum() if (force_scroll or _at_bottom)
                         else min(_pos, bar.maximum()))
            # setWidget 当帧滚动范围未结算（重建路径有 show() 结算、hit 没有）：
            # 挂一次性 rangeChanged，范围有效后再恢复阅读位置
            def _on_range(_mn, _mx):
                try:
                    bar.rangeChanged.disconnect(_on_range)
                except (TypeError, RuntimeError):
                    pass
                if (self._current_session_id == sid
                        and self._message_container is e['container']):
                    bar.setValue(bar.maximum() if (force_scroll or _at_bottom)
                                 else min(_pos, bar.maximum()))
            bar.rangeChanged.connect(_on_range)
            # 范围本就有效（无 rangeChanged）时的兜底：稍后再恢复一次
            QTimer.singleShot(60, lambda: _on_range(0, bar.maximum()))
            return
        # 当前容器若属于别的会话的缓存：脱挂保留（不清空），另建新容器重建
        owner = next((k for k, v in cache.items()
                      if v['container'] is self._message_container), None)
        if owner is not None and owner != sid:
            # 脱离瞬间布局已结算：此刻读滚动值才准（建容器当帧读是未结算的
            # 旧值，review P3），切回时按它恢复阅读位置
            self._stash_current_scroll()
            self._message_scroll.takeWidget()
            self._message_container = QWidget()
            self._message_container.setObjectName("messageContainer")
            self._message_layout = QVBoxLayout(self._message_container)
            self._message_layout.setContentsMargins(4, 10, 10, 10)
            self._message_layout.setSpacing(10)
            self._message_scroll.setWidget(self._message_container)
        elif sid in cache:
            del cache[sid]

        # 重建期间隐藏容器：可见父容器下每次 addWidget 都会同步触发整轮
        # 布局（长代码气泡一次 ~200ms）；隐藏后批量加入、结尾 show() 一轮布局
        self._message_container.hide()

        # 清空旧气泡
        self._stream_label = None
        self._stream_reason_label = None
        self._stream_reason_scroll = None
        self._stream_row = None
        self._stream_reserve = None
        while self._message_layout.count():
            item = self._message_layout.takeAt(0)
            w = item.widget()
            if w:
                # 脱离布局后到 deferred delete 生效前仍可见：先 hide，
                # 避免重建结尾 show() 时旧气泡闪一帧残影
                w.hide()
                w.deleteLater()

        if not messages and not streaming_extra:
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 90, 0, 0)
            wl.setSpacing(8)
            title = QLabel(t('👋 开始对话'))
            title.setObjectName("emptyTitle")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setMaximumWidth(usable)
            wl.addWidget(title)
            hint = QLabel(t('试试这些开场：'))
            hint.setObjectName("emptyHint")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wl.addWidget(hint)
            chip_row = QWidget()
            cl = QHBoxLayout(chip_row)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(8)
            cl.addStretch(1)
            for _s in ('帮我润色一段英文邮件', '解释一个英语语法点',
                       '总结一篇文章的要点', '用英文陪我练口语'):
                _b = AnimatedButton(_s)
                _b.setObjectName("emptyChip")
                _b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                _b.clicked.connect(lambda _=False, txt=_s: self._use_suggestion(txt))
                cl.addWidget(_b)
            cl.addStretch(1)
            wl.addWidget(chip_row)
            self._message_layout.addWidget(wrap)

        # 长会话首屏只渲染最近 N 条：一次建几百个富文本气泡会在 GUI 线程
        # 卡一下（用户反馈点长会话卡顿）；顶部「加载更早消息」按需追加
        limit = getattr(self, '_msg_render_limit', 60)
        start = max(0, len(messages) - limit)
        if start > 0:
            _more_wrap = QWidget()
            _mw = QHBoxLayout(_more_wrap)
            _mw.setContentsMargins(0, 4, 0, 4)
            _mw.addStretch(1)
            _more = AnimatedButton(t('加载更早消息（{0}）', start))
            _more.setObjectName("loadEarlier")
            _more.setStyleSheet(getattr(self, '_load_earlier_style', '') or '')
            _more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            _more.clicked.connect(self._on_load_earlier)
            _mw.addWidget(_more)
            _mw.addStretch(1)
            self._message_layout.addWidget(_more_wrap)

        _prev_ts = None
        for _idx, m in enumerate(messages):
            if _idx < start:
                continue
            role = m.get('role')
            content = m.get('content', '')
            if role == 'assistant' and not content and not (m.get('reasoning') or ''):
                continue  # 流式占位消息（完成时原地填充），不渲染空气泡
            reasoning = m.get('reasoning') or ''
            if role == 'assistant' and not reasoning and content \
                    and '<think>' in content.lower():
                # 旧消息存储时未拆分内嵌思考标签：渲染时拆到思考框
                reasoning, content = _split_think_tags(content)
            if role in ('user', 'assistant'):
                # 时间分隔：首条 / 跨天 / 距上条 >1h（旧消息无 ts 则跳过）
                ts = m.get('ts')
                if isinstance(ts, (int, float)) and ts > 0:
                    ts = int(ts)
                    if _prev_ts is None or ts - _prev_ts > 3600000 \
                            or self._day_of(ts) != self._day_of(_prev_ts):
                        self._message_layout.addWidget(
                            self._make_time_separator(ts))
                    _prev_ts = ts
                # 流式生成中不显示回退按钮（此刻数据正在写入）
                _rw = None if (self._worker and self._worker.isRunning()) else _idx
                row, _lbl = self._make_bubble(
                    role, content, reasoning=reasoning, usable=usable,
                    rewind_index=_rw, images=message_images(m), ts=ts)
                self._message_layout.addWidget(row)
                self._last_hist_row, self._last_hist_lbl = row, _lbl

        if _animate_new and self._last_hist_row is not None:
            self._animate_row_entrance(self._last_hist_row, self._last_hist_lbl)

        # 慢响应指示：worker 在跑但还没有任何思考/正文 chunk 时，
        # 显示「正在思考…」气泡（呼吸光标 + 秒数），不让界面看起来没反应
        pending = (self._worker is not None and self._worker.isRunning()
                   and not streaming_extra.strip()
                   and not streaming_reasoning.strip())
        if streaming_extra or streaming_reasoning or pending:
            # 光标紧跟末行文本（不独占一行）：定稿去掉光标时气泡高度不变
            # lstrip 与 _update_stream_display / 定稿对齐（见上）
            if pending:
                content_html = self._pending_html()
            else:
                _se = streaming_extra.lstrip()
                _base = _format_content(_se, code_copy=False) if _se else ""
                self._stream_base_html = _base
                content_html = _base + self._caret_span()
            row, label = self._make_bubble(
                'assistant', content_html, reasoning=streaming_reasoning,
                html_ready=True, usable=usable, reasoning_plain=reasoning_plain)
            # 流式中高频更新：禁掉文本选择（可选中富文本 QLabel 快速 setText
            # 是 Qt 易崩溃路径），结束后重渲染会恢复可选
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            # 思考阶段只显示思考气泡：正文气泡在首个正文 chunk 到达前隐藏；
            # 无思考时保持可见（正文流式中 / 工具状态 / 失败信息）
            label.setVisible(bool(streaming_extra.strip())
                             or not streaming_reasoning.strip() or pending)
            self._stream_label = label
            if not getattr(self, '_stream_row_animated', False):
                self._animate_row_entrance(row, label)
                self._stream_row_animated = True
            rlabel = row.findChild(QLabel, "reasoningContent")
            if rlabel is not None:
                rlabel.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
                self._stream_reason_label = rlabel
                self._stream_reason_scroll = row.findChild(QScrollArea, "reasoningScroll")
                # 折叠态自动跟随：rangeChanged 在布局更新范围的同帧（绘制前）触发，
                # 补偿 setText 后用旧范围滚动的一帧滞后（末行闪烁根因）；
                # valueChanged 记录用户是否手动上滚，上滚则暂停跟随
                if self._stream_reason_scroll is not None:
                    _rb = self._stream_reason_scroll.verticalScrollBar()
                    _rb.rangeChanged.connect(self._on_reason_range_changed)
                    _rb.valueChanged.connect(self._on_reason_scroll_moved)
                    # 此时行未入布局、视口宽度不可信，必须显式传宽度供折行度量
                    # 此时行未入布局、视口宽度不可信，必须显式传宽度供折行度量
                    #（usable - 24 = 布局后滚动区视口的真实最终宽度）
                    # 不做逐行长高动画：平滑过渡读起来像「新行在滑动」（用户
                    # 反馈）；瞬时长高让新行直接进入新增空间、首行纹丝不动
                    self._stream_reason_scroll._animate_grow = False
                    # 占位补偿已弃用：原想让思考框长高 Δ、占位缩小 Δ 使行高恒定、
                    # 标题固定。但框高与占位高的布局 settle 不同步，增长期行高
                    # 瞬时回落 ±一行 → 主滚动跟着上下抖（探针 rowH 140↔156、
                    # val 1192↔1208）。改为思考行随内容自然长高、主滚动同帧贴底
                    # 单调跟随（无占位时探针 rowH/val 单调无振荡），更平滑。
                    # _stream_reserve 恒 None，相关补偿/移除分支自动空转。
                    # 与 _make_reasoning_block 初始 fit 同基准（usable - 24）：
                    # 宽度基准不一会让入布局后的重测折行变化、整段文字偶发跳变
                    self._fit_reasoning_scroll(self._stream_reason_scroll,
                                               width_hint=max(usable - 24, 60))
            self._message_layout.addWidget(row)
            self._stream_row = row
            # 清单 6：助手气泡首次出现做一次性几何入场（高度生长，不用 opacity）。
            # 但「思考先行」流式行不做入场：思考框自带逐行长高 + 占位补偿，
            # grow_in 把 maximumHeight 从 0 缓动到首帧 sizeHint 再解除，期间
            # 内容已在长高 → 约束裁剪内容、解除瞬间跳到真实高 = 思考框刚出来抖一下。
            # 思考行直接按自然高出现，由占位/追底保证平滑。
            if not getattr(self, '_had_stream_row', False) and not streaming_reasoning:
                try:
                    from .busy import grow_in
                except ImportError:
                    from src.ui.busy import grow_in
                grow_in(row)
            if self._stream_reserve is not None:
                # 占位插入行内布局（思考气泡与正文之间）：思考框长高 Δ、
                # 占位缩小 Δ，行高严格恒定 → 消息区总高永不变，滚动条
                # range 无变化，「思考过程」标题位置绝对固定
                row.layout().insertWidget(1, self._stream_reserve[0])
                self._stream_reserve[0].updateGeometry()

        self._had_stream_row = bool(streaming_extra or streaming_reasoning)
        self._message_layout.addStretch()
        self._message_container.show()
        # 用户气泡落布局 + QSS 生效后精修单行宽（同步、控件皆存活，避免
        # 延迟定时器踩到缓存清理中已删的行）；防度量偏窄被迫逐字换行
        for _ul in self._message_container.findChildren(QLabel, 'bubbleUser'):
            self._refit_user_bubble(_ul)
        if not streaming and sid:
            cache[sid] = {'container': self._message_container, 'sig': sig,
                          'scroll': bar.maximum() if stick else bar.value(),
                          'at_bottom': bool(stick)}
            while len(cache) > 4:
                _k = next(iter(cache))
                _old = cache.pop(_k)
                if _old['container'] is not self._message_container:
                    _old['container'].deleteLater()
        if stick:
            QTimer.singleShot(0, self._scroll_to_bottom)

    @staticmethod
    def _day_of(ts_ms: int):
        from datetime import datetime
        return datetime.fromtimestamp(ts_ms / 1000).date()

    def _fmt_msg_time(self, dt) -> str:
        """消息时间分隔文案：今天只给时分，昨天带「昨天」，更早给完整日期"""
        from datetime import datetime, timedelta
        today = datetime.now().date()
        if dt.date() == today:
            return dt.strftime('%H:%M')
        if dt.date() == today - timedelta(days=1):
            return t('昨天') + ' ' + dt.strftime('%H:%M')
        return dt.strftime('%Y-%m-%d %H:%M')

    def _make_time_separator(self, ts_ms: int):
        """消息流内的居中时间分隔（首条 / 跨天 / 距上条 >1h 时插入）"""
        from datetime import datetime
        dt = datetime.fromtimestamp(ts_ms / 1000)
        lab = QLabel(self._fmt_msg_time(dt))
        lab.setObjectName('msgTimeSep')
        lab.setAlignment(Qt.AlignmentFlag.AlignHCenter
                         | Qt.AlignmentFlag.AlignVCenter)
        lab.setToolTip(dt.strftime('%Y-%m-%d %H:%M:%S'))
        th = get_theme()
        lab.setStyleSheet(
            f"color: {th['text_secondary']}; font-size: {_T.TYPE_CAPTION}px;"
            f" background: transparent;")
        return lab

    def _enable_code_links(self, label):
        """正文/思考 QLabel 开启链接点击（代码块「复制代码」锚点），
        同时保留文本选择；UniqueConnection 防止定稿重设时重复连接"""
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        # 点击锚点不让 QLabel 拿焦点：否则出现系统虚线焦点框（观感原始）
        label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        try:
            label.linkActivated.connect(
                self._on_bubble_link, Qt.ConnectionType.UniqueConnection)
        except TypeError:
            pass

    def _on_bubble_link(self, url: str):
        """copycode: 锚点 → 解码代码本体写剪贴板 + 全局 Toast 反馈"""
        if not url.startswith('copycode:'):
            return
        from urllib.parse import unquote
        code = unquote(url[len('copycode:'):])
        QApplication.clipboard().setText(code)
        # 清掉点击锚点时顺带产生的文本选中高亮（蓝底），只留 Toast 反馈
        lab = self.sender()
        if isinstance(lab, QLabel):
            try:
                lab.deselect()
            except AttributeError:
                lab.setSelection(0, 0)
            self._flash_copied_anchor(lab, url)
        try:
            from .toast import SimpleToastWidget
        except ImportError:
            from src.ui.toast import SimpleToastWidget
        toast = SimpleToastWidget.show_message(t('代码已复制'))
        # 聊天窗为置顶窗，会盖住屏幕底部居中的普通 Toast；把 Toast 提到
        # 置顶带最前，确保「复制成功」反馈可见（用户反馈点了没反馈）。
        toast.raise_()

    def _flash_copied_anchor(self, lab, url):
        """点击「复制代码」后就地把该锚点变成绿色「代码已复制」，1.2s 还原。
        仅定稿态做（流式中 setText 会被下一帧覆盖）；还原前校验文本未被改动。"""
        if getattr(self, '_send_is_stop', False):
            return
        import re
        orig = lab.text()
        label_txt = t('复制代码')
        if label_txt not in orig:
            return
        pat = re.compile(
            r'(<a href="' + re.escape(url) + r'"[^>]*>)'
            + re.escape(label_txt) + r'(</a>)')

        def _sub(m):
            head = re.sub(r'color:[^;"]+', 'color:#1a7f37', m.group(1))
            return head + t('代码已复制') + ' ✓' + m.group(2)

        new, n = pat.subn(_sub, orig, count=1)
        if not n:
            return
        lab.setText(new)

        def _restore():
            try:
                if lab.text() == new:
                    lab.setText(orig)
            except RuntimeError:
                pass
        QTimer.singleShot(1200, _restore)

    def _make_bubble(self, role: str, content: str, reasoning: str = "",
                     html_ready: bool = False, usable: int = 400,
                     reasoning_plain: bool = False,
                     rewind_index: Optional[int] = None,
                     images: Optional[List[str]] = None,
                     ts: Optional[int] = None):
        """创建单条消息气泡（返回行容器与正文 QLabel）；
        带思考过程时思考块作为独立气泡叠在正文气泡上方；
        带图片时缩略图排在正文气泡上方（纯 pixmap，点击放大）；
        rewind_index 非 None 时悬停显示「回退到此」按钮"""
        _hidden = 0
        _src = content
        if not html_ready:
            _src, _hidden = _cap_code_lines(content)
        # 折叠态不给代码块复制锚点（避免复制到被截断的代码）；展开后恢复
        text_html = _src if html_ready else _format_content(_src, code_copy=(_hidden == 0))
        label = QLabel(text_html)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._enable_code_links(label)
        label.setMinimumWidth(40)
        # 撑满聊天区可用宽度（不加 maxWidth 会按未换行宽度撑大容器 → 溢出截断）
        label.setMaximumWidth(usable)
        # 气泡标记：eventFilter 据此处理拖动选择边缘自动滚动
        label.setProperty("chatBubble", True)
        label.installEventFilter(self)

        row = _BubbleRow()
        lay = QVBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)  # 思考气泡与正文气泡的间距

        # 助手 docs 式抬头：名字 + 时间（Lobe ChatItem 取向；蓝色 AI 头像已按用户要求移除）
        # 正文无边框通栏；用户侧为右对齐 accent 淡底气泡（见下）
        if role == 'assistant':
            meta = QWidget()
            ml = QHBoxLayout(meta)
            ml.setContentsMargins(0, 0, 0, 0)
            ml.setSpacing(6)
            nm = QLabel(t('AI 助手'))
            nm.setObjectName('bubbleMeta')
            ml.addWidget(nm)
            if ts:
                from datetime import datetime
                tm = QLabel(datetime.fromtimestamp(ts / 1000).strftime('%H:%M'))
                tm.setObjectName('bubbleMeta')
                ml.addWidget(tm)
            ml.addStretch(1)
            lay.addWidget(meta)

        if reasoning.strip() and role == 'assistant':
            # 思考过程独立成气泡，正文气泡紧随其下
            lay.addWidget(self._make_reasoning_bubble(reasoning, usable, reasoning_plain))
        # 用户消息的图片缩略图（排在正文气泡上方；纯 pixmap 不加 QSS 圆角遮罩）
        _imgs = [r for r in (images or []) if r] if role == 'user' else []
        if _imgs:
            thumbs = QWidget()
            tl = QHBoxLayout(thumbs)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(6)
            for rel in _imgs:
                img = load_image(rel)
                if img is None:
                    continue
                lab = ThumbLabel(img, BUBBLE_THUMB_MAX, thumbs)
                lab.clicked.connect(lambda im=img: exec_preview_with_fade(im, self))
                tl.addWidget(lab)
            if role == 'user':
                tl.insertStretch(0, 1)  # 用户缩略图右对齐
            else:
                tl.addStretch(1)
            lay.addWidget(thumbs)
        label.setObjectName("bubbleUser" if role == 'user' else "bubbleAssistant")
        if _imgs and not text_html.strip():
            label.setVisible(False)  # 纯图片消息不留空壳气泡
        if role == 'user':
            # 右对齐 accent 淡底气泡：限宽避免整行铺满，留出对话呼吸感。
            # 换行 QLabel 的 sizeHint/minimumSizeHint 都是启发式窄宽（CJK 甚至
            # 单字），靠布局给宽会缩成一字；按文档理想宽显式定宽：短消息=全文
            # 一行、长消息=上限内换行。+24 为 QSS 水平 padding 12*2
            from PyQt6.QtGui import QTextDocument, QFont
            _maxw = min(usable, int(usable * 0.85))
            _d = QTextDocument()
            _d.setDocumentMargin(0)
            # 度量字体须与 QSS 渲染字体一致（雅黑+配置字号），否则理想宽偏小
            # 导致短消息末字折行
            _f = QFont('Microsoft YaHei')
            _f.setPixelSize(self._config.get('font.size', 15))
            _d.setDefaultFont(_f)
            _d.setHtml(text_html)
            # 首帧估计宽：idealWidth 只是裸文本 advance，QLabel 富文本单行布局
            # 还要更多（实测 +15 左右），+16 余量防首帧折行；落布局后再按
            # label 自身「关换行 sizeHint」精修到贴内容（含 QSS padding）
            label.setFixedWidth(min(_maxw, int(_d.idealWidth()) + 24 + 2 + 16))
            label.setProperty('userBubbleCap', _maxw)
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(0)
            wl.addStretch(1)
            wl.addWidget(label)
            lay.addWidget(wrap)
        else:
            lay.addWidget(label)  # 助手 docs 式通栏
        if _hidden:
            _exp = AnimatedButton(t('展开剩余 {0} 行代码', _hidden))
            _exp.setObjectName("loadEarlier")
            _exp.setStyleSheet(getattr(self, '_load_earlier_style', '') or '')
            _exp.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

            def _do_expand(lbl=label, full=content, btn=_exp):
                lbl.setText(_format_content(full))
                btn.deleteLater()
                self._message_container.layout().activate()

            _exp.clicked.connect(lambda _=False: _do_expand())
            lay.addWidget(_exp)
        if rewind_index is not None:
            _bubble_bg = (get_theme()['accent_color'] if role == 'user'
                          else get_theme()['bg_color'])
            row.set_hover_button(self._make_rewind_btn(rewind_index, _bubble_bg))
            self._install_rewind_menu(label, rewind_index, content)
        return row, label

    def _refit_user_bubble(self, lab):
        """用户气泡落布局/QSS 生效后精修宽度：关换行取 label 自身 sizeHint
        （=真实单行宽，含 QSS padding 与富文本布局开销），再 capped 定宽。
        修复「度量字体/idealWidth 与渲染不符 → 气泡过窄被迫逐字换行」。"""
        from PyQt6 import sip
        try:
            if sip.isdeleted(lab):
                return
            cap = lab.property('userBubbleCap') or 400
            lab.ensurePolished()
            _ww = lab.wordWrap()
            lab.setWordWrap(False)
            _w = lab.sizeHint().width()
            lab.setWordWrap(_ww)
            lab.setFixedWidth(min(int(cap), _w))
        except RuntimeError:
            pass

    @staticmethod
    def _contrast_color(hex_color: str) -> str:
        """给定背景色返回对比前景色（亮度 < 0.5 → 白，否则黑）"""
        try:
            h = hex_color.lstrip('#')
            r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            return '#ffffff' if lum < 0.5 else '#000000'
        except Exception:
            return '#ffffff'

    def _backfill_rewind_buttons(self):
        """流式结束后补回退按钮：发送时的全量渲染处于 worker 运行期，
        「生成中不显示回退」门控使所有历史行都不建按钮；定稿只补最后一行，
        导致空闲后仅最新消息有回退按钮（用户实机报）。按渲染同序为缺按钮
        的行补悬浮按钮+右键菜单；索引与 store 消息序严格对齐。"""
        if not self._current_session_id:
            return
        session = self._store.get_session(self._current_session_id)
        messages = (session or {}).get('messages', [])
        seq = []
        # 长会话首屏只渲染最近 N 条：一次建几百个富文本气泡会在 GUI 线程
        # 卡一下（用户反馈点长会话卡顿）；顶部「加载更早消息」按需追加
        limit = getattr(self, '_msg_render_limit', 60)
        start = max(0, len(messages) - limit)
        if start > 0:
            _more_wrap = QWidget()
            _mw = QHBoxLayout(_more_wrap)
            _mw.setContentsMargins(0, 4, 0, 4)
            _mw.addStretch(1)
            _more = AnimatedButton(t('加载更早消息（{0}）', start))
            _more.setObjectName("loadEarlier")
            _more.setStyleSheet(getattr(self, '_load_earlier_style', '') or '')
            _more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            _more.clicked.connect(self._on_load_earlier)
            _mw.addWidget(_more)
            _mw.addStretch(1)
            self._message_layout.addWidget(_more_wrap)

        _prev_ts = None
        for _idx, m in enumerate(messages):
            if _idx < start:
                continue
            role = m.get('role')
            content = m.get('content', '')
            if role == 'assistant' and not content and not (m.get('reasoning') or ''):
                continue  # 与渲染同口径：空占位不渲染
            if role in ('user', 'assistant'):
                seq.append((_idx, role, m))
        theme = get_theme()
        k = 0
        for i in range(self._message_layout.count()):
            w = self._message_layout.itemAt(i).widget()
            if not isinstance(w, _BubbleRow):
                continue
            if k >= len(seq):
                break  # 失败提示等额外行不回退
            _idx, role, m = seq[k]
            k += 1
            if w._hover_btn is not None:
                continue
            content = m.get('content', '')
            if role == 'assistant' and not (m.get('reasoning') or '') \
                    and '<think>' in content.lower():
                _, content = _split_think_tags(content)
            bg = (theme['accent_color'] if role == 'user'
                  else theme['bg_color'])
            w.set_hover_button(self._make_rewind_btn(_idx, bg))
            label = w.findChild(
                QLabel, 'bubbleUser' if role == 'user' else 'bubbleAssistant')
            if label is not None:
                self._install_rewind_menu(label, _idx, content)

    def _make_rewind_btn(self, index: int, bubble_bg: str) -> QPushButton:
        """创建回退按钮（图标色与气泡底色对比，点击回退到第 index 条）"""
        btn = AnimatedButton("↵")
        btn.setObjectName("rewindBtn")
        btn.setFixedSize(22, 22)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(t('回退到这条消息（删除之后的对话）'))
        theme = get_theme()
        # 透明背景无边框；图标色按气泡底色对比（深气泡白/浅气泡黑）
        icon_color = self._contrast_color(bubble_bg)
        btn.setStyleSheet(f"""
            QPushButton#rewindBtn {{
                background-color: transparent;
                color: {icon_color};
                border: none;
                border-radius: {_T.pill(22)}px;
                font-size: {_T.TYPE_TITLE}px;
            }}
            QPushButton#rewindBtn:hover {{
                background-color: {theme['button_hover']};
                color: {icon_color};
            }}
        """)
        btn.clicked.connect(
            lambda _=False, i=index: self._rewind_to(i))
        return btn

    def _install_rewind_menu(self, label, index: int, content: str):
        """消息气泡右键菜单：回退到这条消息 / 复制消息"""
        label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        label.customContextMenuRequested.connect(
            lambda pos, i=index, c=content: self._show_message_menu(
                i, c, label.mapToGlobal(pos)))

    def _show_message_menu(self, index: int, content: str, global_pos):
        """消息右键菜单（流式生成中不显示回退项）"""
        menu = QMenu(self)
        act_rewind = None
        if not (self._worker and self._worker.isRunning()):
            act_rewind = menu.addAction(t('↵ 回退到这条消息'))
            menu.addSeparator()
        act_copy = menu.addAction(t('复制消息'))
        chosen = menu.exec(global_pos)
        if chosen is act_rewind and act_rewind is not None:
            self._rewind_to(index)
        elif chosen is act_copy:
            QApplication.clipboard().setText(content)

    def _rewind_to(self, index: int):
        """回退对话到第 index 条消息：保留该条及其之前全部，删除其后对话"""
        if self._worker and self._worker.isRunning():
            return  # 流式生成中数据正在写入，禁止回退
        if not self._current_session_id:
            return
        self._store.truncate_messages(self._current_session_id, index + 1)
        self._render_messages(force_scroll=True)
        self._input_edit.setFocus()

    def _reasoning_qss(self, th) -> str:
        """思考框边框 QSS（直接设在控件上：祖先 stylesheet 在滚动区深层
        对容器控件不生效）。须带 #bubbleReasoning 选择器限定自身，否则无选择器
        的声明会下发到所有子控件（内部文字也被加框）。
        实线+浅底：虚线+透明太淡看不清（用户反馈）。"""
        return (f"#bubbleReasoning {{ background: {th['bg_secondary']}; "
                f"border: 1px solid {th['border_color']}; "
                f"border-radius: {_T.R_WIN}px; }}")

    def _make_reasoning_bubble(self, reasoning: str, usable: int, plain: bool = False) -> QWidget:
        """思考过程独立气泡：浅底 + 虚线边框，与正文气泡视觉区分"""
        # QFrame（而非 plain QWidget）：原生支持 QSS 边框绘制
        bubble = QFrame()
        bubble.setObjectName("bubbleReasoning")
        bubble.setFrameShape(QFrame.Shape.NoFrame)
        bubble.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bubble.setStyleSheet(self._reasoning_qss(self._theme))
        bubble.setMaximumWidth(usable)
        bl = QVBoxLayout(bubble)
        # QWidget 容器的 QSS padding 不影响子控件布局，须用布局边距代替，
        # 否则内容会贴住气泡角落、凸出圆角弧外
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(0)
        bl.addWidget(self._make_reasoning_block(reasoning, plain, usable))
        return bubble

    def _reason_line_h(self, label) -> float:
        """富文本实测行高（思考框高度计算的统一基准）：
        文档边距清零与 QLabel 渲染保持一致（QLabel 内部即 0 边距）"""
        from PyQt6.QtGui import QTextDocument
        _d = QTextDocument()
        _d.setDocumentMargin(0)
        _d.setDefaultFont(label.font())
        _d.setTextWidth(100000)
        _d.setHtml('测\x3cbr\x3e测')
        return _d.size().height() / 2.0

    def _fit_reasoning_scroll(self, scroll, width_hint: int = 0):
        """思考框高度自适应：内容不足 5 行按内容收缩（最少 1 行），
        超过 5 行封顶滚动（顶部「思考过程」标题固定占 1 行，整块合计 6 行）"""
        if scroll is None:
            return
        label = scroll.findChild(QLabel, "reasoningContent")
        if label is None:
            return
        if getattr(scroll, '_user_collapsed', False):
            return  # 用户手动折叠中：高度由折叠动画接管，不做自适应
        from math import ceil
        # 行高一律按富文本实测（定稿/历史的最终渲染形态）：流式纯文本的
        # fontMetrics 行距偏大，混用两套基准会在定稿瞬间产生高度跳变
        line_h = self._reason_line_h(label)
        # 内容上限精确等于 5 行高度，不留松弛：任何多余像素都会露出下一行；
        # 顶部「思考过程」标题固定占 1 行，与内容 5 行合计整块 6 行
        collapsed_h = int(ceil(line_h * 5))
        min_h = int(ceil(line_h))
        if getattr(scroll, '_capped', False):
            return  # 已达上限（内容超 5 行需框内滚动）：内容只增不减，无需再算
        # 行未入布局时 scroll 视口是默认小宽度（约 98px），据此折行会把
        # 短内容误判成多行封顶；显式 width_hint 由调用方按可用宽度算出，优先
        if width_hint > 10:
            w = width_hint
        else:
            w = scroll.viewport().width()
            if w < 120:  # 未入布局的默认小视口不可信，回退消息区可用宽度
                w = max(self._message_scroll.viewport().width() - 60, 200)
        # 直接按视口宽度测量：heightForWidth 语义即「控件宽 w 时的高度」，
        # 富文本 documentMargin 由其内部自洽处理；再减 4px 会把边界带的行
        # 多算一行 → 提前封顶/跟随 → 整段文字无故上移（低概率跳变来源）
        doc_h = label.heightForWidth(max(w, 40))
        if getattr(scroll, '_user_expanded', False):
            # 用户展开：封顶指定行数（框内滚），不全撑开把正文推走
            exp_h = int(ceil(line_h * _REASON_EXPANDED_LINES))
            h = max(min(doc_h, exp_h), min_h)
            scroll._capped = (doc_h > exp_h)
        else:
            h = max(min(doc_h, collapsed_h), min_h)
            # 严格大于才算封顶：恰好 5 行无滚动余量
            scroll._capped = (doc_h > collapsed_h)
        scroll._fit_h = h
        # 滚动条策略保持 AsNeeded + 恒定右 gutter（见 _make_reasoning_block）：
        # 出现/消失不改视口宽，无折行跳变；滚轮与代码滚动（setValue）不受影响
        # 高度未变但 min/max 不一致时必须即时重设以同步约束
        if scroll.minimumHeight() != scroll.maximumHeight():
            scroll.applyHeight(h)
        elif h > scroll.height() and getattr(scroll, '_animate_grow', False) \
                and self.isVisible():
            # 流式增长：平滑过渡到目标高度（逐行连贯长高）
            scroll.animateToHeight(h)
        elif scroll.height() != h:
            scroll.applyHeight(h)

    def _make_reasoning_block(self, reasoning: str, plain: bool = False,
                              usable_w: int = 0) -> QWidget:
        """思考过程块：标题 + 高度自适应的可滚动内容区
        （内容少按内容收缩，最多 5 行；顶部标题固定占 1 行）"""
        block = QWidget()
        block.setObjectName("reasoningBlock")
        vl = QVBoxLayout(block)
        vl.setContentsMargins(0, 0, 0, 6)
        vl.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel(t('💭 思考过程'))
        title.setObjectName("reasoningTitle")
        header.addWidget(title)
        header.addStretch()
        # 手动折叠/展开（带动画）。流式长高动画仍保持停用（读起来像新行滑动），
        # 这里只做用户主动触发的折叠，不影响自适应高度逻辑
        toggle = AnimatedButton(t('收起'))
        toggle.setObjectName("reasoningToggle")
        toggle.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # 高度与标题一致，保证「标题固定占 1 行」的高度基准不变
        toggle.setFixedHeight(max(title.sizeHint().height(), 14))
        header.addWidget(toggle)
        vl.addLayout(header)

        scroll = _ReasoningScroll()
        scroll.setObjectName("reasoningScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # 思考框滚动条常驻可见（用户反馈「没有滚动条」；原先淡显隐闲时近乎
        # 不可见）。右侧预留恒定 gutter：AsNeeded 出现/消失不改视口宽度，
        # 不触发整段折行跳变（当初隐藏滚动条就是为了躲这个跳变）
        _th = get_theme()
        _sbw = 6
        scroll.setViewportMargins(0, 0, _sbw + 2, 0)
        # 常驻 + 禁用态透明：展开全文无溢出时滚动条视觉隐藏但占位恒定，
        # 不触发折行跳变；封顶滚动时正常可见
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scroll.setStyleSheet(f"""
            #reasoningScroll QScrollBar:vertical {{
                background: transparent; width: {_sbw}px; margin: 2px 0;
            }}
            #reasoningScroll QScrollBar::handle:vertical {{
                background: {_th['border_color']};
                border-radius: {_sbw // 2}px; min-height: 24px;
            }}
            #reasoningScroll QScrollBar::handle:vertical:hover {{
                background: {_th['text_secondary']};
            }}
            #reasoningScroll QScrollBar:vertical:disabled {{
                background: transparent;
            }}
            #reasoningScroll QScrollBar::handle:vertical:disabled {{
                background: transparent;
            }}
            #reasoningScroll QScrollBar::add-line:vertical,
            #reasoningScroll QScrollBar::sub-line:vertical {{ height: 0; }}
            #reasoningScroll QScrollBar::add-page:vertical,
            #reasoningScroll QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)
        scroll.viewport().installEventFilter(self)
        rlabel = QLabel()
        rlabel.setObjectName("reasoningContent")
        if plain:
            # 流式中用纯文本格式：每次 setText 免富文本全量解析，
            # 长思考高频刷新下开销远小于富文本（结束后重建才按富文本渲染）
            rlabel.setTextFormat(Qt.TextFormat.PlainText)
            rlabel.setText(reasoning)
        else:
            rlabel.setTextFormat(Qt.TextFormat.RichText)
            # keep_blanks：与流式纯文本逐行一致，定稿/重建不因空行消失跳变。
            # 超长思考（上万字）首屏只布局前 6 行：QLabel 会对整篇富文本做
            # document 布局（14k 字一次 ~140ms，会话点击卡顿根因）；折叠态
            # 本就只露 5 行，预览全文在用户点「展开」时再付出布局代价。
            _rl = reasoning.split('\n')
            if len(_rl) > 8:
                scroll._full_reasoning = reasoning
                rlabel.setText(_format_content('\n'.join(_rl[:6]), keep_blanks=True))
            else:
                rlabel.setText(_format_content(reasoning, keep_blanks=True))
        rlabel.setWordWrap(True)
        self._enable_code_links(rlabel)
        # 气泡标记：eventFilter 据此处理拖动选择边缘自动滚动
        rlabel.setProperty("chatBubble", True)
        rlabel.installEventFilter(self)
        # 以与 QSS（#reasoningContent）一致的字号度量行高，
        # 否则按默认字体度量会让折叠高度不足实际的 6 行
        _fs = max(int(self._config.get('font.size', 15)) - 1, 12)
        _f = rlabel.font()
        _f.setPixelSize(_fs)
        rlabel.setFont(_f)
        scroll.setWidget(rlabel)
        vl.addWidget(scroll)

        # 初始高度按内容自适应（1~6 行）；布局落定后流式/定稿路径会再校正。
        # 首次用 setFixedHeight 使 min==max，供流式折叠态判断使用
        scroll.setFixedHeight(rlabel.fontMetrics().lineSpacing() + 6)
        scroll._capped = False
        # 宽度基准须等于真实视口宽（usable-22 框宽-10 滚动条 gutter），
        # 否则首帧按偏宽估高、下一帧回补 → 思考框刚出来抖一下
        self._fit_reasoning_scroll(scroll,
                                   width_hint=max(usable_w - 32, 60))
        if not plain:
            # 历史/定稿默认折叠保留几行（正文优先可见），点「展开」看封顶全文
            scroll._user_collapsed = True
            scroll._user_expanded = False
            _h = self._reason_target_h(scroll, _REASON_COLLAPSED_LINES)
            scroll.applyHeight(_h)
            scroll._fit_h = _h
            toggle.setText(t('展开'))
        toggle.clicked.connect(
            lambda _=False, s=scroll, b=toggle: self._toggle_reasoning_collapse(s, b))

        return block

    def _reason_target_h(self, scroll, lines: int) -> int:
        """思考框目标高 = min(文档高, 指定行数行高)，至少 1 行"""
        from math import ceil
        label = scroll.findChild(QLabel, 'reasoningContent')
        line_h = self._reason_line_h(label)
        cap = int(ceil(line_h * lines))
        w = scroll.viewport().width()
        if w < 120:
            w = max(self._message_scroll.viewport().width() - 60, 200)
        doc_h = label.heightForWidth(max(w, 40))
        return max(min(doc_h, cap), int(ceil(line_h)))

    def _pin_range_bottom(self, bar, ms: int):
        """短暂把主滚动条钉在底：定稿/折叠展开引起总高变化时保持阅读锚点。
        钉底须延迟到布局 settle 后（singleShot 0 合帧）：收起时 range 逐帧
        缩小，若用 rangeChanged 当下的 max 立即 setValue，会与布局钳回互相
        打架逐帧振荡（展开只增不减故不抖）；settle 后取 settled max 才稳。"""
        state = {'pending': False}

        def _settle():
            state['pending'] = False
            try:
                bar.setValue(bar.maximum())
            except RuntimeError:
                pass

        def _pin(_mn, _mx):
            if not state['pending']:
                state['pending'] = True
                QTimer.singleShot(0, _settle)
        bar.rangeChanged.connect(_pin)

        def _off():
            try:
                bar.rangeChanged.disconnect(_pin)
            except (TypeError, RuntimeError):
                pass
        QTimer.singleShot(ms, _off)

    def _toggle_reasoning_collapse(self, scroll, btn):
        """折叠保留几行（不清空）、展开封顶指定行数（框内滚），两者间高度
        动画过渡（沿用 animateToHeight 占位同步防标题抖动，8ms 贴高刷）；
        动画期间若原本贴底则钉底，防总高变化把视口甩动。"""
        if scroll is None:
            return
        bar = self._message_scroll.verticalScrollBar()
        pin = (bar.maximum() - bar.value()) <= 2
        collapsing = not getattr(scroll, '_user_collapsed', False)
        if not getattr(scroll, '_user_collapsed', False):
            scroll._user_collapsed = True
            scroll._user_expanded = False
            target = self._reason_target_h(scroll, _REASON_COLLAPSED_LINES)
            scroll._fit_h = target
            # 收起＝瞬时落位，不做高度动画：长富文本下每帧视口重绘 ~12ms，
            # 高度动画只能跑 ~20 帧，数百像素的收起每帧跳 15~25px = 实机上下抖；
            # lockstep/自动钳回/容器定高/冻结历史 都消不掉该渲染成本阶梯。
            # 瞬时一次落位（布局 settle 后主/框内各补一次贴底）无逐帧抖。
            # 展开仍保留动画（range 只增、观感不抖）。
            old_h = scroll.minimumHeight()
            scroll.applyHeight(target)
            ib = scroll.verticalScrollBar()
            # 同帧一次性完成「框高+布局+主/框内贴底」，不留半更新中间帧
            # （中间帧会让抬头/蓝色AI头像被瞬时拉长、并闪一下）。
            _d = old_h - target
            _val0 = bar.value()
            _nm = max(bar.minimum(), bar.maximum() - _d)
            bar.setMaximum(_nm)
            if pin:
                bar.setValue(_nm)   # 仅贴底者跟底
            else:
                # 阅读中不跳底：框整体在视口上方时按 Δ 上移值，保持正在读的
                # 正文屏幕位置不动；框部分可见时保持值（框顶内容偏移不变→不跳）
                _top = scroll.mapTo(self._message_container, QPoint(0, 0)).y()
                if _top + old_h <= _val0:
                    bar.setValue(max(0, min(_val0 - _d, _nm)))
            _lw = scroll.widget()
            _im = max(0, (_lw.height() if _lw else 0) - target)
            ib.setMaximum(_im)
            ib.setValue(_im)
            try:
                self._message_layout.activate()
            except RuntimeError:
                pass
            # 只重绘受影响的本行（含头像/抬头），不做全容器 update（全容器
            # 重绘=整窗闪一下）；外扩 2px 擦小数 DPI 物理残影（沿用焦点钩子先例）
            _row = scroll.parent()
            while _row is not None and _row.parent() is not self._message_container:
                _row = _row.parent()
            if _row is not None:
                _row.update(_row.rect().adjusted(-2, -2, 2, 2))

            def _settle_collapse():
                try:
                    # 仅当布局 settle 后的真实 range 与主动值不符才补（避免
                    # 无谓的二次滚动/重绘=闪）；正常一致时 setValue 同值无操作
                    if ib.maximum() != _im:
                        ib.setValue(ib.maximum())
                    if pin and bar.maximum() != _nm:
                        bar.setValue(bar.maximum())
                except RuntimeError:
                    pass
            QTimer.singleShot(0, _settle_collapse)
            btn.setText(t('展开'))
        else:
            scroll._user_collapsed = False
            scroll._user_expanded = True
            # 展开时才加载全文（首屏只布局了前 6 行预览）
            _full = getattr(scroll, '_full_reasoning', None)
            if _full and not getattr(scroll, '_full_loaded', False):
                _lab = scroll.findChild(QLabel, "reasoningContent")
                if _lab is not None:
                    _lab.setText(_format_content(_full, keep_blanks=True))
                scroll._full_loaded = True
            target = self._reason_target_h(scroll, _REASON_EXPANDED_LINES)
            scroll._fit_h = target
            scroll._capped = False
            scroll.animateToHeight(target, interval_ms=_ANIM_TICK_MS)
            btn.setText(t('收起'))
        # 展开 range 只增不减，反应式钉底（settle 后取 max）平滑无钳回；
        # 收起改用上面的 lockstep 主动跟值，不再叠加反应式钉底以免两套打架
        if pin and scroll._grow_anim is not None and not collapsing:
            self._pin_range_bottom(bar, 400)

    def _fit_input_height(self):
        """输入框高度 = max(内容所需, 下限)，夹在 64~420。

        内容所需 = document 布局高 + 框 chrome（边框+padding+底部按钮预留），
        保证已输入的每一行都露在可视区里（不靠滚动藏首行）；发送清空后
        回落到下限（默认 96 或用户拖拽高度）。documentSizeChanged 覆盖
        内容/宽度/字号三种触发源。"""
        ed = getattr(self, '_input_edit', None)
        if ed is None or not self.isVisible():
            return
        # 内容所需文本高 = 逐块 blockBoundingRect 求和 + 上下 documentMargin。
        # 不用 document().size()：QPlainTextDocumentLayout 的 documentSize
        # 在部分平台/首帧不刷新（offscreen 恒等于块数），会把所需高度算小。
        lay = ed.document().documentLayout()
        text_h = 0.0
        blk = ed.document().firstBlock()
        while blk.isValid():
            text_h += lay.blockBoundingRect(blk).height()
            blk = blk.next()
        text_h += 2 * ed.document().documentMargin()
        chrome = ed.height() - ed.viewport().height()
        needed = int(text_h + 0.9999) + chrome
        floor = getattr(self, '_input_floor_h', 96)
        target = max(needed, floor)
        target = max(_InputResizeHandle._MIN_H,
                   min(target, _InputResizeHandle._MAX_H))
        if ed.height() != target:
            ed.setFixedHeight(target)

    def _update_edge_fades(self, * _a):
        """按滚动位置/视口尺寸更新顶底遮罩几何与目标透明度（140ms 淡入淡出）"""
        ft = getattr(self, '_fade_top', None)
        fb = getattr(self, '_fade_bottom', None)
        if ft is None or fb is None:
            return
        vp = self._message_scroll.viewport()
        sb = self._message_scroll.verticalScrollBar()
        h = 24
        w = vp.width()
        ft.setGeometry(0, 0, w, h)
        fb.setGeometry(0, max(0, vp.height() - h), w, h)
        ft.raise_()
        fb.raise_()
        self._animate_edge(ft, 1.0 if sb.value() > 2 else 0.0)
        self._animate_edge(fb, 1.0 if sb.value() < sb.maximum() - 2 else 0.0)

    def _animate_edge(self, fade, target: float):
        if abs(fade._alpha - target) < 0.01:
            fade.set_alpha(target)
            return
        if fade._anim is not None:
            fade._anim.stop()
        from PyQt6.QtCore import QVariantAnimation
        from PyQt6 import sip
        anim = QVariantAnimation(self)
        anim.setDuration(140)
        anim.setStartValue(fade._alpha)
        anim.setEndValue(target)

        def _tick(v):
            if sip.isdeleted(fade):
                anim.stop()
                return
            fade.set_alpha(float(v))
        anim.valueChanged.connect(_tick)
        fade._anim = anim
        anim.start()

    def _animate_row_entrance(self, row, label):
        """C 新消息入场：顶部占位 6→0 模拟 translateY + 文字/底色 alpha 0→1，
        150ms。不用 opacity effect（滚动内容禁），结束移除占位并还原 QSS。
        流式/重渲染会在动画期间销毁 label/row：valueChanged 与 finished 均须
        sip 存活守卫，row.destroyed 立即停动画（防 use-after-free 硬崩溃）。"""
        if row is None or label is None:
            return
        from PyQt6.QtCore import QVariantAnimation
        from PyQt6 import sip
        sp = QWidget(row)
        sp.setFixedHeight(6)
        row.layout().insertWidget(0, sp)
        th = get_theme()
        is_user = label.objectName() == 'bubbleUser'
        text1 = th['text_primary']
        accent = th['accent_color']
        anim = QVariantAnimation(self)
        anim.setDuration(150)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)

        def _apply(t):
            if sip.isdeleted(label) or sip.isdeleted(sp) or sip.isdeleted(row):
                anim.stop()
                return
            t = float(t)
            sp.setFixedHeight(max(0, int(round(6 * (1 - t)))))
            tc = QColor(text1)
            tc.setAlphaF(t)
            if is_user:
                bc = QColor(accent)
                bc.setAlphaF(0.14 * t)
                label.setStyleSheet(
                    f"color: {tc.name(QColor.NameFormat.HexArgb)};"
                    f"background-color: {bc.name(QColor.NameFormat.HexArgb)};")
            else:
                label.setStyleSheet(
                    f"color: {tc.name(QColor.NameFormat.HexArgb)};")

        _restored = [False]

        def _done():
            if _restored[0]:
                return  # 幂等：finished 与兜底定时器只生效一次
            _restored[0] = True
            if not sip.isdeleted(sp):
                sp.deleteLater()
            if not sip.isdeleted(label):
                label.setStyleSheet('')  # 还原主题 QSS
        anim.valueChanged.connect(_apply)
        anim.finished.connect(_done)

        def _stop_anim(*_a):
            # 行销毁可能晚于 anim 自身回收（会话快速增删时）：先验活再 stop
            if not sip.isdeleted(anim):
                anim.stop()
        row.destroyed.connect(_stop_anim)
        _apply(0.0)
        anim.start()
        # 兜底：异常路径下 finished 未发射时强制还原 inline alpha，
        # 避免历史行留着半透明色（幂等，与 finished 互斥生效）
        QTimer.singleShot(220, _done)

    def _glide_bottom_after_finish(self):
        """定稿布局 settle 后一次性 eased 滑到底（仅调用一次，不与流式追底
        续接），避免钉底/多次补滚逐帧设值造成的结尾抖动。
        定稿会把正文换富文本（代码块补「复制代码」锚点等）使内容再长高一点，
        该高度滞后一帧才进滚动 range；先 activate 取 settled max，缺口极小
        直接贴底、否则一次性 eased 揭示末行（不逐帧钉底，无结尾抖动）"""
        try:
            self._message_container.layout().activate()
            bar = self._message_scroll.verticalScrollBar()
            if not self._main_follow:
                return  # 用户已上滚阅读：不打扰
            if bar.maximum() - bar.value() <= 2:
                bar.setValue(bar.maximum())
                return
            self._follow_main_eased(bar.maximum())
        except RuntimeError:
            pass

    def _arm_finish_settle(self):
        """定稿 settle 守卫：富文本化/补锚点/思考框落定/偶发晚到的布局轮次
        会让 range 在 worker 停后继续长高，且可能晚于 rangeChanged 补偿窗口
        （或走全量重建路径根本没有窗口）→ 滚动差几像素不到底、底部渐变遮罩
        不灭、末行被染成半透明。1s 窗口内周期核对缺口，>2px 一次性 eased
        补到底（事件稀疏，不逐帧钉底，无结尾抖动）；用户上滚即让权停守卫。"""
        self._finish_settle_deadline = time.monotonic() + 1.0
        t = getattr(self, '_finish_settle_timer', None)
        if t is None:
            t = QTimer(self)
            t.setInterval(60)
            t.timeout.connect(self._finish_settle_tick)
            self._finish_settle_timer = t
        try:
            self._finish_settle_bar = self._message_scroll.verticalScrollBar()
        except RuntimeError:
            self._finish_settle_bar = None
        t.start()

    def _finish_settle_tick(self):
        t = getattr(self, '_finish_settle_timer', None)
        if t is None:
            return
        if time.monotonic() >= getattr(self, '_finish_settle_deadline', 0.0):
            t.stop()
            return
        if self._worker and self._worker.isRunning():
            t.stop()  # 新一轮流式开始：追底交还 rangeChanged 同帧补偿
            return
        if not self._auto_follow or not self._main_follow:
            t.stop()  # 用户上滚阅读/关跟随：不打扰
            return
        try:
            bar = getattr(self, '_finish_settle_bar', None)
            # 滚动区被换/销毁（重建、测试替身）：守卫不碰替身，直接退场
            if bar is None or self._message_scroll.verticalScrollBar() is not bar:
                t.stop()
                return
            if bar.maximum() - bar.value() > 2 and self._main_follow_driver is None:
                self._follow_main_eased(bar.maximum())
        except RuntimeError:
            t.stop()

    def _scroll_to_bottom(self):
        # 滚动到底。不可 adjustSize：widgetResizable 下容器高度由滚动区管理，
        # 手动改高会与布局互相拉扯，流式中每帧震荡造成文字抖动；
        # 布局滞后一帧的范围变化由 rangeChanged 同帧补偿。
        # 先 activate 使布局定稿：富文本气泡高度需一轮布局才算出，
        # 未定稿时 maximum() 仍为旧值（重建后为 0），setValue 不生效
        self._message_container.layout().activate()
        # 布局落定后滚动条才可能首次出现、视口随之收窄约一条滚动条宽：
        # 把渲染宽度基准同步为真实折行宽度，否则 show() 后的防抖 relayout
        # 误判「宽度变了」整段重建消息区（进窗口瞬间右侧气泡跳动调整）
        _m = self._message_layout.contentsMargins()
        self._last_render_width = max(
            self._message_scroll.viewport().width() - _m.left() - _m.right(), 200)
        bar = self._message_scroll.verticalScrollBar()
        self._message_scroll.stopSmooth()
        bar.setValue(bar.maximum())

    def _finalize_stream_row(self):
        """流式气泡原地定稿为完成态，不替换、不重建任何行。
        替换行（insert 新行 + remove 旧行）时，新气泡富文本 QLabel 的
        初始高度尚未约束计算（heightForWidth 需布局轮次，默认仅几十像素），
        移除旧行后滚动内容总高瞬间塌陷、滚动值被夹到极小 max，
        视觉上先闪到顶部再跳回底部。原地定稿只改文本与交互属性，
        高度随文本微调，滚动范围连续无闪动；上滚用户的位置也天然保持。
        返回是否完成原地定稿（False 表示退回了全量重建）"""
        self._stop_caret_breathe()
        session = self._store.get_session(self._current_session_id) \
            if self._current_session_id else None
        messages = (session or {}).get('messages', [])
        last = messages[-1] if messages else None
        row = self._stream_row
        label = self._stream_label
        idx = self._message_layout.indexOf(row) if row is not None else -1
        if idx < 0 or label is None or last is None or last.get('role') != 'assistant':
            self._render_messages()  # 结构不符时退回全量重建
            return False
        vp_w = self._message_scroll.viewport().width()
        margins = self._message_layout.contentsMargins()
        usable = max(vp_w - margins.left() - margins.right(), 200)
        # 正文：去掉流式光标、恢复文本可选
        label.setText(_format_content(last.get('content', '')))
        self._enable_code_links(label)
        self._settle_stream_bubble(label)
        label.setVisible(bool(last.get('content', '').strip()))  # 不留空壳气泡
        # 思考框：流式期纯文本（免高频富文本解析）→ 定稿按富文本渲染
        rlabel = self._stream_reason_scroll.findChild(QLabel, "reasoningContent") \
            if self._stream_reason_scroll is not None else None
        rs = self._stream_reason_scroll
        if rlabel is not None:
            stored_reasoning = last.get('reasoning') or ''
            if stored_reasoning:
                rlabel.setTextFormat(Qt.TextFormat.RichText)
                # keep_blanks：保留段落间空行，与流式显示逐行一致，消除跳变
                rlabel.setText(_format_content(stored_reasoning, keep_blanks=True))
            self._enable_code_links(rlabel)
            # 思考完成：清 _capped 强制按富文本行高重算；
            # 停止并关闭增长动画，使定稿高度即时落定（避免动画帧覆盖定稿值）
            if rs._grow_anim is not None:
                rs._grow_anim.stop()
            rs._release_grow_res()
            rs._reserve_w = None
            if self._stream_reserve is not None:
                _sp = self._stream_reserve[0]
                _host = _sp.parentWidget()
                if _host is not None and _host.layout() is not None:
                    _host.layout().removeWidget(_sp)
                _sp.deleteLater()
                self._stream_reserve = None
            rs._animate_grow = False
            rs._capped = False
            # 定稿时行已在布局中、视口宽度可信：与流式测量保持同一宽度
            # 基准，避免 width_hint=usable（更宽）少折行导致框高回缩。
            # 定稿不改思考框高度（保持流式末态），避免缩高引起结尾抖动；
            # 折叠/展开语义交给用户点按钮
            self._fit_reasoning_scroll(rs)
        # 定稿完成后为本行补回退按钮（流式期不创建，避免生成中回退）
        if isinstance(row, _BubbleRow) and row._hover_btn is None:
            row.set_hover_button(self._make_rewind_btn(
                len(messages) - 1, get_theme()['bg_secondary']))
            self._install_rewind_menu(label, len(messages) - 1,
                                      last.get('content', ''))
        self._stream_row = None
        self._stream_label = None
        self._stream_reason_label = None
        self._stream_reason_scroll = None
        self._last_render_width = usable
        return True
    def _on_main_range_changed(self, _min: int, maxv: int):
        """消息区内容长高：绘制前同帧滚到底，补偿 setText 后布局未完成的一帧滞后"""
        bar = self._message_scroll.verticalScrollBar()
        if self.sender() is not bar:
            return
        self._update_jump_btn()
        # 遮罩状态必须跟 range 同步刷新：旧版只在 scroll/resize 事件里更新，
        # 流式追底滞后期间点亮的遮罩会在缺口留存时常亮（末行半阴影，实机反馈）
        self._update_edge_fades()
        if not self._auto_follow:
            return  # 用户关闭自动跟随：内容长高不打扰阅读
        if not self._main_follow:
            return
        if not (self._worker and self._worker.isRunning()):
            # 非流式的 range 长高（定稿富文本化晚 settle、开/切会话布局落定、
            # 缓存恢复后的晚布局、贴底时窗口缩放）一律补偿：旧版只限定稿后 1s
            # settle 窗口，窗口外的长高无人管 → 缺口永久留存「差一点点」。
            # _main_follow 已编码用户意图（上滚离底 >60px 即 False），故贴底
            # 意图下的长高同帧贴底是一次性校正而非逐帧钉底（事件稀疏无抖动）。
            # eased 补底正在跑时续接新底（速度连续），不做同帧硬跳。
            if self._main_follow_driver is not None:
                self._follow_main_eased(maxv)
                return
        # 追底一律同帧贴底：eased 与同帧贴底续接时速度不连续 → 把手偶发抖动；
        # 逐 chunk 增量小，同帧 setValue 观感即平滑（与翻译窗流式同策略）
        self._cancel_main_follow_anim()
        bar.setValue(maxv)

    def _follow_main_eased(self, maxv: int):
        """流式追底：从当前值 eased 追到新底；chunk 高频到来时不断续接，
        观感是连续平滑跟随而非逐 chunk 硬跳。用户滚轮立即让权。"""
        from .anim_clock import animate_float, stop_driver
        bar = self._message_scroll.verticalScrollBar()
        self._message_scroll.stopSmooth()
        stop_driver(self._main_follow_driver)
        self._main_auto_scrolling = True

        def _upd(v):
            try:
                bar.setValue(int(v))
            except RuntimeError:
                pass  # 滚动条已随重建销毁

        def _done():
            self._main_auto_scrolling = False
            self._main_follow_driver = None
            if self._main_follow:
                try:
                    bar.setValue(bar.maximum())
                except RuntimeError:
                    pass

        self._main_follow_driver = animate_float(
            self, bar.value(), maxv, 120,
            on_update=_upd, on_finished=_done)

    def _cancel_main_follow_anim(self):
        from .anim_clock import stop_driver
        stop_driver(self._main_follow_driver)
        self._main_follow_driver = None
        self._main_auto_scrolling = False

    def _on_main_scroll_moved(self, value: int):
        """用户在主消息区上滚时暂停自动跟随，滚回底部附近恢复"""
        bar = self._message_scroll.verticalScrollBar()
        if self.sender() is not bar:
            return
        self._update_jump_btn()
        _prev = getattr(self, '_last_main_value', None)
        self._last_main_value = value
        if self._main_auto_scrolling:
            return  # 自家 eased 追底的中间值不算用户意图
        if _prev is not None and value == _prev:
            # 值没变只是 max 长高（chunk 到来）：不是用户上滚，不改跟随态，
            # 否则追底间隙被误判离底 → 浮标闪 / 跟随意外关闭
            return
        self._main_follow = (bar.maximum() - value) <= _NEAR_BOTTOM_PX

    def _on_follow_toggled(self, checked: bool):
        """顶栏「跟随」开关：持久化；关闭时立即停掉进行中的追底动画"""
        self._auto_follow = bool(checked)
        self._config.set('chat.auto_follow', self._auto_follow)
        self._config.save()
        if not checked:
            self._cancel_main_follow_anim()
        else:
            # 重新开启即恢复追底意图（否则用户上滚后 _main_follow 仍为 False，
            # 开关看起来「开了却不跟」）
            self._main_follow = True
        self._update_jump_btn()

    def _jump_to_bottom(self):
        """浮标点击：平滑回到最新并恢复跟随（用户显式动作，不受开关限制）"""
        bar = self._message_scroll.verticalScrollBar()
        self._main_follow = True
        self._jump_unread = False
        self._jump_seen_max = bar.maximum()
        self._update_jump_dot()
        if bar.maximum() > bar.value():
            self._follow_main_eased(bar.maximum())
        self._update_jump_btn()

    def _update_jump_btn(self):
        """离开底部超过 _NEAR_BOTTOM_PX 时显示「回到底部」浮标，贴底隐藏；
        位置固定在消息视口右下角、滚动条左侧（不遮内容、不随内容滚动）。
        流式自动跟随期间抑制：每个 chunk 先长 range 再 eased 追底，中间帧
        「离底 >40」只是追底滞后而非用户上滚，若照显隐会随 chunk 频率闪烁
        （用户实机反馈）。用户真上滚（_main_follow=False）或关闭跟随时才显。"""
        btn = getattr(self, '_jump_btn', None)
        if btn is None:
            return
        bar = self._message_scroll.verticalScrollBar()
        away = bar.maximum() > 0 and (bar.maximum() - bar.value()) > _NEAR_BOTTOM_PX
        _streaming_follow = (self._worker is not None and self._worker.isRunning()
                             and self._auto_follow and self._main_follow)
        vp = self._message_scroll.viewport()
        # 未读判定：贴底时记下已读到的 range；离底期间 range 再长高即未读。
        # 基线待定（视口缩放/切会话 settle 中）只重基不点亮：range 变化
        # 来自几何而非新内容（review P2-2）
        _pending = getattr(self, '_jump_baseline_pending', False)
        if _pending:
            self._jump_seen_max = bar.maximum()
        if not away:
            self._jump_unread = False
            self._jump_seen_max = bar.maximum()
        elif bar.maximum() > self._jump_seen_max and not _pending:
            self._jump_unread = True
        if away and not _streaming_follow:
            btn.adjustSize()
            x = max(vp.x() + vp.width() - btn.width() - 12, vp.x() + 4)
            y = max(vp.y() + vp.height() - btn.height() - 12, vp.y() + 4)
            _was_visible = btn.isVisible()
            btn.move(x, y)
            btn.raise_()
            btn.show()
            self._update_jump_dot()
            if not _was_visible:
                self._play_jump_entrance(x, y)
        else:
            self._stop_jump_entrance()
            btn.hide()

    def _update_jump_dot(self):
        """未读小圆点定位在浮标右上角内侧（不越界、不挡文字）"""
        dot = getattr(self, '_jump_dot', None)
        btn = getattr(self, '_jump_btn', None)
        if dot is None or btn is None:
            return
        dot.move(btn.width() - dot.width() - 2, 2)
        dot.raise_()
        dot.setVisible(bool(self._jump_unread))

    def _rebaseline_jump_seen(self):
        """离底时把已读水位重基到当前 range：视口缩放/切会话会改 range
        但并没有新内容，不重基就会误点亮未读点（review P2-2）。
        已点亮的未读不清（缩放不该抹掉真未读）；贴底时不走这里，
        _update_jump_btn 的贴底分支自己记水位。"""
        bar = self._message_scroll.verticalScrollBar()
        if bar.maximum() > 0 and (bar.maximum() - bar.value()) > _NEAR_BOTTOM_PX:
            self._jump_seen_max = bar.maximum()

    def _finish_jump_baseline(self):
        """settle 结束：解除基线待定并重基水位；此后的 range 长高才算新内容"""
        self._jump_baseline_pending = False
        self._rebaseline_jump_seen()

    _JUMP_IN_MS = 150
    _JUMP_RISE = 8

    def _play_jump_entrance(self, x: int, y: int):
        """浮标入场：下方 8px 滑入 + 淡入（QSS alpha 插值，不用 opacity
        effect，分数 DPI 安全）。show() 立即生效，动画只改观感不改可见性。"""
        self._stop_jump_entrance()
        btn = self._jump_btn
        base = getattr(self, '_jump_btn_style', '') or btn.styleSheet()
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        from PyQt6 import sip
        th = get_theme()
        try:
            from ..utils.theme import _with_alpha
        except ImportError:
            from src.utils.theme import _with_alpha
        _bg = th['bg_secondary']
        _fg = th['text_primary']
        _bd = th['border_color']
        _rise = self._JUMP_RISE
        btn.move(x, y + _rise)

        def _apply(v):
            if sip.isdeleted(btn):
                return
            a = max(0.0, min(1.0, float(v)))
            btn.move(x, y + int(round(_rise * (1.0 - a))))
            btn.setStyleSheet(f"""
                #jumpBottomBtn {{
                    background-color: {_with_alpha(_bg, a)};
                    color: {_with_alpha(_fg, a)};
                    border: 1px solid {_with_alpha(_bd, a)};
                    border-radius: {_T.pill(28)}px;
                    padding: 4px 12px; font-size: {_T.TYPE_CAPTION}px;
                }}
            """)

        def _done():
            self._jump_in_drv = None
            if not sip.isdeleted(btn):
                btn.move(x, y)
                btn.setStyleSheet(base)

        self._jump_in_drv = animate_float(
            self, 0.0, 1.0, self._JUMP_IN_MS, _apply, on_finished=_done)

    def _stop_jump_entrance(self):
        drv = getattr(self, '_jump_in_drv', None)
        if drv is None:
            return
        try:
            from .anim_clock import stop_driver
        except ImportError:
            from src.ui.anim_clock import stop_driver
        stop_driver(drv)
        self._jump_in_drv = None
        btn = getattr(self, '_jump_btn', None)
        if btn is not None:
            btn.setStyleSheet(getattr(self, '_jump_btn_style', '') or btn.styleSheet())

    def _near_bottom(self) -> bool:
        return self._main_follow

    def _scroll_last_reasoning_to_bottom(self):
        """回复结束后把最后一个思考框滚到底（与流式跟随位置一致，
        否则重建后回到第一行，视觉上像思考完突然跳上去）"""
        rs = None
        for i in range(self._message_layout.count() - 1, -1, -1):
            item = self._message_layout.itemAt(i)
            w = item.widget() if item else None
            if w is not None:
                rs = w.findChild(QScrollArea, "reasoningScroll")
                if rs is not None:
                    break
        if rs is None:
            return
        inner = rs.widget()
        if inner is not None:
            w = rs.viewport().width()
            if w > 0 and inner.width() != w:
                inner.resize(w, inner.height())
            inner.adjustSize()
        bar = rs.verticalScrollBar()
        rs.stopSmooth()
        bar.setValue(bar.maximum())

    def _on_reason_range_changed(self, _min: int, maxv: int):
        """思考框内容长高导致滚动范围变化：绘制前同帧滚到底，避免末行闪烁"""
        rs = self._stream_reason_scroll
        if rs is None or self.sender() is not rs.verticalScrollBar():
            return  # 上一代已重建的旧滚动条
        if not getattr(self, '_reason_follow', True):
            return
        if not (self._worker and self._worker.isRunning()):
            return
        bar = rs.verticalScrollBar()
        # 小增量（逐行 chunk）同帧直接贴底：高频续接 eased 会每 chunk 重启
        # 缓动，且与 _update_stream_display 的 setRange+setValue 互相覆盖——
        # setRange 触发本槽起 eased（从旧滞后值缓动），随后 setValue 贴底，
        # 下一帧 eased tick 又把手拉回 → 「贴底→拉回」逐帧振荡（实机滚动条
        # 跳动）。仅大跳变（重建/定稿）才走 eased 平滑。与主消息区同套口径。
        if maxv - bar.value() <= 120:
            self._cancel_reason_follow_anim()
            bar.setValue(maxv)
        else:
            self._follow_reason_eased(rs, maxv)

    def _follow_reason_eased(self, rs, maxv: int):
        """思考框流式追底（eased，与主消息区同套）。"""
        from .anim_clock import animate_float, stop_driver
        bar = rs.verticalScrollBar()
        rs.stopSmooth()
        stop_driver(self._reason_follow_driver)
        self._reason_auto_scrolling = True

        def _upd(v):
            try:
                bar.setValue(int(v))
            except RuntimeError:
                pass  # 思考框滚动条已随重建销毁

        def _done():
            self._reason_auto_scrolling = False
            self._reason_follow_driver = None
            if self._reason_follow:
                try:
                    bar.setValue(bar.maximum())
                except RuntimeError:
                    pass

        self._reason_follow_driver = animate_float(
            self, bar.value(), maxv, 120,
            on_update=_upd, on_finished=_done)

    def _cancel_reason_follow_anim(self):
        from .anim_clock import stop_driver
        stop_driver(self._reason_follow_driver)
        self._reason_follow_driver = None
        self._reason_auto_scrolling = False

    def _on_reason_scroll_moved(self, value: int):
        """用户手动滚离底部时暂停跟随，滚回底部恢复"""
        rs = self._stream_reason_scroll
        if rs is None or self.sender() is not rs.verticalScrollBar():
            return
        if self._reason_auto_scrolling:
            return  # 自家 eased 追底的中间值不算用户意图
        self._reason_follow = (rs.verticalScrollBar().maximum() - value) < 40

    def _freeze_hist_labels(self):
        """流式期间冻结历史行 QLabel 高度：每次 flush 改流式标签高会触发容器
        布局重算**所有**历史行富文本 sizeHint（O(全会话)，实测长历史 30.7ms/次
        → 冻结后 6.4ms）。历史行流式期间高度本就不变 → setFixedHeight 缓存
        sizeHint，布局只算流式行。定稿/重建/改宽度时释放。"""
        if getattr(self, '_hist_frozen', None):
            return
        sl = self._stream_label
        frozen = [l for l in self._message_container.findChildren(QLabel)
                  if l is not sl and l.objectName() != 'reasoningContent'
                  and l.isVisible()]
        for l in frozen:
            l.setFixedHeight(l.height())
        self._hist_frozen = frozen

    def _release_hist_labels(self):
        for l in getattr(self, '_hist_frozen', []) or []:
            try:
                l.setMinimumHeight(0)
                l.setMaximumHeight(16777215)
            except RuntimeError:
                pass
        self._hist_frozen = []

    def _update_stream_display(self, body_extra: str = ""):
        """按当前缓冲（思考 + 正文）刷新流式气泡"""
        if self._is_dragging or self._resize_edge:
            return  # 拖动中跳过（singleShot 定时器随之停止），松手后补刷
        body = self._stream_buffer + body_extra
        need_reasoning = bool(self._reasoning_buffer.strip())
        if body.strip() or need_reasoning:
            self._pending_timer.stop()  # 首个 chunk 到达，等待指示退场
        has_reason_ui = self._stream_reason_label is not None
        if self._stream_label is not None and (not need_reasoning or has_reason_ui):
            # 只更新流式气泡，不重建全部消息（减少重绘与滚动跳动）
            stick = self._near_bottom()
            self._freeze_hist_labels()
            # 光标紧跟末行文本（不独占一行）：定稿去掉光标时气泡高度不变
            # lstrip 去掉正文起始空白： 模型  后的换行会进入缓冲，
            # 被渲染成开头空行；定稿内容经 _split_think_tags strip 后无此
            # 空行 → 单行正文定稿瞬间收缩一行。流式同 lstrip 保持一致
            disp = body.lstrip()
            self._stream_base_html = _format_content(disp, code_copy=False) if disp else ""
            body_html = self._stream_base_html + self._caret_span()
            if self._stream_label.text() != body_html:
                self._stream_label.setText(body_html)
            # 思考阶段只显示思考气泡，首个正文 chunk 到达时正文气泡才出现
            self._stream_label.setVisible(bool(body.strip()) or not need_reasoning)
            if body.strip() and self._stream_reserve is not None:
                # 正文开始 = 思考停止增长：占位使命完成，与正文气泡同帧移除，
                # 空隙即时闭合；留到定稿才移除会出现「正文先出现、随后整段
                # 往上缩」的塌陷跳变
                _sp = self._stream_reserve[0]
                _host = _sp.parentWidget()
                if _host is not None and _host.layout() is not None:
                    _host.layout().removeWidget(_sp)
                _sp.deleteLater()
                self._stream_reserve = None
                if self._stream_reason_scroll is not None:
                    self._stream_reason_scroll._reserve_w = None
            if need_reasoning:
                # 标签为纯文本格式：直接写原始缓冲，免转义与解析
                # strip 去首尾空白：内嵌思考标签模型的思考紧随开标签带前导
                # 换行，会被渲染成开头空行、单行思考显示两行高；落库/兜底
                # 路径（_split_think_tags）均 strip，流式同 strip 保持一致
                self._stream_reason_label.setText(self._reasoning_buffer.strip())
                rs = self._stream_reason_scroll
                # 思考增长时框随内容长高，到 6 行上限后不再变化
                self._fit_reasoning_scroll(rs)
                if rs.minimumHeight() == rs.maximumHeight() and self._reason_follow:
                    # 折叠且用户未上滚：跟随到最新。滚动条范围滞后一帧，
                    # 直接读 maximum() 在封顶帧会读到旧值 0 滚不动、积累到
                    # 下一帧一次跳两行；改用本次测量的内容高算目标，先
                    # setRange 再 setValue，同帧到位，每行只移一行
                    rbar = rs.verticalScrollBar()
                    _vw = rs.viewport().width()
                    if _vw >= 120:  # 视口已布局：测量可信
                        _doc = self._stream_reason_label.heightForWidth(max(_vw, 40))
                        _max = max(0, _doc - rs.viewport().height())
                        rbar.setRange(0, _max)
                        rbar.setValue(_max)
                    else:  # 视口未布局完成：等 rangeChanged 同帧补偿
                        rbar.setValue(rbar.maximum())
                    # 同帧贴底后清掉任何被 setRange 触发的 eased 追底驱动，
                    # 防其后续 tick 用旧插值把手拉回（生成期滚动条跳动根因）
                    self._cancel_reason_follow_anim()
            if stick:
                QTimer.singleShot(0, self._scroll_to_bottom)
        else:
            # 思考首次到达等结构变化场景：重建气泡
            self._render_messages(
                streaming_extra=body,
                streaming_reasoning=self._reasoning_buffer.strip(),
                reasoning_plain=True)

    def _pending_html(self):
        """等待首个 chunk 期间的思考气泡内容：灰字「正在思考…」+ 秒数 + 呼吸光标"""
        th = get_theme()
        secs = int(time.monotonic() - self._pending_t0) if self._pending_t0 else 0
        txt = t('正在思考…') + (f' {secs}s' if secs >= 3 else '')
        return (f'<span style="color:{th["text_secondary"]};">{txt}</span>'
                + self._caret_span())

    def _tick_pending(self):
        """每秒刷新等待秒数；一旦有 chunk / 结束就停表"""
        if (self._worker is None or not self._worker.isRunning()
                or self._stream_buffer.strip() or self._reasoning_buffer.strip()):
            self._pending_timer.stop()
            return
        if self._stream_label is not None:
            self._stream_label.setText(self._pending_html())

    def _caret_span(self):
        col = QColor(get_theme()['accent_color'])
        a = getattr(self, '_caret_alpha', 0.9)
        return (f'<span style="color:rgba({col.red()},{col.green()},'
                f'{col.blue()},{a:.2f});">▍</span>')

    def _start_caret_breathe(self):
        if getattr(self, '_caret_timer', None) is not None:
            return
        import math
        import time as _time
        timer = QTimer(self)
        timer.setInterval(120)
        t0 = _time.monotonic()

        def tick():
            self._caret_alpha = 0.35 + 0.55 * (
                0.5 + 0.5 * math.sin((_time.monotonic() - t0) * 2 * math.pi / 1.2))
            lbl = getattr(self, '_stream_label', None)
            base = getattr(self, '_stream_base_html', None)
            # 长正文时呼吸不再整段 setText（O(n) 重排，实测 8k 字 ~7ms/次，
            # 每 120ms 一次会叠加拖帧）；只更新 alpha，由下一次 flush 顺带呈现。
            if (lbl is not None and base is not None and lbl.isVisible()
                    and len(base) <= 2000):
                lbl.setText(base + self._caret_span())

        timer.timeout.connect(tick)
        timer.start()
        self._caret_timer = timer

    def _stop_caret_breathe(self):
        t = getattr(self, '_caret_timer', None)
        if t is not None:
            t.stop()
            t.deleteLater()
            self._caret_timer = None

    def _settle_stream_bubble(self, label):
        """定稿落定微动画：气泡底色 120ms 从透明淡入到常态（不改几何）。"""
        import re as _re
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        base = label.styleSheet()
        m = _re.search(r'background-color:\s*(#[0-9a-fA-F]{6})', base)
        if not m:
            return
        col = QColor(m.group(1))

        def apply(p):
            rgba = f'rgba({col.red()},{col.green()},{col.blue()},{p:.2f})'
            label.setStyleSheet(_re.sub(
                r'background-color:\s*#[0-9a-fA-F]{6}',
                'background-color: ' + rgba, base, count=1))

        animate_float(label, 0.0, 1.0, 120, apply,
                      on_finished=lambda: label.setStyleSheet(base))

    def _schedule_flush(self):
        """合并高频chunk：计时器未激活时安排一次刷新，期间的 chunk 一并呈现"""
        if self._is_dragging or self._resize_edge:
            return  # 拖动/缩放中暂停 UI 刷新：富文本重排与窗口重绘竞争主线程掉帧；
            # 缓冲照常累积，mouseReleaseEvent 松手后补刷
        # 固定 20ms 保更新频率（曾试随长度拉长间隔降 CPU，但更新变稀→观感更卡，
        # 已回退）。降成本改靠「前缀 html 缓存」只解析活跃尾块，见 _update_stream_display。
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def send_message(self, text: Optional[str] = None):
        if self._worker and self._worker.isRunning():
            return
        content = (text if text is not None else self._input_edit.toPlainText()).strip()
        pending = self._attach_strip.items()
        if not content and not pending:
            return
        if not self._current_session_id:
            self._on_new_session()

        sid = self._current_session_id
        # 图片附件落盘：会话 JSON 只存相对路径，base64 仅在发请求时组装
        rels: List[str] = []
        for data, ext in pending:
            rel = save_attachment(data, ext)
            if rel:
                rels.append(rel)
        if pending and not rels:
            self._render_messages(streaming_extra=t('[图片保存失败，请重试]'))
            return
        self._store.append_message(sid, 'user', content, images=rels)
        # 同步追加空 assistant 占位：完成时原地覆盖，避免多轮会话下
        # 末尾是 user 导致落库错位 / 渲染兜底重建引起滚动跳顶
        self._store.append_message(sid, 'assistant', '')
        self._input_edit.clear()
        self._attach_strip.clear()
        self._refresh_ctx_usage()
        self._reload_session_list()

        # 组装消息（上下文不限条数，由后台线程按模型窗口摘要压缩）
        system_prompt = BASE_SYSTEM_PROMPT
        skill_name = self._current_skill_name()
        if skill_name:
            skill = get_skill_manager().get_skill(skill_name)
            if skill:
                system_prompt += f"\n\n当前激活的技能「{skill.name}」要求：\n{skill.content}"

        session = self._store.get_session(sid) or {}
        # 带图消息组装为多模态 content；纯图片消息（正文为空）同样保留
        history = [
            {'role': m['role'],
             'content': build_content(m.get('content', ''), message_images(m))}
            for m in session.get('messages', [])
            if m.get('role') in ('user', 'assistant')
            and not m.get('error')  # 失败提示不入模型上下文
            and (m.get('content') or message_images(m))
        ]
        summary = session.get('summary', '') or ""
        summary_count = int(session.get('summary_count', 0) or 0)
        if summary_count > len(history):
            summary, summary_count = "", 0
        context_limit = self._config.get('chat.model_context_limit', 32768)

        # MCP 工具
        tools: List[MCPToolInfo] = []
        manager = get_mcp_manager()
        if self._config.get('mcp.enabled', False) and manager.available:
            tools = manager.list_tools()
            # 停用的工具不注入给模型（在 MCP 菜单中按工具勾选管理）
            _disabled_tools = set(self._config.get('mcp.disabled_tools', []) or [])
            if _disabled_tools:
                tools = [t for t in tools
                         if f"{t.server}/{t.name}" not in _disabled_tools]

        # 技能本地执行工具（存在技能时才注册；脚本执行需用户确认）
        skill_tools = None
        if self._config.get('skills.enabled', False):
            try:
                if get_skill_manager().load_skills():
                    skill_tools = get_skill_local_tools(confirm=self._skill_confirm,
                                                        trusted=self._trusted_skills)
            except Exception as e:
                log_error(f"加载技能本地工具失败: {e}")

        # API 配置：取消"与翻译共用"且独立配置已填写时走对话专用 API
        # （设置里测试通过的那套）；否则继续用与翻译相同的模型配置
        if (not self._config.get('chat.use_shared_api', True)) \
                and self._config.get('chat.base_url', '') \
                and self._config.get('chat.model', ''):
            client_kwargs = {
                'api_key': self._config.get('chat.api_key', ''),
                'base_url': self._config.get('chat.base_url', ''),
                'timeout': self._config.get('chat.timeout', 60),
            }
            model = self._config.get('chat.model', '')
        else:
            client_kwargs = {
                'api_key': self._config.get('translator.api_key', ''),
                'base_url': self._config.get('translator.base_url', ''),
                'timeout': self._config.get('translator.timeout', 60),
            }
            model = self._config.get('translator.model', '')

        # 图片始终走 AI 对话配置的模型；模型不吃图片时由 _on_failed 直接报错
        self._last_request_had_images = has_images_in(history)

        self._stream_buffer = ""
        self._reasoning_buffer = ""
        self._reason_follow = True
        self._main_follow = True
        self._pending_t0 = time.monotonic()
        self._pending_timer.start()
        self._set_send_enabled(False)
        # 不渲染 "…" 占位气泡：发送后先只显示用户消息，思考框随首个
        # 思考 chunk 出现，正文框随首个正文 chunk 出现
        self._render_messages(force_scroll=True)
        # 刚追加的用户消息行做一次性入场动画（空 assistant 占位不渲染，
        # 因此布局最后一项就是本条用户消息）
        _cnt = self._message_layout.count()
        if _cnt > 0:
            _it = self._message_layout.itemAt(_cnt - 1)
            if _it is not None:
                self._animate_new_row(_it.widget())

        self._worker = ChatWorker(sid, system_prompt, history, summary, summary_count,
                                  model, client_kwargs, context_limit, tools, skill_tools)
        self._worker.chunk.connect(self._on_chunk)
        self._worker.reasoning_chunk.connect(self._on_reasoning_chunk)
        self._worker.tool_info.connect(self._on_tool_info)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.context_compressed.connect(self._on_context_compressed)
        self._worker.confirm_request.connect(self._on_confirm_request)
        self._worker.start()

    def _on_context_compressed(self, session_id: str, summary: str, covered: int):
        """后台线程完成历史压缩后，持久滚动摘要与覆盖条数"""
        self._store.set_session_summary(session_id, summary, covered)
        if session_id == self._current_session_id:
            self._refresh_ctx_usage()

    # ---------------- 技能脚本执行确认 ----------------
    def _skill_confirm(self, skill_name: str, desc: str) -> bool:
        """技能本地工具在后台线程调用的确认回调：经 worker 阻塞等待主窗口弹窗结果"""
        if skill_name in self._trusted_skills:
            return True
        worker = self._worker
        if worker is None:
            return False
        return worker.ask_user_confirm(skill_name, desc)

    def _on_confirm_request(self, skill_name: str, desc: str):
        """技能脚本执行确认弹窗（主线程）；勾选信任后本会话不再询问"""
        worker = self._worker
        if worker is None:
            return
        log_info(f"技能脚本确认弹窗: {skill_name}")
        box = QMessageBox(self)
        box.setWindowTitle(t('技能脚本执行确认'))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(t('AI 请求执行技能目录中的脚本：\n\n{0}', desc))
        box.setStandardButtons(QMessageBox.StandardButton.Ok
                               | QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Ok).setText(t('允许执行'))
        box.button(QMessageBox.StandardButton.Cancel).setText(t('拒绝'))
        cb = QCheckBox(t('本会话内此技能不再询问'))
        box.setCheckBox(cb)
        # 模态弹窗必须抢到前台：QMessageBox 是应用级模态，一旦弹窗
        # 落在后面/看不见，整个应用就被模态锁住——其它窗口都能
        # 激活置顶，但所有按钮都点不了。先 show 再做 Win32 前台抢占，
        # 最后进 exec 模态循环
        box.show()
        box.raise_()
        box.activateWindow()
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            # 必须声明 argtypes：否则 64 位句柄按 32 位截断，调用静默失效
            user32.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            hwnd = int(box.winId())
            SWP_NOMOVE, SWP_NOSIZE = 0x0002, 0x0001
            # 临时置顶后立即释放：落在非置顶带最顶端，压过所有窗口
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE)
            user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE)
            user32.SetForegroundWindow(hwnd)
        log_info(f"[Confirm] 确认弹窗已显示，进入模态循环: {skill_name}")
        _t0 = time.time()
        ok = box.exec() == QMessageBox.StandardButton.Ok
        log_info(f"[Confirm] 确认弹窗关闭: {skill_name} ok={ok} "
                 f"勾选信任={cb.isChecked()} 持续={time.time() - _t0:.1f}s")
        if ok and cb.isChecked():
            self._trusted_skills.add(skill_name)
        worker.deliver_confirm(ok)

    def _on_chunk(self, chunk: str):
        sid = self._bg_sid_if_not_live()
        if sid is not None:
            self._bg_text[sid] = self._bg_text.get(sid, "") + chunk
            return
        self._stream_buffer += chunk
        self._start_caret_breathe()
        self._schedule_flush()

    def _on_reasoning_chunk(self, chunk: str):
        sid = self._bg_sid_if_not_live()
        if sid is not None:
            self._bg_reason[sid] = self._bg_reason.get(sid, "") + chunk
            return
        self._reasoning_buffer += chunk
        self._schedule_flush()

    def _on_tool_info(self, info: str):
        log_info(info)
        if self._bg_sid_if_not_live() is not None:
            return  # 后台会话的工具提示不刷当前界面
        extra = f"\n\n*{info}*" if self._stream_buffer else f"*{info}*"
        self._update_stream_display(body_extra=extra)
        self._show_tool_status(info)

    def _show_tool_status(self, info: str):
        """工具调用状态 chip（懒创建，浮于消息区视口，不影响布局）。"""
        chip = getattr(self, '_tool_chip', None)
        try:
            if chip is None:
                chip = _ToolStatusChip(self._message_scroll.viewport(), self._theme)
                self._tool_chip = chip
            chip.show_info(info)
        except RuntimeError:
            self._tool_chip = None

    def _hide_tool_status(self):
        chip = getattr(self, '_tool_chip', None)
        if chip is not None:
            try:
                chip.hide_now()
            except RuntimeError:
                self._tool_chip = None

    def _animate_new_row(self, row):
        """新消息行入场：高度 0→自然高（140ms），结束后解除高度约束。

        只用于刚追加的用户消息行（一次性），不触碰流式行的高度自适应。
        """
        if row is None or not self.isVisible():
            return
        try:
            lay = row.layout()
            if lay is not None:
                lay.activate()
            target = row.sizeHint().height()
            if target <= 0:
                return
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        except RuntimeError:
            return
        try:
            row.setMaximumHeight(0)

            def apply(p):
                row.setMaximumHeight(int(round(target * max(0.0, min(1.0, p)))))
                # 长高期间保持贴底，否则新气泡会在视口下方长完再跳进来
                if getattr(self, '_main_follow', False):
                    try:
                        self._scroll_to_bottom()
                    except RuntimeError:
                        pass

            def done():
                row.setMaximumHeight(16777215)
                if getattr(self, '_main_follow', False):
                    try:
                        self._scroll_to_bottom()
                    except RuntimeError:
                        pass

            animate_float(self, 0.0, 1.0, 140, apply, on_finished=done)
        except RuntimeError:
            pass

    def _on_finished(self, full_text: str, reasoning: str = ""):
        sid = self._bg_sid_if_not_live()
        if sid is not None:
            # 后台会话完成：直接定稿到该会话的占位 assistant 消息
            bg_reason = self._bg_reason.pop(sid, "")
            self._bg_text.pop(sid, None)
            self._bg_workers.pop(sid, None)
            if full_text:
                self._store.update_last_assistant_message(
                    sid, full_text, reasoning=(bg_reason or reasoning).strip())
            else:
                self._store.remove_trailing_empty_assistant(sid)
            # 用户正看着别的会话：这条新消息未读 → 条目标点
            if full_text and sid != self._current_session_id:
                self._mark_session_unread(sid)
            self._reload_session_list()
            if sid == self._current_session_id:
                self._render_messages()
                self._scroll_to_bottom()
                self._arm_finish_settle()
            return
        self._flush_timer.stop()
        self._pending_timer.stop()
        self._hide_tool_status()
        self._release_hist_labels()   # 定稿：解除历史行高度冻结
        _bar = self._message_scroll.verticalScrollBar()
        was_at_bottom = self._main_follow or _bar.value() >= _bar.maximum() - 30
        had_reasoning = bool(self._reasoning_buffer.strip())
        # 兜底：正文里仍残留 <think> 标签时（未经流式解析的异常路径）拆出
        _t, _b = _split_think_tags(full_text)
        if _t:
            full_text = _b
            if not had_reasoning:
                self._reasoning_buffer = _t
                had_reasoning = True
        if self._current_session_id and full_text:
            # 纯空白思考内容视为无思考（部分非思考模型会回传空白 reasoning_content）
            self._store.update_last_assistant_message(
                self._current_session_id, full_text,
                reasoning=self._reasoning_buffer.strip() if had_reasoning else '')
        elif self._current_session_id:
            # 无正文返回：清理占位，不残留空消息
            self._store.remove_trailing_empty_assistant(self._current_session_id)
        self._stream_buffer = ""
        self._reasoning_buffer = ""
        self._set_send_enabled(True)
        self._reload_session_list()
        self._refresh_ctx_usage()
        # 原地把流式行换成完成气泡（不全量重建）：重建会瞬间把滚动范围
        # 归零、value 回 0，视觉上先闪到顶部再跳回底部
        swapped = self._finalize_stream_row()
        # 发送期渲染被「生成中」门控剥掉的历史行回退按钮，在此补回
        self._backfill_rewind_buttons()
        if was_at_bottom:
            if swapped:
                # 原地定稿不换行，高度仅随文本微调：同帧先滚到底避免闪顶；
                # 但富文本化/代码锚点会让内容再长高一点、滞后一帧进 range，
                # 开一个短暂 settle 窗口让 _on_main_range_changed 同帧贴底
                # 揭示末行（事件驱动，必 catching settle；一次性非逐帧钉底）
                self._scroll_to_bottom()
                self._arm_finish_settle()
            else:
                # 全量重建后滚动范围需重新落定，同步滚时机过早，延迟补滚
                # 定稿换高（正文富文本化）后一次性 eased 滑到底：比钉底/多次
                # 补滚的逐帧设值更不易察觉「抖一下」，也避免整窗观感跳动
                QTimer.singleShot(0, self._glide_bottom_after_finish)
                self._arm_finish_settle()
        if had_reasoning:
            # 保持与流式跟随一致的阅读位置：完成后的思考框不跳回第一行
            QTimer.singleShot(0, self._scroll_last_reasoning_to_bottom)
            QTimer.singleShot(120, self._scroll_last_reasoning_to_bottom)

    def _on_failed(self, error: str):
        sid = self._bg_sid_if_not_live()
        if sid is not None:
            self._bg_text.pop(sid, None)
            self._bg_reason.pop(sid, None)
            self._bg_workers.pop(sid, None)
            self._store.update_last_assistant_message(sid, t('[请求失败] {0}', error))
            # 失败也落了新消息（错误气泡）：同样标未读
            if sid != self._current_session_id:
                self._mark_session_unread(sid)
            self._reload_session_list()
            if sid == self._current_session_id:
                self._render_messages()
            return
        self._flush_timer.stop()
        self._pending_timer.stop()
        self._release_hist_labels()   # 失败收尾：解除历史行高度冻结
        self._stream_buffer = ""
        self._reasoning_buffer = ""
        # 彻底结束本轮：清掉 worker 引用与流式残留，否则下一轮发送/渲染
        # 仍挂在上一轮的 streaming 行上（模型恢复后也无法继续，须重启）
        self._worker = None
        self._set_send_enabled(True)
        msg = t('[请求失败] {0}', error)
        if getattr(self, '_last_request_had_images', False):
            hint = image_error_hint(error)
            if hint:
                msg += '\n\n' + hint
        if self._current_session_id:
            # 清理本轮的空 assistant 占位；失败信息落库为普通消息（error 标记
            # 不入模型上下文），静态渲染高度自适应、可回退、不挡下一轮
            self._store.remove_trailing_empty_assistant(self._current_session_id)
            self._store.append_message(self._current_session_id, 'assistant', msg,
                                       error=True)
        self._stop_caret_breathe()
        self._render_messages(force_scroll=True)
        # 失败提示条从 0 高度长入（120ms），不瞬间跳入打断阅读
        try:
            from .busy import grow_in
        except ImportError:
            from src.ui.busy import grow_in
        _cnt = self._message_layout.count()
        if _cnt > 0:
            _it = self._message_layout.itemAt(_cnt - 1)
            if _it is not None and _it.widget() is not None:
                grow_in(_it.widget())
        # 失败渲染同样处于 worker 收尾期：延迟一拍补历史行回退按钮
        QTimer.singleShot(0, self._backfill_rewind_buttons)

    def _bg_sid_if_not_live(self):
        """信号来源 worker 若不属于当前会话/当前 worker，返回其会话 id（后台累积）。"""
        w = self.sender()
        if isinstance(w, ChatWorker) and (
                w is not self._worker
                or w._session_id != self._current_session_id):
            return w._session_id
        return None

    def _detach_worker_to_bg(self):
        """切会话：不取消生成，把在跑 worker 连同缓冲挂到后台。"""
        w = self._worker
        if w is None:
            return
        sid = w._session_id
        if w.isRunning():
            self._bg_workers[sid] = w
            self._bg_text[sid] = self._stream_buffer
            self._bg_reason[sid] = self._reasoning_buffer
        self._worker = None
        self._flush_timer.stop()
        self._pending_timer.stop()
        self._stop_caret_breathe()
        self._stream_buffer = ""
        self._reasoning_buffer = ""
        self._set_send_enabled(True)

    def _reattach_bg(self, sid):
        """切回仍有在跑生成的会话：接管 worker 与缓冲，恢复流式显示。"""
        w = self._bg_workers.get(sid)
        if w is None or not w.isRunning():
            self._bg_workers.pop(sid, None)
            self._bg_text.pop(sid, None)
            self._bg_reason.pop(sid, None)
            return
        self._worker = w
        self._stream_buffer = self._bg_text.pop(sid, "")
        self._reasoning_buffer = self._bg_reason.pop(sid, "")
        self._bg_workers.pop(sid, None)
        self._set_send_enabled(False)
        self._pending_t0 = time.monotonic()
        self._pending_timer.start()
        self._render_messages()
        self._update_stream_display()
        self._start_caret_breathe()
        self._scroll_to_bottom()

    def _cancel_worker(self):
        worker = self._worker
        self._worker = None
        self._flush_timer.stop()
        self._pending_timer.stop()
        self._stop_caret_breathe()
        if worker and worker.isRunning():
            worker.cancel()
            # 断开 UI 信号：已取消的输出不再刷新界面（会话可能已切走）
            for sig, slot in ((worker.chunk, self._on_chunk),
                              (worker.reasoning_chunk, self._on_reasoning_chunk),
                              (worker.tool_info, self._on_tool_info),
                              (worker.finished_ok, self._on_finished),
                              (worker.failed, self._on_failed),
                              (worker.context_compressed,
                               self._on_context_compressed),
                              (worker.confirm_request,
                               self._on_confirm_request)):
                try:
                    sig.disconnect(slot)
                except TypeError:
                    pass
            if not worker.wait(2000):
                # 网络读取无法立即中断：保持引用直到线程自然结束，
                # 否则 QThread 在运行中被回收会直接 abort 进程
                self._zombie_workers.append(worker)
                worker.finished.connect(
                    lambda: self._zombie_workers.remove(worker)
                    if worker in self._zombie_workers else None)
        self._set_send_enabled(True)
        if self._current_session_id:
            self._store.remove_trailing_empty_assistant(self._current_session_id)
        self._stream_buffer = ""
        self._reasoning_buffer = ""
        self._render_messages()


# 全局实例
_chat_window_instance: Optional[ChatWindow] = None


def get_chat_window() -> ChatWindow:
    global _chat_window_instance
    if _chat_window_instance is None:
        _chat_window_instance = ChatWindow()
    return _chat_window_instance
