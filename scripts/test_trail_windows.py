# -*- coding: utf-8 -*-
"""指示条残影回归（真实 Windows 平台，手动跑）。

背景：分数 DPI + 分层窗口下脏区 flush 取整漏像素，指示条旧边缘 / 滚动区
顶缘会留下蓝色残影细条（offscreen / grab() / PrintWindow 都是全量重渲染，
看不到该伪影，必须屏幕抓图）。修复 = 动画每 tick 重绘 tab 带区 +
动画结束 / 滚动停止整窗兜底（main.py _repaint_tab_band）。

运行：.venv\\Scripts\\python.exe scripts\\test_trail_windows.py
注意：会在屏幕 (60,60) 显示设置窗口约 8 秒（WA_ShowWithoutActivating
不抢焦点）。判定：相对静止基线新增的「蓝色」像素 = 残影，必须为 0；
灰色单行细条属边框抗锯齿合法渲染，不计。
"""
import os, sys, time
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QPoint, Qt
app = QApplication([])
from main import SettingsDialog

dlg = SettingsDialog()
dlg.resize(720, 640)
dlg.move(60, 60)
dlg.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
dlg.show()


def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


pump(250)
bar = dlg._tab_bar
scale = dlg.devicePixelRatioF()


def snap():
    app.processEvents()
    time.sleep(0.05)
    img = app.primaryScreen().grabWindow(0).toImage()
    g = dlg.frameGeometry()
    return img.copy(int(g.x() * scale), int(g.y() * scale),
                    int(dlg.width() * scale), int(dlg.height() * scale))


def badset(crop):
    ind = bar._indicator.geometry()
    ax0 = int((bar.x() + ind.x()) * scale) - 3
    ax1 = int((bar.x() + ind.x() + ind.width()) * scale) + 3
    y0 = int((bar.y() + bar.height() - 5) * scale)
    y1 = int((bar.y() + bar.height()) * scale) + 1
    x0, x1 = int(bar.x() * scale), int((bar.x() + bar.width()) * scale)
    out = {}
    for y in range(y0, y1):
        for x in range(x0, x1):
            if ax0 <= x <= ax1:
                continue
            c = crop.pixel(x, y) & 0xFFFFFF
            if c not in (0xF5F5F5, 0xEBEBEB):
                out[(x, y)] = c
    return out


def blue_ghosts(base):
    g = {k: v for k, v in badset(snap()).items() if k not in base}
    return {k: v for k, v in g.items() if (v & 0xFF) > ((v >> 16) & 0xFF) + 30}


def scroll(i, v=150):
    sb = dlg._category_pages[i].verticalScrollBar()
    sb.setValue(min(v, sb.maximum()))
    pump(250)


def reset():
    dlg.update()
    pump(150)


base = badset(snap())
fails = []

bar.set_current(3)
pump(400)
scroll(3)
g = blue_ghosts(base)
print(f"A animated+scroll blue ghosts={len(g)}")
fails += [("A", g)] if g else []
reset()

scroll(3, 60)
scroll(3, 200)
g = blue_ghosts(base)
print(f"B scroll-only blue ghosts={len(g)}")
fails += [("B", g)] if g else []
reset()

for i in (1, 4, 2, 5):
    bar.set_current(i)
    pump(60)
pump(400)
scroll(5)
g = blue_ghosts(base)
print(f"C rapid+scroll blue ghosts={len(g)}")
fails += [("C", g)] if g else []
reset()

dlg.close()
if fails:
    for tag, g in fails:
        print(f"FAILED {tag}: {list(g.items())[:8]}")
    sys.exit(1)
print("ALL_PASS")