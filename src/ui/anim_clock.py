# -*- coding: utf-8 -*-
"""高帧率动画时钟驱动。

Qt 的 QUnifiedTimer 固定 16ms tick（≈60fps，实测精确计时器/timeBeginPeriod
都改不了它）。要高帧率只能自己驱动：用 Qt.PreciseTimer 每 TICK_MS 调一次
QAbstractAnimation.setCurrentTime()，缓动/属性插值仍走 Qt 原有管线。

用法：
    driver = PreciseAnimDriver(animation, parent)
    driver.start()          # 代替 animation.start()
    driver.stop()           # 代替 animation.stop()
    driver.finished.connect(...)   # 代替 animation.finished（手动驱动不发射原信号）

注意：被驱动的 animation（含 group 的子动画）不要再调用 start()。
"""

import sys
import ctypes

from PyQt6.QtCore import (
    QObject, QTimer, Qt, QElapsedTimer, pyqtSignal, pyqtProperty,
    QPropertyAnimation, QEasingCurve,
)

# tick 间隔：4ms ≈ 250fps 目标。用户要求实际帧率下限 120fps。
# 这是全局唯一旋钮：所有走 PreciseAnimDriver / animate_float 的动画都跟随。
TICK_MS = 4

# ── Windows 定时器分辨率 ──────────────────────────────────────
# Windows 默认调度节拍 15.6ms：不提分辨率时 4ms 的 PreciseTimer 会被量化，
# 实测中位数仅 18.8fps（7~252 剧烈抖动）；timeBeginPeriod(1) 后中位数 246fps。
# 因此动画期间必须提分辨率。用引用计数：只在有动画在跑时持有，全部结束
# 立即 timeEndPeriod 恢复，避免常驻抬高系统节拍增加功耗。
_TIMER_RES_HELD = 0
_winmm = None
if sys.platform == 'win32':
    try:
        _winmm = ctypes.windll.winmm
    except Exception:
        _winmm = None


def hold_timer_resolution():
    """动画开始：持有 1ms 分辨率（引用计数，可重入）。"""
    global _TIMER_RES_HELD
    if _winmm is None:
        return
    try:
        if _TIMER_RES_HELD == 0:
            _winmm.timeBeginPeriod(1)
        _TIMER_RES_HELD += 1
    except Exception:
        pass


def release_timer_resolution():
    """动画结束：释放一次持有，归零时恢复系统默认分辨率。"""
    global _TIMER_RES_HELD
    if _winmm is None or _TIMER_RES_HELD <= 0:
        return
    try:
        _TIMER_RES_HELD -= 1
        if _TIMER_RES_HELD == 0:
            _winmm.timeEndPeriod(1)
    except Exception:
        pass


def timer_resolution_held() -> int:
    """当前持有计数（测试/诊断用）。"""
    return _TIMER_RES_HELD


class PreciseAnimDriver(QObject):
    """用精确计时器手动推进 QAbstractAnimation（或动画组）。"""

    finished = pyqtSignal()
    ticked = pyqtSignal()

    def __init__(self, animation=None, parent=None):
        super().__init__(parent)
        self._anim = animation
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._elapsed = QElapsedTimer()
        self._running = False
        self._res_held = False
        # 父对象销毁导致 driver 被删时也要归还分辨率，避免计数泄漏
        self.destroyed.connect(self._on_destroyed)

    def _on_destroyed(self, *_):
        if getattr(self, '_res_held', False):
            self._res_held = False
            release_timer_resolution()

    def _hold_res(self):
        if not self._res_held:
            self._res_held = True
            hold_timer_resolution()

    def _release_res(self):
        if self._res_held:
            self._res_held = False
            release_timer_resolution()

    def set_animation(self, animation):
        self.stop()
        self._anim = animation

    def start(self):
        if self._anim is None:
            return
        self._anim.stop()
        # 关键：Paused 态才接受 setCurrentTime 写属性（Stopped 态不写，实测），
        # 且 pause() 会把动画从 Qt 内置 16ms 时钟上摘下来，避免双时钟打架。
        self._anim.start()
        self._anim.pause()
        self._anim.setCurrentTime(0)
        self._elapsed.start()
        self._running = True
        self._hold_res()
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self._running = False
        self._release_res()
        if self._anim is not None:
            self._anim.stop()

    def is_running(self) -> bool:
        return self._running

    def _tick(self):
        if self._anim is None:
            self.stop()
            return
        ms = self._elapsed.elapsed()
        total = self._anim.totalDuration()
        if ms >= total:
            self._timer.stop()
            self._running = False
            self._release_res()
            self._anim.setCurrentTime(total)
            self._anim.stop()
            self.finished.emit()
        else:
            self._anim.setCurrentTime(ms)
        self.ticked.emit()


class FloatChannel(QObject):
    """可动画的浮点通道：给「没有现成 Qt 属性」的量（透明度系数、
    进度、hover 强度等）提供 QPropertyAnimation 可驱动的载体。"""

    valueChanged = pyqtSignal(float)

    def __init__(self, parent=None, initial: float = 0.0):
        super().__init__(parent)
        self._v = float(initial)

    def _get(self) -> float:
        return self._v

    def _set(self, v):
        self._v = float(v)
        self.valueChanged.emit(self._v)

    value = pyqtProperty(float, fget=_get, fset=_set, notify=valueChanged)


def stop_driver(driver):
    """安全停止一个 driver（它可能已随动画结束自毁，调用会抛 RuntimeError）。"""
    if driver is None:
        return
    try:
        driver.stop()
    except RuntimeError:
        pass


def animate_float(parent, start: float, end: float, duration_ms: int,
                  on_update, easing=QEasingCurve.Type.OutCubic,
                  on_finished=None) -> PreciseAnimDriver:
    """高帧率驱动一个浮量从 start 到 end，每帧回调 on_update(value)。

    返回的 driver 以 parent 为父对象；动画结束后通道/动画/driver 自动
    deleteLater，长期运行的窗口不会累积死动画对象。调用方保存的引用
    在结束后可能已失效，停止请用 stop_driver()。
    """
    channel = FloatChannel(parent, initial=start)
    anim = QPropertyAnimation(channel, b"value", parent)
    anim.setDuration(max(1, int(duration_ms)))
    anim.setStartValue(float(start))
    anim.setEndValue(float(end))
    anim.setEasingCurve(easing)
    channel.valueChanged.connect(on_update)
    driver = PreciseAnimDriver(anim, parent)
    if on_finished is not None:
        driver.finished.connect(on_finished)

    def _cleanup():
        channel.deleteLater()
        anim.deleteLater()
        driver.deleteLater()

    driver.finished.connect(_cleanup)
    driver.start()
    return driver

def crossfade_repaint(widget, apply_fn, ms=160):
    """换主题等整窗重样式：抓旧帧→应用新样式→旧帧覆盖层淡出（交叉淡入）。

    覆盖层是静态 pixmap 的顶层子 QLabel，不挂在滚动内容上，
    分数 DPI 下无亚像素伪影；窗口不可见时直接应用不做动画。
    """
    if not widget.isVisible():
        apply_fn()
        return
    from PyQt6.QtWidgets import QLabel, QGraphicsOpacityEffect
    old = widget.grab()
    apply_fn()
    ov = QLabel(widget)
    ov.setPixmap(old)
    ov.setScaledContents(True)
    ov.setGeometry(widget.rect())
    ov.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    ov.show()
    ov.raise_()
    eff = QGraphicsOpacityEffect(ov)
    ov.setGraphicsEffect(eff)
    animate_float(ov, 1.0, 0.0, ms, eff.setOpacity,
                  on_finished=ov.deleteLater)
