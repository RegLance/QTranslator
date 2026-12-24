# -*- coding: utf-8 -*-
"""临时探针：新建即切换 / 输入不重叠 / 失败后可继续。用完移 _trash。"""
import os, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _root)
from PyQt6.QtCore import QPoint, QTimer, QThread, pyqtSignal
from PyQt6.QtWidgets import QApplication
app = QApplication([])
from src.ui import chat_window as CW
from src.core.chat_store import ChatStore

tmp = tempfile.mkdtemp(prefix='qt_probe_')
st = ChatStore()
st._path = __import__('pathlib').Path(tmp) / 'chat_sessions.json'
st._sessions = []
CW.get_chat_store = lambda: st

w = CW.ChatWindow()
w._apply_theme_impl()
w.show()
w.resize(900, 600)
app.processEvents()

# --- Bug1: 新建即切换 ---
old = w._current_session_id
w._new_session_btn.click()
app.processEvents()
new_ids = [s['id'] for s in st._sessions]
print('BUG1 old=', old, 'current=', w._current_session_id,
      'switched=', w._current_session_id != old and w._current_session_id in new_ids)

# --- Bug2: 输入文字与悬浮按钮不重叠 ---
w._input_edit.setPlainText('x' * 400)
app.processEvents()
ib = w._input_box
off = w._input_edit.mapTo(ib, QPoint(0, 0))
text_left = off.x() + 40
text_right = off.x() + w._input_edit.width() - 40
ab, sb = w._attach_btn, w._send_btn
print('BUG2 text_left=', text_left, 'attach_right=', ab.x() + ab.width(),
      'text_right=', text_right, 'send_left=', sb.x(),
      'no_overlap=', ab.x() + ab.width() <= text_left and sb.x() >= text_right)

# --- Bug3: 失败收尾 + 恢复后可继续 ---
sid = w._current_session_id
st.append_message(sid, 'user', 'hello')
st.append_message(sid, 'assistant', '')
w._worker = None
w._on_failed('connection reset')
app.processEvents()
last = st.get_session(sid)['messages'][-1]
print('BUG3 persisted_error=', last.get('error') is True,
      'worker_cleared=', w._worker is None,
      'stream_label_cleared=', w._stream_label is None,
      'send_enabled=', w._send_btn.isEnabled())


class FakeWorker(QThread):
    chunk = pyqtSignal(str)
    reasoning_chunk = pyqtSignal(str)
    tool_info = pyqtSignal(object)
    finished_ok = pyqtSignal(str, str)
    failed = pyqtSignal(str)
    context_compressed = pyqtSignal(str, str, int)
    confirm_request = pyqtSignal(str, str)

    def __init__(self, *a, **k):
        super().__init__()

    def run(self):
        self.chunk.emit(' recovered reply')
        self.finished_ok.emit('recovered reply', '')

    def cancel(self):
        pass


CW.ChatWorker = FakeWorker
w._input_edit.setPlainText('continue please')
w.send_message()
for _ in range(20):
    app.processEvents()
    QThread.msleep(10)
last = st.get_session(sid)['messages'][-1]
print('BUG3 continued=', last.get('content') == 'recovered reply',
      'send_enabled_after=', w._send_btn.isEnabled())
sys.stdout.flush()
os._exit(0)