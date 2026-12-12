# -*- coding: utf-8 -*-
"""设置窗口分类 Tab 组件。

- SettingsTabBar：顶部一排可勾选的扁平 tab 按钮 + 底部滑动指示条
  （QPropertyAnimation 驱动 geometry，220ms OutCubic）。
- AnimatedStackedWidget：分类页容器，切换立即显示新页（内容零动画；
  滑入与淡入先后因「回弹」观感/渲染路径跳变被用户要求移除）。

样式全部走 objectName 选择器，由设置窗口的合并主题样式表统一着色，
本模块不硬编码任何颜色。
"""

from PyQt6.QtCore import (
    Qt, QPoint, QRect, QTimer, QPropertyAnimation,
    QEasingCurve, pyqtSignal,
)
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QButtonGroup, QFrame,
    QStackedWidget, QSizePolicy, QScrollArea,
)

try:
    from .anim_clock import PreciseAnimDriver
except ImportError:
    from src.ui.anim_clock import PreciseAnimDriver


class SettingsTabBar(QWidget):
    """设置分类 tab 栏（带滑动指示条动画）。"""

    current_changed = pyqtSignal(int)

    INDICATOR_HEIGHT = 3
    INDICATOR_INSET = 6      # 指示条相对按钮左右各缩进
    SLIDE_MS = 220

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsTabBar")
        # QSS 边框需要 StyledBackground 才生效
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(36)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(4, 0, 4, 0)
        self._layout.setSpacing(2)
        # 前后各一个 stretch → tab 组整体水平居中
        self._layout.addStretch(1)
        self._layout.addStretch(1)

        self._buttons = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self._on_id_clicked)
        self._current = -1

        # 滑动指示条（不进布局，手动定位在选中 tab 底部）
        self._indicator = QFrame(self)
        self._indicator.setObjectName("settingsTabIndicator")
        self._indicator.setFixedHeight(self.INDICATOR_HEIGHT)
        self._indicator.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._indicator.hide()

        self._anim = QPropertyAnimation(self._indicator, b"geometry", self)
        self._anim.setDuration(self.SLIDE_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._driver = PreciseAnimDriver(self._anim, self)

    # ---- 构建 ----

    def add_tab(self, text: str) -> int:
        btn = QPushButton(text)
        btn.setObjectName("settingsTabBtn")
        btn.setCheckable(True)
        btn.setFixedHeight(30)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        index = len(self._buttons)
        self._buttons.append(btn)
        self._group.addButton(btn, index)
        # 插到尾部 stretch 之前，保持居中
        self._layout.insertWidget(self._layout.count() - 1, btn)
        if index == 0:
            btn.setChecked(True)
            self._current = 0
        return index

    def count(self) -> int:
        return len(self._buttons)

    def set_tab_texts(self, texts):
        """语言切换：重设文案（宽度变化后指示条需重定位）。"""
        for btn, text in zip(self._buttons, texts):
            btn.setText(text)
        QTimer.singleShot(0, lambda: self.refresh_indicator(False))

    # ---- 切换 ----

    def _on_id_clicked(self, index: int):
        self.set_current(index, animate=True)

    def set_current(self, index: int, animate: bool = True):
        if index == self._current or not (0 <= index < len(self._buttons)):
            return
        self._current = index
        self._buttons[index].setChecked(True)
        self.refresh_indicator(animate)
        self.current_changed.emit(index)

    def current_index(self) -> int:
        return self._current

    # ---- 指示条 ----

    def _target_rect(self) -> QRect:
        btn = self._buttons[self._current]
        return QRect(
            btn.x() + self.INDICATOR_INSET,
            self.height() - self.INDICATOR_HEIGHT,
            max(btn.width() - 2 * self.INDICATOR_INSET, 0),
            self.INDICATOR_HEIGHT,
        )

    def refresh_indicator(self, animate: bool = False):
        if self._current < 0 or not self._buttons:
            return
        target = self._target_rect()
        if target.width() <= 0:
            return
        self._indicator.show()
        if animate and self.isVisible():
            self._driver.stop()
            self._anim.setStartValue(self._indicator.geometry())
            self._anim.setEndValue(target)
            self._driver.start()
        else:
            self._driver.stop()
            self._indicator.setGeometry(target)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh_indicator(False)

    def showEvent(self, event):
        super().showEvent(event)
        # 等布局完成后再定位（首次显示按钮几何尚未就绪）
        QTimer.singleShot(0, lambda: self.refresh_indicator(False))


class AnimatedStackedWidget(QStackedWidget):
    """分类页堆叠容器：切换立即显示新页，内容不做任何动画。

    历史（用户反馈驱动两次移除）：
    1. 水平滑入：OutCubic 尾部慢爬，观感「滑完还蹭一下」像回弹；
    2. 纯淡入：QGraphicsOpacityEffect 的 pixmap 渲染路径在分数 DPI 下
       对已滚动内容有亚像素偏移，结束摘效果切回直绘路径时向上跳 1px
       = 「向上的回弹」。
    故内容切换直接 setCurrentIndex：零动画、零 effect，从根上消除
    渲染路径跳变这一类问题。tab 指示条滑动动画保留（SettingsTabBar）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)

    @staticmethod
    def _fade_target(page):
        # 保留供回归脚本使用：返回页内容控件
        return page.widget() if isinstance(page, QScrollArea) else page

    def switch_to(self, index: int, animate: bool = True):
        # animate 参数保留兼容旧调用；现在恒为立即切换
        if index == self.currentIndex() or not (0 <= index < self.count()):
            return
        self.setCurrentIndex(index)