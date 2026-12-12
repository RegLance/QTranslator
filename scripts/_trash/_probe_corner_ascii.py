# -*- coding: utf-8 -*-
"""临时探针：把用户截图的圆角区域做成 ASCII 覆盖图，看弧线阶梯/折点。"""
import sys
from pathlib import Path
from PyQt6.QtGui import QImage

sys.stdout.reconfigure(encoding='utf-8')
p = Path(r'C:\Users\WRZ\.qwenpaw\workspaces\default\media\dd2416d329824738880c3d2e8d0d36ba_image.png')
im = QImage(str(p))
print('size', im.width(), im.height())
for y in range(47, 60):
    print(y, ' '.join('%3d,%3d,%3d' % (im.pixelColor(x, y).red(),
                                       im.pixelColor(x, y).green(),
                                       im.pixelColor(x, y).blue())
                      for x in range(31, 40)))
