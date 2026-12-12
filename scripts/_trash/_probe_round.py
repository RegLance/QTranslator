# -*- coding: utf-8 -*-
"""临时探针：原文/译文盒圆角改造验证（自绘圆角盒方案）。
1 容器四角圆角（角上像素透明/露父底）
2 文本框透明（不盖住圆角）
3 焦点描边切到强调色
4 滚动条轨道不顶到圆角外
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPainter, QColor

app = QApplication(sys.argv)

from src.ui.translator_window import TranslatorWindow
from src.utils.theme import get_theme

w = TranslatorWindow()
w.resize(520, 640)
w.show()
app.processEvents()
theme = get_theme(w._theme_style)

c = w._input_container
print('container class =', type(c).__name__)


def render(widget):
    img = QImage(widget.width(), widget.height(), QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.magenta)
    p = QPainter(img)
    # 不带 DrawWindowBackground：否则 render 会先方形铺满 palette Window，
    # 把圆角外的未绘制区盖住，造成「方角」假象
    widget.render(p, flags=QWidget.RenderFlag.DrawChildren)
    p.end()
    return img


def px(img, x, y):
    col = img.pixelColor(x, y)
    return (col.red(), col.green(), col.blue(), col.alpha())


img = render(c)
cw, ch = img.width(), img.height()

from src.ui.rounded_box import RoundedBoxFrame
solo = RoundedBoxFrame(radius=6)
solo.set_box_colors('#ffffff', '#e0e0e0', '#007aff')
solo.resize(120, 60)
solo.show()
app.processEvents()
si = render(solo)
print('solo corners:', [(p, px(si, *p)) for p in ((0, 0), (2, 2), (4, 4), (6, 6))])
si.save(str(Path(__file__).resolve().parent / '_trash' / 'round_solo.png'))
print('size', cw, ch)
print('corner(0,0)   =', px(img, 0, 0), '(expect magenta)')
print('corner(2,2)   =', px(img, 2, 2), '(expect magenta)')
print('corner(4,4)   =', px(img, 4, 4))
print('inside(8,8)   =', px(img, 8, 8), '(expect bg_secondary)')
print('center        =', px(img, cw // 2, ch // 2))
print('top-mid border=', px(img, cw // 2, 0), '(expect border_color)')

w.activateWindow()
app.processEvents()
w._input_text.setFocus()
app.processEvents()
app.processEvents()
img2 = render(c)
print('container._focused =', c._focused, 'hasFocus =', w._input_text.hasFocus())
print('focused border=', px(img2, cw // 2, 0), 'accent=', theme['accent_color'])

w._input_text.setPlainText('line\n' * 200)
app.processEvents()
w._refresh_edit_scrollbar_visuals(force=True)
t0 = time.time()
while time.time() - t0 < 0.4:
    app.processEvents()
    time.sleep(0.01)
img3 = render(c)
for (x, y) in ((cw - 3, 2), (cw - 3, 4), (cw - 3, 8), (cw - 3, ch // 2), (cw - 5, ch // 2)):
    print('sb (%d,%d) = %s' % (x, y, px(img3, x, y)))
print('sb max =', w._input_text.verticalScrollBar().maximum())
sb = w._input_text.verticalScrollBar()
print('sb alpha attr =', getattr(w, '_sb_alpha__input_text', None),
      'visible =', sb.isVisible(), 'geom =', sb.geometry().getRect())
print('sb sheet head =', sb.styleSheet()[:120].replace('\n', ' '))
from PyQt6.QtCore import QPoint
origin = sb.mapTo(c, QPoint(0, 0))
print('sb origin in container =', (origin.x(), origin.y()))
img4 = render(c)
for (x, y) in ((origin.x() + 4, origin.y() + 4), (origin.x() + 4, ch // 2),
               (origin.x() + 4, origin.y() + 20)):
    print('track (%d,%d) = %s' % (x, y, px(img4, x, y)))

out = Path(__file__).resolve().parent / '_trash'
c.grab().save(str(out / 'round_box.png'))
w._output_container.grab().save(str(out / 'round_box_out.png'))
# 模拟实机合成：圆角外未绘制区露窗口底色
comp = QImage(cw, ch, QImage.Format.Format_ARGB32)
comp.fill(QColor(theme['bg_color']))
pc = QPainter(comp)
pc.drawImage(0, 0, img4)
pc.end()
comp.save(str(out / 'round_box_composited.png'))
print('saved')
