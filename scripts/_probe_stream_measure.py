# -*- coding: utf-8 -*-
"""临时探针3：增长阶段溢出来源量化——实际 document 排版宽度/行高 vs 测算 doc。"""
import os, sys
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtGui import QTextDocument
app = QApplication([])
from src.ui.translator_window import get_translator_window

def pump(ms):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()

w = get_translator_window()
w.resize(760, 400); w.show(); pump(150)
w._get_current_screen_bounds = lambda: (0, 0, 1920, 1080)
w._get_screen_bounds = lambda: (0, 0, 1920, 1080)
w._streaming_text = ""; w._is_streaming = True; w._last_adjusted_height = 0
w._scrollbar_hidden = False; w._user_resized_during_streaming = False
w._char_queue.clear(); w._char_timer.stop(); w._pending_finish_callback = None
w._lock_input_height(); w._hide_output_scrollbar()
TEXT = ('这是一段用于测试流式输出跟随行为的中文文本，包含足够多的字数以触发窗口增长与高度上限。' * 30)
for i in range(0, 400, 3):
    w._char_queue.extend(TEXT[i:i+3]); w._flush_char()
w._do_height_adjust(); pump(5)
te = w._output_text
doc = te.document()
vp = te.viewport()
print('vp w/h =', vp.width(), vp.height())
print('edit h =', te.height(), 'frame h =', te.parentWidget().height(),
      'container h =', te.parentWidget().parentWidget().height())
print('actual doc: textWidth=', doc.textWidth(), 'margin=', doc.documentMargin(),
      'sizeH=', doc.size().height(), 'lines=', doc.lineCount())
print('sb max=', te.verticalScrollBar().maximum())
for width in (vp.width(), vp.width()-8, vp.width()-16, vp.width()+8):
    d = QTextDocument(); d.setDefaultFont(te.font()); d.setTextWidth(width)
    d.setPlainText(te.toPlainText())
    print('measure width=', width, 'H=', int(d.size().height()), 'lines=', d.lineCount())
print('required=', w._calculate_required_height(), 'winH=', w.height())
print('edit QSS padding snippet:', [s for s in te.styleSheet().split('}') if 'padding' in s][:3])