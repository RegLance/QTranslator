# -*- coding: utf-8 -*-
"""回归：焦点描边在「真实裁剪 + 小数物理原点」下四边单像素等宽。

用真实窗口 grab（子控件 paintEvent 带真实 deviceTransform 与真实裁剪），
逻辑坐标整数 × 1.25 产生 .0/.25/.5/.75 四种原点小数。独立进程运行
（QT_SCALE_FACTOR 必须在 QApplication 之前设置）。
"""
import os
import sys

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QT_SCALE_FACTOR'] = '1.25'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import QEventLoop, QTimer

app = QApplication([])
from src.ui.rounded_box import RoundedBoxFrame

DPR = 1.25
W, H = 300, 120
FAILS = []


def pump(ms=60):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def cov(px, bg, fc):
    num = sum((px[i] - bg[i]) * (fc[i] - bg[i]) for i in range(3))
    den = sum((fc[i] - bg[i]) ** 2 for i in range(3))
    return round(max(0.0, min(1.0, num / den)), 2)


def run_case(dark, lx, ly):
    bg = (45, 45, 45) if dark else (255, 255, 255)
    bgs = (45, 45, 45) if dark else (250, 250, 250)
    fc = (0, 122, 255)  # 默认焦点框色 = 强调色 #007AFF
    win = QWidget()
    win.resize(400, 220)
    win.setStyleSheet('background-color: %s;' % ('#1e1e1e' if dark else '#ffffff'))
    fr = RoundedBoxFrame(win, radius=6)
    fr.resize(W, H)
    fr.move(lx, ly)
    fr.set_box_colors('#%02x%02x%02x' % bgs, '#3c3c3c' if dark else '#e0e0e0',
                      '#%02x%02x%02x' % fc)
    fr.set_box_focused(True)
    win.show()
    pump()
    img = win.grab().toImage()
    ox, oy = lx * DPR, ly * DPR
    dw, dh = round(W * DPR), round(H * DPR)
    midx, midy = int(ox + dw / 2), int(oy + dh / 2)

    def at(x, y):
        c = img.pixelColor(x, y)
        return cov((c.red(), c.green(), c.blue()), bgs, fc)

    prof = {
        'left': [at(int(ox) + d, midy) for d in (0, 1, 2)],
        'top': [at(midx, int(oy) + d) for d in (0, 1, 2)],
        'right': [at(int(ox + dw) - 3 + d, midy) for d in (0, 1, 2)],
        'bottom': [at(midx, int(oy + dh) - 3 + d) for d in (0, 1, 2)],
    }
    ok = all(v == [0.0, 1.0, 0.0] for v in prof.values())
    tag = '%s origin=(%.2f,%.2f)' % ('dark' if dark else 'light', ox, oy)
    print(('PASS ' if ok else 'FAIL ') + tag, prof if not ok else '')
    if not ok:
        FAILS.append(tag)
    win.close()


for dark in (True, False):
    for lx, ly in [(80, 80), (80, 83), (83, 80), (83, 83)]:
        run_case(dark, lx, ly)

print('ALL_EDGES_OK' if not FAILS else 'FAILURES: %d' % len(FAILS))
sys.exit(0 if not FAILS else 1)
