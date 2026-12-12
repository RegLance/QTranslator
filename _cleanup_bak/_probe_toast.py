# -*- coding: utf-8 -*-
"""临时探针：toast 淡入/淡出时序。"""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import main as _m   # 复现批量测试环境（先导入 main）
from src.ui.toast import SimpleToastWidget, UndoToastWidget

def pump(ms):
    end = time.perf_counter() + ms/1000.0
    while time.perf_counter() < end:
        app.processEvents(); time.sleep(0.002)

def state(o):
    try:
        return f"vis={o.isVisible()} op={o.windowOpacity():.3f}"
    except RuntimeError:
        return "DELETED"

st = SimpleToastWidget.show_message("测试")
for i in range(6):
    pump(40); print(f"simple t={(i+1)*40}", state(st))
pump(600)
print("simple after 840ms:", state(st))

calls = []
ut = UndoToastWidget.show_message("已删除 1 条记录", lambda: calls.append(1))
pump(200)
print("undo before:", state(ut))
ut._on_undo()
for i in range(8):
    pump(120); print(f"undo t={(i+1)*120}", state(ut), "fade_active=", end="")
    try:
        print(ut._fade_timer.isActive())
    except RuntimeError:
        print("DELETED")
print("calls=", calls)