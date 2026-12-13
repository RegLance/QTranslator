# -*- coding: utf-8 -*-
"""临时探针2：真实主窗 offscreen 模拟流式增长，检查增长阶段末行可见性。
patch 屏幕边界为 1920x1080 让增长阶段足够长；每 5 chunk 手动 _do_height_adjust。
记录：调整后 sb.maximum()>0 且 _scrollbar_hidden（=溢出但滚动条透明+不跟随）的步数。
"""
import os, sys
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QEventLoop, QTimer
app = QApplication([])
from src.ui.translator_window import get_translator_window

def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()

w = get_translator_window()
w.resize(760, 400)
w.show()
pump(150)
w._get_current_screen_bounds = lambda: (0, 0, 1920, 1080)
w._get_screen_bounds = lambda: (0, 0, 1920, 1080)

# 模拟 _start_translation 的流式初始化
w._streaming_text = ""
w._is_streaming = True
w._last_adjusted_height = 0
w._scrollbar_hidden = False
w._user_resized_during_streaming = False
w._char_queue.clear()
w._char_timer.stop()
w._pending_finish_callback = None
w._lock_input_height()
w._hide_output_scrollbar()

TEXT = ('这是一段用于测试流式输出跟随行为的中文文本，包含足够多的字数以触发窗口增长与高度上限。' * 30)
sb = w._output_text.verticalScrollBar()
bad_steps = []
step = 0
for i in range(0, len(TEXT), 3):
    w._char_queue.extend(TEXT[i:i+3])
    w._flush_char()
    step += 1
    if step % 5 == 0:
        w._do_height_adjust()
        pump(5)
        r = w._output_text.cursorRect(w._output_text.textCursor())
        vis = r.bottom() <= w._output_text.viewport().height()
        if not vis:
            bad_steps.append((step, w._scrollbar_hidden, sb.value(), sb.maximum(),
                              w.height(), r.bottom(), w._output_text.viewport().height()))
print('total_steps=', step, 'invisible_after_adjust_steps=', len(bad_steps))
for b in bad_steps[:12]:
    print('  step/hidden/value/max/winH/endBottom/vpH =', b)
print('end: hidden=', w._scrollbar_hidden, 'value=', sb.value(), 'max=', sb.maximum(),
      'winH=', w.height())
# 模拟流式结束
w._is_streaming = False
w._show_output_scrollbar()
pump(200)
r = w._output_text.cursorRect(w._output_text.textCursor())
print('after finish: endBottom=', r.bottom(), 'vpH=', w._output_text.viewport().height(),
      'value=', sb.value(), 'max=', sb.maximum(),
      'visible=', r.bottom() <= w._output_text.viewport().height())