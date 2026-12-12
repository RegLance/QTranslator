# -*- coding: utf-8 -*-
"""临时探针：定位 fade_remove_row 未完成 / 收藏计数为空 / 工具栏按钮类型。"""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)
from PyQt6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QPushButton
app = QApplication([])
from src.utils.theme import get_theme
from src.ui.list_anim import fade_remove_row
from src.ui.animated_button import AnimatedButton

def pump(ms):
    end = time.perf_counter() + ms/1000.0
    while time.perf_counter() < end:
        app.processEvents(); time.sleep(0.002)

theme = get_theme()
lw = QListWidget(); lw.resize(300, 200)
for i in range(3):
    lw.addItem(QListWidgetItem(f"row{i}"))
lw.show(); pump(80)
done = []
drv = fade_remove_row(lw, 1, lambda: done.append(1), text_color=theme['text_primary'])
print("drv=", drv, "running=", drv.is_running() if drv else None)
for i in range(8):
    pump(40)
    it = lw.item(1)
    h = it.sizeHint().height() if it else None
    print(f"t={(i+1)*40}ms count={lw.count()} row1_h={h} done={done} running={drv.is_running() if drv else '?'}")
pump(300)
print("FINAL count=", lw.count(), "done=", done)

from src.ui.vocabulary_window import get_vocabulary_window
vw = get_vocabulary_window(); vw.show(); pump(200)
print("VOC count_label=", repr(vw._count_label.text()), "list_count=", vw._list.count())
print("VOC has _reload_list=", hasattr(vw, '_reload_list'))

from src.ui.selection_toolbar import get_selection_toolbar
tb = get_selection_toolbar()
for b in tb.findChildren(QPushButton):
    print("TB btn:", type(b).__name__, repr(b.text()), b.objectName())