# -*- coding: utf-8 -*-
"""临时探针：半径 6/8/10 在 125% DPI 下的圆角观感对比（4x 放大 nearest）。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['QT_SCALE_FACTOR'] = '1.25'
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPainter

app = QApplication(sys.argv)
from src.ui.rounded_box import RoundedBoxFrame

out = Path(__file__).resolve().parent / '_trash'
for radius in (6, 8, 10):
    b = RoundedBoxFrame(radius=radius)
    b.set_box_colors('#ffffff', '#e0e0e0', '#007aff')
    b.set_box_focused(True)
    b.resize(120, 60)
    b.show()
    app.processEvents()
    img = b.grab().toImage()
    corner = img.copy(0, 0, 24, 24)
    big = corner.scaled(24 * 6, 24 * 6, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation)
    big.save(str(out / ('corner_r%d.png' % radius)))
    smooth = corner.scaled(24 * 6, 24 * 6, Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    smooth.save(str(out / ('corner_r%d_smooth.png' % radius)))
    b.close()
print('saved', [str(out / ('corner_r%d.png' % r)) for r in (6, 8, 10)])
