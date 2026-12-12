# -*- coding: utf-8 -*-
"""临时探针：圆角盒描边物理像素剖面（100% / 125% DPI）。
直线边应恰好 1 物理像素纯色，无抗锯齿杂散列（毛刺）。
"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPainter, QColor

app = QApplication(sys.argv)

from src.ui.rounded_box import RoundedBoxFrame

ACC = '#007aff'
BG = '#ffffff'
PARENT = '#f5f5f5'


def profile(dpr_label):
    w = RoundedBoxFrame(radius=6)
    w.set_box_colors(BG, '#e0e0e0', ACC)
    w.set_box_focused(True)
    w.resize(120, 60)
    w.show()
    app.processEvents()
    dpr = w.devicePixelRatioF()
    # grab 走与实机相同的绘制路径，返回物理分辨率 pixmap。
    # 默认 DrawWindowBackground 只影响未绘制区（角外），不影响描边剖面判定
    img = w.grab().toImage()
    dw, dh = img.width(), img.height()
    print('---', dpr_label, 'dpr=', dpr, 'device=', dw, dh)
    midy = dh // 2
    row = [img.pixelColor(x, midy).name() for x in range(6)]
    print('left edge row  x0..5 :', row)
    midx = dw // 2
    col = [img.pixelColor(midx, y).name() for y in range(6)]
    print('top edge col   y0..5 :', col)
    rowr = [img.pixelColor(dw - 1 - x, midy).name() for x in range(6)]
    print('right edge row       :', rowr)
    colb = [img.pixelColor(midx, dh - 1 - y).name() for y in range(6)]
    print('bottom edge col      :', colb)
    # 直线边杂散列统计：边缘第一物理像素应纯accent，第二应纯bg
    ok = (row[0] == ACC and row[1] == BG and col[0] == ACC and col[1] == BG
          and rowr[0] == ACC and rowr[1] == BG and colb[0] == ACC and colb[1] == BG)
    print('CRISP_1DEV_PX =', ok)
    # 圆角剖面（左上角对角线）
    diag = [img.pixelColor(i, i).name() for i in range(10)]
    print('corner diag          :', diag)
    w.close()
    return ok


a = profile('scale=1')
print()
b = profile('scale=1.25')
print('ALL_CRISP =', a and b)
