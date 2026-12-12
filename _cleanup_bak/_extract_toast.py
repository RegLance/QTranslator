# -*- coding: utf-8 -*-
"""把 main.py 里的 Toast 三件套抽取到 src/ui/toast.py（单一来源），
main.py 改为 re-export，保持既有调用与测试兼容。"""
import io, os, sys

ROOT = r"D:\QTranslator"
MAIN = os.path.join(ROOT, "src", "main.py")
TOAST = os.path.join(ROOT, "src", "ui", "toast.py")

with io.open(MAIN, "r", encoding="utf-8") as f:
    text = f.read()

start_marker = "class FadeableToastBase(QWidget):"
end_marker = "class CustomActionWorker(QThread):"
start = text.index(start_marker)
end = text.index(end_marker)
block = text[start:end].rstrip() + "\n"

header = '''# -*- coding: utf-8 -*-
"""全局 Toast 提示组件（从 main.py 抽取，供主窗/设置/各浮层共用）。

- SimpleToastWidget：单行成功提示（绿底 ✓），2s 自动淡出
- ToastWidget：标题+消息，支持 success/info/warning/error 四色
- FadeableToastBase：淡出与底部居中定位的公共基类

只依赖 Qt，不反向依赖 main，避免循环导入。
"""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout,
    QGraphicsDropShadowEffect, QApplication,
)


'''

with io.open(TOAST, "w", encoding="utf-8", newline="\n") as f:
    f.write(header + block)

reexport = (
    "# Toast 组件已抽取到 ui/toast.py（主窗复制/收藏等反馈共用），re-export 保持兼容\n"
    "try:\n"
    "    from .ui.toast import FadeableToastBase, SimpleToastWidget, ToastWidget\n"
    "except ImportError:\n"
    "    from src.ui.toast import FadeableToastBase, SimpleToastWidget, ToastWidget\n"
    "\n\n"
)
new_text = text[:start] + reexport + text[end:]
with io.open(MAIN, "w", encoding="utf-8", newline="\n") as f:
    f.write(new_text)

print("extracted_lines=", block.count("\n"))
print("toast_bytes=", os.path.getsize(TOAST))
print("main_bytes=", os.path.getsize(MAIN))