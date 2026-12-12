# -*- coding: utf-8 -*-
"""临时探针：隔离验证裸 QWidget 的 QSS border-radius 是否生效。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication, QWidget, QFrame, QPushButton
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPainter

app = QApplication(sys.argv)

QSS = """
    QWidget#box {
        background-color: #ffffff;
        border: 1px solid #e0e0e0;
        border-radius: 20px;
    }
"""

for cls in (QWidget, QFrame, QPushButton):
    w = cls()
    w.setObjectName("box")
    w.setStyleSheet(QSS if cls is not QPushButton else
                    "QPushButton { background-color:#ffffff; border:1px solid #e0e0e0; border-radius:6px; }")
    w.resize(120, 60)
    w.show()
    app.processEvents()
    img = w.grab().toImage()
    corners = [(0, 0), (5, 5), (10, 10), (19, 19), (60, 30)]
    print(cls.__name__, 'grab ', [(p, img.pixelColor(*p).alpha()) for p in corners])
    img2 = QImage(120, 60, QImage.Format.Format_ARGB32)
    img2.fill(Qt.GlobalColor.magenta)
    p = QPainter(img2)
    w.render(p)
    p.end()
    print(cls.__name__, 'render', [(p, img2.pixelColor(*p).name()) for p in corners])
    w.close()
