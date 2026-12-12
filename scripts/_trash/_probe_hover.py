# -*- coding: utf-8 -*-
"""临时探针：复现「选中+悬停」时 hover 灰底覆盖 selected 蓝底、白字留在灰底上。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication, QListWidget, QListWidgetItem
from PyQt6.QtCore import QPoint
from PyQt6.QtTest import QTest

app = QApplication(sys.argv)

from src.utils.theme import get_theme, contrast_text_on

theme = get_theme('light')


def qss(order_selected_first: bool, negated_hover: bool) -> str:
    sel = f"""
        QListWidget::item:selected {{
            background-color: {theme['accent_color']};
            color: {contrast_text_on(theme['accent_color'])};
        }}"""
    hov_sel = ':hover:!selected' if negated_hover else ':hover'
    hov = f"""
        QListWidget::item{hov_sel} {{
            background-color: {theme['list_item_hover']};
        }}"""
    body = sel + hov if order_selected_first else hov + sel
    return f"""
        QListWidget {{
            background-color: {theme['bg_secondary']};
            border: 1px solid {theme['border_color']};
            border-radius: 4px;
            color: {theme['text_primary']};
            font-size: 13px;
            padding: 4px;
            outline: none;
        }}
        QListWidget::item {{ padding: 8px; border-radius: 4px; margin: 2px; }}
        {body}
    """


def probe(tag, sheet, proxy=False):
    w = QListWidget()
    w.setStyleSheet(sheet)
    if proxy:
        from src.ui.focus_rect import suppress_item_focus_rect
        suppress_item_focus_rect(w)
    for i in range(3):
        w.addItem(QListWidgetItem(f'[10:0{i}] history record text {i}'))
    w.resize(360, 160)
    w.show()
    w.setCurrentRow(1)
    app.processEvents()
    r = w.visualItemRect(w.item(1))
    QTest.mouseMove(w.viewport(), r.center())
    app.processEvents()
    img = w.grab().toImage()
    off = w.viewport().mapTo(w, QPoint(0, 0))
    # 背景采样：item 内左侧 padding 区（避开文字）
    bx, by = off.x() + r.x() + 4, off.y() + r.y() + r.height() // 2
    bg = img.pixelColor(bx, by).name()
    # 文字采样：item 中部找非背景色像素
    txt = set()
    for y in range(off.y() + r.y(), off.y() + r.bottom() + 1):
        for x in range(off.x() + r.x() + 12, off.x() + r.right() - 4):
            c = img.pixelColor(x, y).name()
            if c != bg:
                txt.add(c)
    print('%-28s bg=%s  text_colors=%s' % (tag, bg, sorted(txt)[:4]))
    blk = [(x, y) for y in range(off.y() + r.y(), off.y() + r.bottom() + 1)
           for x in range(off.x() + r.x() + 12, off.x() + r.right() - 4)
           if img.pixelColor(x, y).name() == '#000000']
    if blk:
        xs = [p[0] for p in blk]; ys = [p[1] for p in blk]
        print('    black n=%d bbox=x[%d,%d] y[%d,%d]' % (len(blk), min(xs), max(xs), min(ys), max(ys)))
    print('    accent=%s hover=%s contrast=%s'
          % (theme['accent_color'], theme['list_item_hover'],
             contrast_text_on(theme['accent_color'])))
    w.close()


probe('现状(selected先,hover后)', qss(True, False))
probe('hover后但:!selected', qss(True, True))
probe('hover先,selected后', qss(False, False))
probe('修复+去黑框代理', qss(True, True), proxy=True)
print('base style =', app.style().objectName())

# 存一张修复后的图供目视
w = QListWidget()
w.setStyleSheet(qss(True, True))
from src.ui.focus_rect import suppress_item_focus_rect
suppress_item_focus_rect(w)
for i in range(3):
    w.addItem(QListWidgetItem(f'[2026-12-12 22:05:3{i}] 的撒大 history text {i}'))
w.resize(560, 170)
w.show()
w.setCurrentRow(0)
app.processEvents()
QTest.mouseMove(w.viewport(), w.visualItemRect(w.item(0)).center())
app.processEvents()
out = Path(__file__).resolve().parent / '_trash' / 'hover_fixed.png'
w.grab().save(str(out))
print('saved', out)
