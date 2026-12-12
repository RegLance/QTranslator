# -*- coding: utf-8 -*-
"""临时探针：各动画路径真实帧率（下限 120fps），每路径 3 次取中位数。
帧率只统计动画在跑的区间（首帧→末帧），并校验分辨率持有计数无泄漏。"""
import os, sys, time, statistics
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
from PyQt6.QtWidgets import QApplication, QScrollArea, QPushButton
app = QApplication([])
from src.ui.anim_clock import (TICK_MS, animate_float, timer_resolution_held)
print(f"TICK_MS={TICK_MS} target={1000.0/TICK_MS:.0f}fps  held_at_start={timer_resolution_held()}")

def pump(ms):
    end = time.perf_counter() + ms/1000.0
    while time.perf_counter() < end:
        app.processEvents(); time.sleep(0.001)

def fps_of(ts):
    if len(ts) < 2:
        return 0.0
    span = ts[-1] - ts[0]
    return (len(ts)-1)/span if span > 0 else 0.0

def measure(name, start_fn, wait_ms, runs=3):
    vals = []
    for _ in range(runs):
        ts = []
        start_fn(ts)
        pump(wait_ms)
        vals.append(fps_of(ts))
    med = statistics.median(vals)
    print(f"{name:32s} median={med:6.1f}fps runs={[round(v) for v in vals]}"
          f" {'OK' if med >= 120 else 'BELOW_120'}")
    return med

# 1) 纯浮量（1s 长动画，摊薄突发补帧）
measure("animate_float (light, 1s)",
        lambda ts: animate_float(app, 0.0, 1.0, 1000,
                                 lambda v: ts.append(time.perf_counter())), 1200)

# 2) 按钮按压自绘
from src.ui.animated_button import AnimatedButton
btn = AnimatedButton("测试按钮"); btn.resize(120, 36); btn.show(); pump(80)
def f2(ts):
    orig = btn.paintEvent
    def wrapped(ev):
        ts.append(time.perf_counter()); orig(ev)
    btn.paintEvent = wrapped
    btn.pulse()
measure("AnimatedButton pulse", f2, 420)
btn.hide(); pump(60)

# 3) 设置 tab 指示条
from main import SettingsDialog
dlg = SettingsDialog(); dlg.resize(720, 640); dlg.show(); pump(200)
bar = dlg._tab_bar
_toggle = [3]
def f3(ts):
    # 必须真的切页：停在同一页再点不会触发动画（会测出 0 帧）
    _toggle[0] = 1 if _toggle[0] == 3 else 3
    bar._driver.ticked.connect(lambda: ts.append(time.perf_counter()))
    bar._buttons[_toggle[0]].click()
measure("SettingsTabBar indicator", f3, 400)
dlg.close(); pump(100)

# 4) chat 滚轮平滑滚动
from src.ui.chat_window import ChatWindow
cw = ChatWindow(); cw.resize(900, 640); cw.show(); pump(200)
cw._message_container.setMinimumHeight(4000); pump(200)
ms = cw._message_scroll
sb = ms.verticalScrollBar()
def f4(ts):
    sb.setValue(0)
    ms.stopSmooth()
    pump(60)
    sb.valueChanged.connect(lambda v: ts.append(time.perf_counter()))
    ms.smoothWheel(-1200)
measure("Chat smoothWheel (heavy)", f4, 500)

# 5) 思考块折叠
block = cw._make_reasoning_block("思考内容\n" * 3, False, 600)
block.setParent(cw); block.resize(600, 240); pump(150)
scroll = block.findChild(QScrollArea, "reasoningScroll")
tbtn = block.findChild(QPushButton, "reasoningToggle")
def f5(ts):
    cw._toggle_reasoning_collapse(scroll, tbtn)
    if scroll._grow_anim is not None:
        scroll._grow_anim.frameChanged.connect(
            lambda v: ts.append(time.perf_counter()))
measure("Reasoning collapse", f5, 420)
cw.close(); pump(150)
print(f"held_at_end={timer_resolution_held()} "
      f"{'NO_LEAK' if timer_resolution_held() == 0 else 'LEAK!'}")