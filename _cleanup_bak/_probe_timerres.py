# -*- coding: utf-8 -*-
"""临时探针：稳健帧率测量。
用 1000ms 长动画（突发补帧被摊薄），跑 5 次取中位数；
对比 timeBeginPeriod(1) 前后，判断是否受 Windows 15.6ms 调度节流量化。"""
import os, sys, time, ctypes, statistics
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
from PyQt6.QtWidgets import QApplication
app = QApplication([])
from src.ui.anim_clock import animate_float, TICK_MS

DUR = 1000

def pump(ms):
    end = time.perf_counter() + ms/1000.0
    while time.perf_counter() < end:
        app.processEvents(); time.sleep(0.001)

def once():
    ts = []
    animate_float(app, 0.0, 1.0, DUR, lambda v: ts.append(time.perf_counter()))
    pump(DUR + 150)
    if len(ts) < 2:
        return 0.0, 0
    span = ts[-1] - ts[0]
    return ((len(ts)-1)/span if span > 0 else 0.0), len(ts)

def series(tag, n=5):
    out = []
    for _ in range(n):
        fps, frames = once()
        out.append(fps)
    print(f"{tag:22s} median={statistics.median(out):6.1f}fps "
          f"min={min(out):6.1f} max={max(out):6.1f}  runs={[round(x) for x in out]}")
    return statistics.median(out)

print(f"TICK_MS={TICK_MS} target={1000.0/TICK_MS:.0f}fps, animation={DUR}ms")
base = series("default")
winmm = ctypes.windll.winmm
winmm.timeBeginPeriod(1)
hi = series("timeBeginPeriod(1)")
winmm.timeEndPeriod(1)
print(f"\n判定: default={base:.1f}fps period1={hi:.1f}fps "
      f"{'需要提高分辨率' if hi > base * 1.3 else '分辨率不是瓶颈'}")