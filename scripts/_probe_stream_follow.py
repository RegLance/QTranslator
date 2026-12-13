# -*- coding: utf-8 -*-
"""临时探针：流式逐字插入时「贴底跟随」在哪一步断掉。
模拟 translator_window._flush_char 的跟随门：
  was_at_bottom = value >= maximum - 10 （插入前）
  insertText 后 if not hidden and was_at_bottom: setValue(maximum())
变体：A 裸跟随 / B 每 chunk 重设 sb QSS（模拟 fade tick）/ C 带 viewport 子 QLabel 光标
度量：插入后末行 cursorRect(End).bottom() 是否 <= viewport.height()（可见）。
"""
import os, sys
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from PyQt6.QtWidgets import QApplication, QTextEdit, QLabel
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtCore import Qt

app = QApplication([])

TEXT = ('这是一段用于测试流式输出跟随行为的中文文本，'*40)

def run(variant):
    te = QTextEdit()
    te.setFont(QFont('Microsoft YaHei', 14))
    te.resize(400, 300)
    te.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    te.show()
    app.processEvents()
    caret = None
    if variant == 'C':
        caret = QLabel(te.viewport())
        caret.setFixedWidth(2)
    sb = te.verticalScrollBar()
    bad_from = None
    lag_seen = 0
    for i in range(0, len(TEXT), 3):
        chunk = TEXT[i:i+3]
        was_at_bottom = sb.value() >= sb.maximum() - 10
        max_before = sb.maximum()
        cur = te.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        cur.insertText(chunk)
        max_after = sb.maximum()
        if variant == 'B':
            sb.setStyleSheet('QScrollBar:vertical{background:transparent;width:8px;}')
        if variant == 'C' and caret is not None:
            r = te.cursorRect(te.textCursor())
            caret.setFixedHeight(max(8, r.height()))
            caret.move(r.right()+1, r.top())
            caret.show()
        if was_at_bottom:
            sb.setValue(sb.maximum())
        app.processEvents()
        if sb.maximum() > max_after:
            lag_seen += 1
        r = te.cursorRect(te.textCursor())
        visible = r.bottom() <= te.viewport().height()
        if not visible and bad_from is None:
            bad_from = i
        if bad_from is not None and visible:
            bad_from = -bad_from  # recovered marker
            break
    print(variant, 'first_invisible_char=', bad_from, 'range_lag_chunks=', lag_seen,
          'value=', sb.value(), 'max=', sb.maximum(),
          'viewport_h=', te.viewport().height(),
          'end_bottom=', te.cursorRect(te.textCursor()).bottom())
    te.deleteLater()

for v in ('A', 'B', 'C'):
    run(v)