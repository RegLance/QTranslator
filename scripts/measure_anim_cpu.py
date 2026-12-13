# -*- coding: utf-8 -*-
"""临时探针：高帧率动画的 CPU 代价实测。

对比三种状态各 3 秒的进程 CPU 时间：
  idle  ：事件循环空转，无动画
  anim  ：分层按钮点击动画连续循环（真实 UpdateLayeredWindow，窗口保持隐藏）
  widget ：AnimatedButton 按压/弹回连续循环（真实 QWidget 重绘）
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QPointF, QEvent, Qt
from PyQt6.QtGui import QMouseEvent

app = QApplication(sys.argv)

from src.ui.translate_button import TranslateButton, CLICK_ANIM_DURATION_MS
from src.ui.animated_button import AnimatedButton
from src.ui.anim_clock import TICK_MS, timer_resolution_held

SECONDS = 3.0


def run_idle():
    end = time.perf_counter() + SECONDS
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


def run_layered():
    tb = TranslateButton()
    tb._pos_x, tb._pos_y = -1000, -1000   # 保持隐藏，不 ShowWindow
    frames = [0]
    real = tb._composite

    def counting(a, x, y):
        frames[0] += 1
        real(a, x, y)

    tb._composite = counting
    end = time.perf_counter() + SECONDS
    while time.perf_counter() < end:
        tb._visible = True
        tb._start_click_animation()
        while tb._click_active and time.perf_counter() < end:
            app.processEvents()
            time.sleep(0.001)
    tb.hide()
    return frames[0]


def run_widget():
    b = AnimatedButton()
    b.resize(28, 28)
    b.show()
    presses = [0]
    end = time.perf_counter() + SECONDS
    while time.perf_counter() < end:
        b.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(14, 14),
                                      QPointF(14, 14), Qt.MouseButton.LeftButton,
                                      Qt.MouseButton.LeftButton,
                                      Qt.KeyboardModifier.NoModifier))
        presses[0] += 1
        t_end = time.perf_counter() + 0.07
        while time.perf_counter() < t_end:
            app.processEvents()
            time.sleep(0.001)
        b.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(14, 14),
                                        QPointF(14, 14), Qt.MouseButton.LeftButton,
                                        Qt.MouseButton.NoButton,
                                        Qt.KeyboardModifier.NoModifier))
        t_end = time.perf_counter() + 0.2
        while time.perf_counter() < t_end:
            app.processEvents()
            time.sleep(0.001)
    b.close()
    return presses[0]


print('TICK_MS =', TICK_MS)
for name, fn in (('idle', run_idle), ('layered', run_layered), ('widget', run_widget)):
    app.processEvents()
    c0, w0 = time.process_time(), time.perf_counter()
    extra = fn()
    c1, w1 = time.process_time(), time.perf_counter()
    cpu_ms = (c1 - c0) * 1000
    wall = w1 - w0
    print('%-8s wall=%.2fs cpu=%7.1fms  = %5.1f%% of one core   extra=%s'
          % (name, wall, cpu_ms, 100 * cpu_ms / (wall * 1000), extra))
print('resolution held at rest =', timer_resolution_held())
