# -*- coding: utf-8 -*-
"""临时探针：设置分组标题字体族应为 Microsoft YaHei（用户反馈默认回退宋体不精致）。"""
import os, sys
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from PyQt6.QtWidgets import QApplication, QGroupBox
from PyQt6.QtGui import QFontInfo
app = QApplication([])
from src.main import SettingsDialog
sd = SettingsDialog()
sd.show()
app.processEvents()
gbs = sd.findChildren(QGroupBox)
print('groupboxes=', len(gbs))
for gb in gbs:
    fi = QFontInfo(gb.font())
    print(repr(gb.title()), '->', fi.family(), fi.pixelSize(), 'bold=', gb.font().bold())