# -*- coding: utf-8 -*-
"""临时探针 v5：把选中项区域的黑像素分布打成 ASCII 图，
对比 抑制/不抑制 PE_FrameFocusRect 两种情况。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import (QApplication, QListWidget, QListWidgetItem,
                             QStyle, QProxyStyle, QStyleFactory)
from PyQt6.QtCore import Qt

from src.utils.theme import get_theme

app = QApplication(sys.argv)
app.setStyle(QStyleFactory.create('Fusion'))
theme = get_theme('light')
OUT = Path(__file__).resolve().parent / '_probe_out'


class NoFocusRect(QProxyStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            return
        super().drawPrimitive(element, option, painter, widget)


def build(suppress: bool, outline: bool):
    w = QListWidget()
    w.resize(360, 200)
    ol = 'outline: none;' if outline else ''
    w.setStyleSheet(f"""
        QListWidget {{ background-color: {theme['bg_secondary']};
            border: 1px solid {theme['border_color']}; border-radius: 4px;
            color: {theme['text_primary']}; font-size: 13px; padding: 4px; {ol} }}
        QListWidget::item {{ padding: 8px; border-radius: 4px; margin: 2px; }}
        QListWidget::item:selected {{ background-color: {theme['accent_color']}; color: #ffffff; }}
    """)
    if suppress:
        st = NoFocusRect()
        st.setParent(w)
        w.setStyle(st)
    for i in range(4):
        w.addItem(QListWidgetItem(f'[10:0{i}] history record text {i}'))
    w.setCurrentRow(1)
    w.show()
    w.activateWindow()
    QApplication.setActiveWindow(w)
    w.setFocus()
    app.processEvents()
    return w


def ascii_map(w, tag):
    img = w.grab().toImage()
    img.save(str(OUT / f'v5_{tag}.png'))
    # 自动定位蓝色选中带：统计每行蓝色像素数，取最多的连续带
    blue_rows = []
    for y in range(img.height()):
        n = 0
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.blue() > 200 and c.red() < 100 and c.green() < 180:
                n += 1
        blue_rows.append(n)
    best = max(blue_rows)
    ys = [y for y, n in enumerate(blue_rows) if n > best * 0.5]
    y0, y1 = min(ys) - 3, max(ys) + 4
    xs = [x for x in range(img.width())
          if any((lambda c: c.blue() > 200 and c.red() < 100)(img.pixelColor(x, y))
                 for y in range(min(ys), max(ys) + 1))]
    x0, x1 = min(xs) - 3, max(xs) + 4
    lines = []
    nblack = 0
    for y in range(max(0, y0), min(img.height(), y1)):
        row = ''
        for x in range(max(0, x0), min(img.width(), x1)):
            c = img.pixelColor(x, y)
            if c.red() < 90 and c.green() < 90 and c.blue() < 90:
                row += '#'
                nblack += 1
            elif c.red() > 235 and c.green() > 235 and c.blue() > 235:
                row += 'W'
            elif c.blue() > 200 and c.red() < 100:
                row += '.'
            else:
                row += ' '
        lines.append(row)
    print(f'--- {tag}  black={nblack}  band=y[{y0},{y1}] x[{x0},{x1}] ---')
    for ln in lines:
        print(ln[:110])
    return nblack


for tag, sup, ol in (('plain', False, False), ('suppress', True, False),
                     ('outline', False, True), ('both', True, True)):
    w = build(sup, ol)
    ascii_map(w, tag)
    w.close()
    print()
