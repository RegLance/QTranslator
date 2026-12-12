# -*- coding: utf-8 -*-
"""临时探针：分数物理原点 vs 整数物理原点对圆角弧线覆盖单调性的影响。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['QT_SCALE_FACTOR'] = '1.25'
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding='utf-8')

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import Qt

app = QApplication(sys.argv)
from src.ui.rounded_box import RoundedBoxFrame

parent = QWidget()
parent.resize(300, 200)
parent.show()
app.processEvents()


def arc_profile(box, label):
    img = box.grab().toImage()
    print('---', label, 'device', img.width(), img.height())
    # 左上角弧线：逐行打印强蓝像素列与覆盖
    for y in range(0, 12):
        cells = []
        for x in range(0, 12):
            c = img.pixelColor(x, y)
            cov = (255 - c.red()) / 255.0  # 蓝线红通道低
            if c.blue() > 200 and c.red() < 250:
                cells.append('%d:%.0f' % (x, cov * 100))
        print(y, ' '.join(cells))


for pos, label in (((10, 20), 'dev-origin-fractional(12.5,25)'),
                   ((12, 20), 'dev-origin-integer(15,25)')):
    b = RoundedBoxFrame(parent, radius=6)
    b.set_box_colors('#ffffff', '#e0e0e0', '#007aff')
    b.set_box_focused(True)
    b.move(pos[0], pos[1])
    b.resize(120, 60)
    app.processEvents()
    print('pos logical', (b.x(), b.y()), 'dpr', b.devicePixelRatioF(),
          'dev origin', (b.x() * b.devicePixelRatioF(), b.y() * b.devicePixelRatioF()))
    arc_profile(b, label)
    b.close()
