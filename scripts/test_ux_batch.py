# -*- coding: utf-8 -*-
"""体验增强批量回归（1/2/3/4/5/7/8/9）。

运行：.venv\\Scripts\\python.exe scripts\\test_ux_batch.py
offscreen 平台；数据层用「无磁盘」实例测试，绝不写入用户真实历史/收藏。
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

from PyQt6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QScrollArea, QPushButton
from PyQt6.QtCore import QPoint, QPointF, QEvent, QTimeLine
from PyQt6.QtGui import QEnterEvent

app = QApplication([])

from src.utils.theme import get_theme, get_scrollbar_style, _with_alpha, focus_ring_color
from src.ui.anim_clock import animate_float, stop_driver
from src.ui.list_anim import fade_remove_row, EmptyStateOverlay
from src.ui.animated_button import AnimatedButton

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


def gone_or_hidden(obj):
    """toast 淡出后会 deleteLater：C++ 对象已销毁即视为已关闭。"""
    try:
        return not obj.isVisible()
    except RuntimeError:
        return True


def wait_for(cond, timeout_ms=2500):
    """轮询等待条件成立（避免固定 sleep 在繁忙事件循环下误判）。"""
    end = time.perf_counter() + timeout_ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.004)
    app.processEvents()
    return bool(cond())


theme = get_theme()

# ── A. 动画基础设施 ──
vals = []
fin = []
d = animate_float(app, 0.0, 1.0, 60, vals.append, on_finished=lambda: fin.append(1))
pump(140)
check("A1 animate_float reaches end", vals and abs(vals[-1] - 1.0) < 1e-6,
      f"n={len(vals)} last={vals[-1] if vals else None}")
check("A2 finished fired once", fin == [1], str(fin))
check("A3 high frame count (>60fps target)", len(vals) >= 5, f"frames={len(vals)}")
stop_driver(d)          # 可能已自毁
stop_driver(None)
check("A4 stop_driver tolerant", True)
# A9：真实帧率硬下限 120fps（1s 长动画摊薄突发补帧，3 次取中位数）
import statistics
from src.ui.anim_clock import TICK_MS, timer_resolution_held
_runs = []
for _ in range(3):
    _ts = []
    animate_float(app, 0.0, 1.0, 1000, lambda v: _ts.append(time.perf_counter()))
    pump(1200)
    _span = _ts[-1] - _ts[0] if len(_ts) >= 2 else 0
    _runs.append((len(_ts) - 1) / _span if _span > 0 else 0.0)
_med = statistics.median(_runs)
check("A9 animate_float fps >= 120", _med >= 120,
      f"{_med:.0f} fps median (TICK_MS={TICK_MS}), runs={[round(v) for v in _runs]}")
check("A10 timer resolution released at rest", timer_resolution_held() == 0,
      f"held={timer_resolution_held()}")
check("A5 scrollbar alpha=1 unchanged",
      get_scrollbar_style(theme) == get_scrollbar_style(theme, 1.0))
s05 = get_scrollbar_style(theme, 0.5)
check("A6 scrollbar alpha=0.5 rgba", "rgba(" in s05 and "width: 8px" in s05)
check("A7 _with_alpha hex", _with_alpha("#336699", 0.0) == "rgba(51, 102, 153, 0.000)",
      _with_alpha("#336699", 0.0))
check("A8 _with_alpha passthrough", _with_alpha("#336699", 1.0) == "#336699")

# ── B. Toast ──
import main as main_mod
check("B1 main re-export toast", hasattr(main_mod, "SimpleToastWidget")
      and hasattr(main_mod, "UndoToastWidget") and hasattr(main_mod, "ToastWidget"))
from src.ui.toast import UndoToastWidget, SimpleToastWidget

calls = []
ut = UndoToastWidget.show_message("已删除 1 条记录", lambda: calls.append(1))
pump(180)
check("B2 undo toast fade-in", abs(ut.windowOpacity() - 1.0) < 0.02,
      f"op={ut.windowOpacity():.3f}")
ut._on_undo()
ut._on_undo()
pump(60)
check("B3 undo fires exactly once", calls == [1], str(calls))
wait_for(lambda: gone_or_hidden(ut), 4000)   # 淡出 0.05/30ms ≈ 600ms（繁忙时更久）


def tstate(o):
    try:
        return f"vis={o.isVisible()} op={o.windowOpacity():.3f}"
    except RuntimeError:
        return "DELETED"


check("B4 undo toast hidden after undo", gone_or_hidden(ut), tstate(ut))
st = SimpleToastWidget.show_message("译文已复制到剪贴板")
wait_for(lambda: st.windowOpacity() > 0.9, 3000)
check("B5 simple toast visible+opaque", st.isVisible() and st.windowOpacity() > 0.9,
      tstate(st))
st._fade_out()
pump(900)

# ── C. 主窗：复制/收藏反馈、滚动条淡显隐、流式高度提帧 ──
from src.ui.translator_window import get_translator_window
w = get_translator_window()
w.resize(760, 520)
w.show()
pump(150)
check("C1 collect btn AnimatedButton", isinstance(w._collect_output_btn, AnimatedButton))
check("C2 copy btn AnimatedButton", isinstance(w._copy_output_btn, AnimatedButton))
w._output_text.setPlainText("hello world")
w._copy_all_text()
pump(80)
check("C3 copy toast shown", QApplication.clipboard().text() == "hello world")
sb = w._output_text.verticalScrollBar()
w._fade_scrollbar("test_out", sb, theme, 0.0, 1.0)
sb_samples = []
_end = time.perf_counter() + 0.13
while time.perf_counter() < _end:
    app.processEvents()
    sb_samples.append(getattr(w, "_sb_alpha_test_out", None))
    time.sleep(0.004)
mid = next((v for v in sb_samples if v is not None and 0.0 < v < 1.0), None)
wait_for(lambda: getattr(w, "_sb_alpha_test_out", None) == 0.0, 3000)
end_a = getattr(w, "_sb_alpha_test_out", None)
check("C4 scrollbar fade interpolates", mid is not None,
      f"mid={mid} samples={len(sb_samples)}")
check("C5 scrollbar fade ends at 0", end_a == 0.0, f"end={end_a}")
w._fade_scrollbar("test_out", sb, theme, 1.0, 0.0)
pump(220)
check("C6 scrollbar fade back to 1", getattr(w, "_sb_alpha_test_out", None) == 1.0)
w._smooth_adjust_height(w.height() + 60)
pump(20)
drv = getattr(w, "_height_driver", None)
check("C7 height driver created", drv is not None)
check("C8 height driver running (scrub mode)", bool(drv and drv.is_running()))
pump(260)
check("C9 height driver stopped after finish", bool(drv and not drv.is_running()))

# ── D. 数据层撤销（无磁盘实例）──
from src.utils.history import TranslationHistory, HistoryItem
from src.utils.vocabulary import WordVocabulary, VocabularyItem

hm = TranslationHistory.__new__(TranslationHistory)
hm._history = []
hm.flush = lambda: None
a = HistoryItem(id="20260101000001", timestamp="2026-01-01 00:00:01",
                original_text="a", translated_text="A",
                target_language="zh", source="manual")
b = HistoryItem(id="20260101000002", timestamp="2026-01-01 00:00:02",
                original_text="b", translated_text="B",
                target_language="zh", source="manual")
n = hm.restore_records([a, b])
n2 = hm.restore_records([a, b])
check("D1 history restore count", n == 2 and n2 == 0, f"{n}/{n2}")
check("D2 history newest first", [i.id for i in hm._history] == [b.id, a.id])

vm = WordVocabulary.__new__(WordVocabulary)
vm._items = {}
vm._order = []
vm._schedule_save = lambda: None
it = VocabularyItem(word="apple", translation="苹果")
m1 = vm.restore_items([it])
m2 = vm.restore_items([it])
check("D3 vocab restore dedupe", m1 == 1 and m2 == 0, f"{m1}/{m2}")
check("D4 vocab order restored", vm._order == ["apple"], str(vm._order))

# ── E. 行删除动画 + 空状态 ──
lw = QListWidget()
lw.resize(300, 200)
for i in range(3):
    lw.addItem(QListWidgetItem(f"row{i}"))
lw.show()
pump(80)
done = []
row_drv = fade_remove_row(lw, 1, lambda: done.append(1), text_color=theme['text_primary'])
wait_for(lambda: done == [1])
check("E1 row removed after fade", lw.count() == 2 and done == [1],
      f"count={lw.count()} done={done}")
check("E2 remaining rows correct",
      [lw.item(i).text() for i in range(lw.count())] == ["row0", "row2"])
stop_driver(row_drv)   # 确保后续 clear() 不会撞上仍在跑的动画
ov = EmptyStateOverlay(lw, theme, "暂无翻译历史", "翻译后会自动保存到这里")
ov.sync(lw.count())
check("E3 overlay hidden when non-empty", not ov._label.isVisible())
lw.clear()
ov.sync(0)
pump(40)
check("E4 overlay shown when empty", ov._label.isVisible())
ov.set_text("未找到匹配的记录", "换个关键词试试")
check("E5 search-empty variant", "未找到匹配的记录" in ov._label.text())
fade_remove_row(lw, 5, lambda: done.append(2))
check("E6 missing row -> immediate done", done == [1, 2])

# ── F. 历史 / 收藏窗口结构 ──
from src.ui.history_window import get_history_window
from src.ui.vocabulary_window import get_vocabulary_window
hw = get_history_window()
hw.show()
pump(120)
check("F1 history empty overlay exists", hasattr(hw, '_empty_overlay'))
check("F2 history count status", "条记录" in hw._status_label.text(),
      hw._status_label.text())
vw = get_vocabulary_window()
vw.show_window()
pump(150)
check("F3 vocab count label", "条记录" in vw._count_label.text(), vw._count_label.text())
check("F4 vocab empty overlay exists", hasattr(vw, '_empty_overlay'))
hw.retranslate_ui()
vw.retranslate_ui()
pump(80)
check("F5 retranslate keeps count", "条记录" in vw._count_label.text())

# ── G. 单词卡片 / 划词工具栏入场 ──
from src.ui.word_popup import get_word_popup
wp = get_word_popup()
wp.move(200, 200)
wp.show()
pump(60)
wp._play_entrance()
pump(20)
op_mid = wp.windowOpacity()
pump(260)
check("G1 word popup entrance interpolates", op_mid < 0.95, f"mid={op_mid:.3f}")
check("G2 word popup final opacity 0.95", abs(wp.windowOpacity() - 0.95) < 0.01,
      f"{wp.windowOpacity():.3f}")
wp._loading_label.show()
# 多点采样：单点对比会因 320ms×3 周期与采样间隔别名而误报（负载抖动时相位重合）
seen = set()
for _ in range(12):
    pump(110)
    seen.add(wp._loading_label.text())
check("G3 loading dots animate", len(seen) >= 2 and all("查询中" in s for s in seen),
      f"seen={sorted(seen)}")
wp._loading_label.hide()
pump(40)
check("G4 loading timer stopped on hide", not wp._loading_timer.isActive())
check("G5 loading text reset", wp._loading_label.text() == "查询中…",
      wp._loading_label.text())
wp.hide()
pump(40)

from src.ui.selection_toolbar import get_selection_toolbar
tb = get_selection_toolbar()
tb._rebuild()          # 按钮行在每次弹出时重建
tb.show()
pump(60)
tb._play_entrance(300, 300)
pump(20)
tb_mid = tb.windowOpacity()
pump(220)
check("G6 toolbar entrance interpolates", tb_mid < 1.0, f"mid={tb_mid:.3f}")
check("G7 toolbar final opacity 1", abs(tb.windowOpacity() - 1.0) < 0.01)
check("G8 toolbar buttons animated",
      all(isinstance(b, AnimatedButton) for b in tb.findChildren(AnimatedButton))
      and len(tb.findChildren(AnimatedButton)) > 0)
tb._hide_now()
pump(40)

# ── H. 提醒：滑入 / 倒计时 / 悬停暂停 / 淡出 ──
from src.ui.reminder_popup import show_reminder_popup
show_reminder_popup("该喝水了")
pump(30)
from src.ui.reminder_popup import _reminder_popup_instance as rp
check("H1 reminder visible", rp.isVisible())
check("H2 countdown running", rp._cd_timer.isActive())
left0 = rp._cd_left_ms
pump(300)
left1 = rp._cd_left_ms
check("H3 countdown decreases", left1 < left0, f"{left0}->{left1}")
w0 = rp._progress_bar.width()
check("H4 progress bar has width", w0 > 0, str(w0))
rp.enterEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
pump(250)
left2 = rp._cd_left_ms
check("H5 hover pauses countdown", left2 == left1 and not rp._cd_timer.isActive(),
      f"{left1}->{left2}")
rp.leaveEvent(QEvent(QEvent.Type.Leave))
pump(250)
check("H6 leave resumes countdown", rp._cd_timer.isActive() and rp._cd_left_ms < left2)
rp._dismiss()
pump(300)
check("H7 dismiss hides reminder", not rp.isVisible())
check("H8 opacity restored after dismiss", abs(rp.windowOpacity() - 1.0) < 0.01)

# ── I. AI 对话：发送按钮 / 思考折叠 / 工具状态 / 气泡入场 ──
from src.ui.chat_window import ChatWindow
cw = ChatWindow()
cw.resize(900, 640)
cw.show()
pump(200)
check("I1 send btn AnimatedButton", isinstance(cw._send_btn, AnimatedButton))
# 注意：不要把测试控件放进 _message_layout —— 会话渲染会清空并 deleteLater
# 整个布局里的行，测试中途控件会被销毁。直接挂到窗口上（不入布局）。
block = cw._make_reasoning_block("第一行思考内容\n第二行\n第三行", False, 600)
block.setParent(cw)
block.resize(600, 240)
pump(120)
scroll = block.findChild(QScrollArea, "reasoningScroll")
btn = block.findChild(QPushButton, "reasoningToggle")
check("I2 reasoning block built", scroll is not None and btn is not None)
h_before = scroll.minimumHeight()
check("I3 默认折叠保留几行", h_before > 0
      and btn.text() in ("展开", "Expand"), f"{h_before} {btn.text()}")
cw._toggle_reasoning_collapse(scroll, btn)   # → 展开（封顶行数）
wait_for(lambda: scroll._grow_anim is None
         or scroll._grow_anim.state() != QTimeLine.State.Running, 3000)
check("I4 expand label", btn.text() in ("收起", "Collapse"), btn.text())
check("I5 expand >= collapsed", scroll.minimumHeight() >= h_before - 2,
      f"{scroll.minimumHeight()} (was {h_before})")
cw._toggle_reasoning_collapse(scroll, btn)   # → 折叠（保留几行，不清空）
wait_for(lambda: scroll.minimumHeight() == h_before
         or scroll._grow_anim is None
         or scroll._grow_anim.state() != QTimeLine.State.Running, 3000)
check("I5b collapse keeps few lines", scroll.minimumHeight() == h_before,
      str(scroll.minimumHeight()))
cw._fit_reasoning_scroll(scroll)   # 折叠期间自适应必须被跳过
check("I6 fit does not reopen", scroll.minimumHeight() == h_before)
check("I7 collapse label", btn.text() in ("展开", "Expand"), btn.text())
cw._show_tool_status("正在调用工具：search")
wait_for(lambda: getattr(cw, '_tool_chip', None) is not None
         and cw._tool_chip._alpha > 0.9, 3000)
chip = getattr(cw, '_tool_chip', None)
check("I8 tool chip shown", chip is not None and chip.isVisible())
check("I9 tool chip opaque", chip is not None and chip._alpha > 0.9)
cw._hide_tool_status()
pump(60)
check("I10 tool chip hidden", chip is not None and not chip.isVisible())
row, _ = cw._make_bubble('user', "入场动画测试", usable=600)
row.setParent(cw)
row.resize(600, 80)
pump(80)
samples = []
cw._animate_new_row(row)
end = time.perf_counter() + 0.25
while time.perf_counter() < end:
    app.processEvents()
    try:
        samples.append(row.maximumHeight())
    except RuntimeError:
        break
    time.sleep(0.004)
wait_for(lambda: row.maximumHeight() == 16777215, 3000)
check("I11 bubble entrance interpolates",
      any(h < 16777215 for h in samples), f"min={min(samples) if samples else None}")
check("I12 bubble unconstrained after entrance", row.maximumHeight() == 16777215,
      str(row.maximumHeight()))
cw.close()
pump(80)

# ── J. 本轮：图标按钮按压 / 历史选中样式 / 分层按钮入场+点击提帧 ──
from unittest import mock
from src.ui.animated_button import AnimatedButton as _AB
from src.ui.focus_rect import suppress_item_focus_rect, _NoItemFocusRectStyle
from src.utils.theme import contrast_text_on
import src.ui.translate_button as tb_mod
from src.ui.translate_button import (TranslateButton, ENTRANCE_MS,
                                     CLICK_ANIM_DURATION_MS)

w2 = get_translator_window()
for attr in ("_speak_input_btn", "_speak_output_btn",
             "_screenshot_btn", "_history_output_btn"):
    b = getattr(w2, attr)
    check("J1 %s is AnimatedButton" % attr, isinstance(b, _AB), type(b).__name__)
# 按压真的在缩放（mousePress 后 scale < 1）
from PyQt6.QtCore import Qt as _Qt
from PyQt6.QtGui import QMouseEvent as _QME
b = w2._history_output_btn
b.mousePressEvent(_QME(QEvent.Type.MouseButtonPress, QPointF(14, 14), QPointF(14, 14),
                       _Qt.MouseButton.LeftButton, _Qt.MouseButton.LeftButton,
                       _Qt.KeyboardModifier.NoModifier))
pump(40)
check("J2 press scales down", b._scale < 0.999, f"scale={b._scale:.3f}")
b.mouseReleaseEvent(_QME(QEvent.Type.MouseButtonRelease, QPointF(14, 14), QPointF(14, 14),
                         _Qt.MouseButton.LeftButton, _Qt.MouseButton.NoButton,
                         _Qt.KeyboardModifier.NoModifier))
wait_for(lambda: abs(b._scale - 1.0) < 0.001, 1500)
check("J3 release bounces back", abs(b._scale - 1.0) < 0.001, f"scale={b._scale:.3f}")

# 历史选中文字色随主题对比度自适应
for tname, expect in (("mint_light", "#1a1a1a"), ("warm_orange", "#1a1a1a"),
                      ("ocean_blue", "#ffffff"), ("rose_pink", "#ffffff")):
    check("J4 contrast %s" % tname,
          contrast_text_on(get_theme(tname)["accent_color"]) == expect,
          contrast_text_on(get_theme(tname)["accent_color"]))
hw2 = get_history_window()
qss = hw2._history_list.styleSheet()
check("J5 history selected uses contrast color",
      ("color: %s;" % contrast_text_on(get_theme()["accent_color"])) in qss)
check("J6 history outline none", "outline: none;" in qss)
check("J7 history focus-rect proxy installed",
      isinstance(hw2._history_list.style(), _NoItemFocusRectStyle)
      or type(hw2._history_list.style()).__name__ in ("QStyleSheetStyle", "QCommonStyle"))
# 代理确实吞掉 PE_FrameFocusRect：记录型子类验证
from PyQt6.QtWidgets import QStyle as _QS
_seen = []
class _Rec(_NoItemFocusRectStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        _seen.append(element)
        super().drawPrimitive(element, option, painter, widget)
_lw = QListWidget()
_st = _Rec(); _st.setParent(_lw); _lw.setStyle(_st)
from PyQt6.QtGui import QPixmap as _PM, QPainter as _PP
from PyQt6.QtWidgets import QStyleOptionViewItem as _SOVI
_pm = _PM(60, 30); _pm.fill(_Qt.GlobalColor.white)
_p = _PP(_pm)
_opt = _SOVI()
_st.drawPrimitive(_QS.PrimitiveElement.PE_FrameFocusRect, _opt, _p, _lw)
_p.end()
_img = _pm.toImage()
_dark = sum(1 for y in range(_img.height()) for x in range(_img.width())
            if (lambda c: c.red() < 120 and c.green() < 120 and c.blue() < 120)(_img.pixelColor(x, y)))
check("J8 proxy draws nothing for focus rect", _dark == 0, f"dark={_dark}")
_lw.close()

# 分层翻译按钮：入场 / 点击 走全局时钟，帧率与 alpha 轨迹
tb = TranslateButton()
tb._pos_x, tb._pos_y = 300, 300
ent = []
tb._composite = lambda a, x, y: ent.append((a, x, y))
tb._play_entrance()
pump(ENTRANCE_MS + 120)
check("J9 entrance frame count >=12 (120fps)", len(ent) >= 12, f"frames={len(ent)}")
check("J10 entrance alpha ramps 0.35->1",
      ent and ent[0][0] <= 255 * 0.4 and ent[-1][0] == 255,
      f"first={ent[0][0] if ent else None} last={ent[-1][0] if ent else None}")
check("J11 entrance rises then settles",
      ent and ent[0][2] > ent[-1][2], f"y0={ent[0][2]} y1={ent[-1][2]}")
check("J12 entrance driver cleared", tb._entrance_driver is None)
# 已显示时重定位不重放入场
tb._visible = True
ent.clear()
with mock.patch.object(tb_mod._user32, "ShowWindow"), \
     mock.patch.object(tb_mod._user32, "SetWindowPos"):
    tb._native_show(500, 500)
check("J13 reposition skips entrance", tb._entrance_driver is None and len(ent) == 1,
      f"frames={len(ent)}")
# 点击动画帧率
clk = []
tb._composite = lambda a, x, y: clk.append((a, x, y))
tb._visible = True
_start_y = tb._pos_y
tb._start_click_animation()
pump(CLICK_ANIM_DURATION_MS + 150)
check("J14 click frame count >=35 (120fps)", len(clk) >= 35, f"frames={len(clk)}")
check("J15 click fades to 0 then hides",
      clk and clk[-1][0] == 0 and not tb.isVisible(),
      f"last_alpha={clk[-1][0] if clk else None} visible={tb.isVisible()}")
_bounce = int(round(10 * tb._scale))
check("J16 click bounce peaks mid-way",
      min(c[2] for c in clk) == _start_y - _bounce
      and max(c[2] for c in clk) == _start_y,
      f"ymin={min(c[2] for c in clk)} start={_start_y} bounce={_bounce}")
tb.hide()
pump(120)
check("J17 no resolution leak after button anims",
      timer_resolution_held() == 0, f"held={timer_resolution_held()}")

# ── K. 选中+悬停叠加：hover 不得覆盖 selected 底色（白字糊灰底的根因）──
from PyQt6.QtTest import QTest
_kl = QListWidget()
_kl.setStyleSheet(hw2._history_list.styleSheet())
for _i in range(3):
    _kl.addItem(QListWidgetItem(f'[10:0{_i}] history record text {_i}'))
_kl.resize(300, 150)
_kl.show()
_kl.setCurrentRow(1)
app.processEvents()
_kr = _kl.visualItemRect(_kl.item(1))
QTest.mouseMove(_kl.viewport(), _kr.center())
pump(80)
_kimg = _kl.grab().toImage()
_koff = _kl.viewport().mapTo(_kl, QPoint(0, 0))
_kbg = _kimg.pixelColor(_koff.x() + _kr.x() + 4,
                        _koff.y() + _kr.y() + _kr.height() // 2).name().lower()
check("K1 hovered+selected keeps accent bg", _kbg == get_theme()["accent_color"].lower(),
      f"bg={_kbg}")
# 悬停未选中行仍是 hover 灰底
QTest.mouseMove(_kl.viewport(), _kl.visualItemRect(_kl.item(0)).center())
pump(80)
_kimg2 = _kl.grab().toImage()
_kr0 = _kl.visualItemRect(_kl.item(0))
_kbg0 = _kimg2.pixelColor(_koff.x() + _kr0.x() + 4,
                          _koff.y() + _kr0.y() + _kr0.height() // 2).name().lower()
check("K2 hovered unselected uses hover bg",
      _kbg0 == get_theme()["list_item_hover"].lower(), f"bg={_kbg0}")
_kl.close()

# ── L. 原文/译文盒圆角（自绘圆角盒，无裁剪遮罩）──
# 注意：render/grab 默认带 DrawWindowBackground 会先方形铺满 palette Window，
# 造成「方角」假象；这里只带 DrawChildren，未绘制区保留品红底以判定圆角。
from PyQt6.QtGui import QImage as _QI, QPainter as _QP, QColor as _QC
from PyQt6.QtWidgets import QWidget as _QWidget
from src.ui.rounded_box import RoundedBoxFrame as _RBF


def _render_nowidgetbg(widget):
    im = _QI(widget.width(), widget.height(), _QI.Format.Format_ARGB32)
    im.fill(_Qt.GlobalColor.magenta)
    pp = _QP(im)
    widget.render(pp, flags=_QWidget.RenderFlag.DrawChildren)
    pp.end()
    return im


_lc = w2._input_container
check("L1 container is RoundedBoxFrame", isinstance(_lc, _RBF))
w2.resize(520, 640)
w2.show()
pump(120)
_li = _render_nowidgetbg(_lc)
_lw, _lh = _li.width(), _li.height()
check("L2 corner unpainted (rounded)",
      _li.pixelColor(0, 0).name().lower() == "#ff00ff",
      _li.pixelColor(0, 0).name())
_p22 = _li.pixelColor(2, 2)
check("L3 text edit transparent over corner",
      _p22.green() < _p22.red() and _p22.green() < _p22.blue(),
      _p22.name())
w2.activateWindow()
pump(60)
w2._input_text.setFocus()
pump(80)
_li2 = _render_nowidgetbg(_lc)
check("L4 focus border = theme focus_ring",
      _li2.pixelColor(_lw // 2, 1).name().lower() == focus_ring_color(get_theme()).lower(),
      _li2.pixelColor(_lw // 2, 1).name())
w2._input_text.setPlainText("line\n" * 200)
pump(60)
w2._refresh_edit_scrollbar_visuals(force=True)
pump(300)
_lsb = w2._input_text.verticalScrollBar()
_lorg = _lsb.mapTo(_lc, QPoint(0, 0))
# 等滚动条淡入动画真正跑完再采样：高负载下固定 pump(300) 可能采到半透明轨道
# （track 呈底色白），造成 L5 偶发 FAIL；这里按绘制像素 settle，超时仍判失败。
_trk_y = _lorg.y() + _lsb.height() - w2._EDIT_BOX_RADIUS - 3
_end = time.perf_counter() + 3.0
while time.perf_counter() < _end:
    _li3 = _render_nowidgetbg(_lc)
    if _li3.pixelColor(_lorg.x() + 4, _trk_y).name().lower() == get_theme()["scrollbar_bg"].lower():
        break
    pump(40)
# margin 只影响滚动条内部绘制、不改 geometry，故按绘制像素判定内缩
_li3 = _render_nowidgetbg(_lc)
_gap = _li3.pixelColor(_lorg.x() + 4, _lorg.y() + 2)
_track = _li3.pixelColor(_lorg.x() + 4,
                         _lorg.y() + _lsb.height() - w2._EDIT_BOX_RADIUS - 3)
check("L5 scrollbar track inset below radius",
      _gap.name().lower() != get_theme()["scrollbar_bg"].lower()
      and _track.name().lower() == get_theme()["scrollbar_bg"].lower(),
      f"gap={_gap.name()} track={_track.name()}")
_li3 = _render_nowidgetbg(_lc)
check("L6 no scrollbar poke at top-right corner",
      _li3.pixelColor(_lw - 3, 2).name().lower() != get_theme()["scrollbar_bg"].lower(),
      _li3.pixelColor(_lw - 3, 2).name())
w2._input_text.clear()
w2._refresh_edit_scrollbar_visuals(force=True)
pump(200)
# L7：焦点描边恒 1 物理像素、直线边无抗锯齿杂散列（毛刺回归）
# 整盒内缩 1 物理像素（规避裁剪吃描边），故描边在 device 1..2 / w-2..w-1
_lg = _lc.grab().toImage()
_lgw, _lgh = _lg.width(), _lg.height()
_acc = focus_ring_color(get_theme()).lower()
_bgs = get_theme()["bg_secondary"].lower()
check("L7 focus border exactly 1 device px, no fringe",
      _lg.pixelColor(1, _lgh // 2).name().lower() == _acc
      and _lg.pixelColor(2, _lgh // 2).name().lower() == _bgs
      and _lg.pixelColor(_lgw // 2, 1).name().lower() == _acc
      and _lg.pixelColor(_lgw // 2, 2).name().lower() == _bgs
      and _lg.pixelColor(_lgw - 2, _lgh // 2).name().lower() == _acc
      and _lg.pixelColor(_lgw - 3, _lgh // 2).name().lower() == _bgs
      and _lg.pixelColor(_lgw // 2, _lgh - 2).name().lower() == _acc
      and _lg.pixelColor(_lgw // 2, _lgh - 3).name().lower() == _bgs)

# ── L8. 焦点色自定义功能已下线（固定跟随强调色）──
from src.config import get_config as _gc
_defs = _gc()._get_default_config()
check("L8 focus-customization removed",
      'focus_ring' not in _defs['theme'] and 'focus_ring' not in get_theme())

# ── L9. 首跑语言选择：默认未完成 / 已完成跳过 / 选择写语言+标记 ──
from ui.first_run_language import run_first_run_language_check, FirstRunLanguageDialog


class _StubCfg:
    def __init__(self, done):
        self.d = {'ui.first_run_done': done, 'ui.language': 'system'}
        self.saved = 0

    def get(self, k, default=None):
        return self.d.get(k, default)

    def set(self, k, v):
        self.d[k] = v

    def save(self):
        self.saved += 1


class _StubDlg:
    choice = 'en'

    def exec(self):
        return 1


check("L9a first-run flag defaults False", _defs['ui'].get('first_run_done') is False)
_c_done = _StubCfg(True)
check("L9b done -> no dialog", run_first_run_language_check(_c_done, _StubDlg) is None
      and _c_done.saved == 0)
_c_new = _StubCfg(False)
_lang_before = _gc().get('ui.language', 'system')
_picked = run_first_run_language_check(_c_new, _StubDlg)
check("L9c first-run pick applies language + marks done",
      _picked == 'en' and _c_new.d['ui.first_run_done'] is True and _c_new.saved == 1
      and _gc().get('ui.language') == 'en')
from src.utils.i18n import init_i18n as _init_i18n
_gc().set('ui.language', _lang_before)
_gc().save()
_init_i18n()  # 只重置生效语言，不发信号（避免 offscreen 退出期重译崩溃）

# ── L10. 真实首跑小窗：双按钮、点选回传 ──
_d = FirstRunLanguageDialog()
_btns = _d.findChildren(QPushButton)
check("L10a first-run dialog has zh/en buttons", len(_btns) == 2)
_btns[1].click()
check("L10b button click returns choice", _d.choice == 'en')
_d.close()
_d.deleteLater()
pump(50)

# ── 汇总 ──
pump(200)
check("Z1 no timer-resolution leak after all animations",
      timer_resolution_held() == 0, f"held={timer_resolution_held()}")
# ── M. 21 项补漏锁：6 助手气泡几何入场 / 19 色块 ring+✓ / 20 选中左条 / 21 标题栏统一 ──
cw2 = ChatWindow()
cw2.resize(900, 640)
cw2.show()
pump(60)
cw2._render_messages(streaming_extra='hello')
_row = cw2._stream_row
check("M1 assistant stream row geometry entrance",
      _row is not None and _row.maximumHeight() < 16777215,
      f"maxH={_row.maximumHeight() if _row else None}")
pump(260)
check("M1b entrance releases height cap",
      _row is not None and _row.maximumHeight() == 16777215
      and getattr(cw2, '_had_stream_row', False) is True)
cw2._render_messages(streaming_extra='hello world')
check("M1c re-render does not re-grow",
      cw2._stream_row is not None and cw2._stream_row.maximumHeight() == 16777215)

from PyQt6.QtWidgets import QListWidget, QStyleOptionViewItem, QStyle
from PyQt6.QtGui import QPixmap, QPainter, QColor
from PyQt6.QtCore import QRect, Qt
from src.ui.list_anim import MetaRowDelegate, TwoLineRowDelegate
from src.utils.theme import get_theme, contrast_text_on
_lw = QListWidget()
_lw.addItem("[12:00] hello")
_lw.addItem("world")
_lw.resize(240, 120)
_lw.show()
pump(30)
for _dlg_cls, _name in ((MetaRowDelegate, "M2 meta"), (TwoLineRowDelegate, "M2b two-line")):
    _d = _dlg_cls(_lw)
    _pm = QPixmap(240, 40)
    _pm.fill(Qt.GlobalColor.white)
    _p = QPainter(_pm)
    _opt = QStyleOptionViewItem()
    _opt.rect = QRect(0, 0, 240, 40)
    _opt.state = _opt.state | QStyle.StateFlag.State_Selected
    _opt.widget = _lw
    _d.paint(_p, _opt, _lw.model().index(0, 0))
    _p.end()
    _want = QColor(contrast_text_on(get_theme()['accent_color']))
    _got = _pm.toImage().pixelColor(1, 20)
    check(f"{_name} selected left accent bar",
          abs(_got.red() - _want.red()) <= 2 and abs(_got.green() - _want.green()) <= 2
          and abs(_got.blue() - _want.blue()) <= 2, f"got={_got.name()} want={_want.name()}")

from src.main import SettingsDialog
sd = SettingsDialog()
sd.resize(720, 640)
sd.show()
pump(120)
check("M3 accent swatch ring + check icon",
      not sd._accent_color_btn.icon().isNull()
      and "2px solid" in sd._accent_color_btn.styleSheet())
check("M5 appearance has no theme swatch row (user removed)",
      not hasattr(sd, '_swatch_row') and not hasattr(sd, '_swatches')
      and not hasattr(sd, '_sync_swatches'))

# N1 功能按钮 crossfade 每帧须外扩重绘父容器（125% DPI 边缘列残影防护，
# 与 11-23 焦点蓝线同源；用户实机报「翻译按钮左边蓝线」回归）
_fb = w._translate_btn
_pw = _fb.parentWidget()
_orig_update = _pw.update
_seen = []
_pw.update = lambda *a: (_seen.append(a[0] if a else None), _orig_update(*a))
w._crossfade_function_btn(_fb, True, get_theme())
pump(250)
_pw.update = _orig_update
_want = _fb.geometry().adjusted(-2, -2, 2, 2)
check("N1 fn-btn recolor repaints parent +2px each frame (edge trail guard)",
      any(r is not None and r == _want for r in _seen), f'seen={len(_seen)}')

# N2 API 页两个共用配置勾选也走勾选 crossfade（此前专用 handler 瞬时 setIcon 漏动画）
for _cb in (sd._vision_shared_check, sd._chat_shared_api_check):
    _cb.setChecked(not _cb.isChecked())
    _drv = getattr(_cb, '_icon_xfade_driver', None)
    check("N2 API-page check crossfade: %s" % _cb.text(),
          _drv is not None and _drv.is_running())
    pump(220)

# N3 流式增长阶段：每次高度调整后末行必须可见（活 document 度量含行距/实际字体；
# 合成 doc 漏行距+字体单位失配会偏矮 1~2 行 → 末行被裁且滚动条透明不跟随）
_saved_bounds = w._get_current_screen_bounds
_saved_bounds2 = w._get_screen_bounds
_saved_size = w.size()
w._get_current_screen_bounds = lambda: (0, 0, 1920, 1080)
w._get_screen_bounds = lambda: (0, 0, 1920, 1080)
w.resize(760, 400)
pump(50)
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
_txt = '流式跟随回归测试文本，足够字数触发窗口增长。' * 20
_bad = 0
for _i in range(0, len(_txt), 3):
    w._char_queue.extend(_txt[_i:_i+3])
    w._flush_char()
    if (_i // 3) % 5 == 0:
        w._do_height_adjust()
        pump(5)
        _c3 = w._output_text.textCursor()
        _c3.movePosition(_c3.MoveOperation.End)
        _r = w._output_text.cursorRect(_c3)
        if _r.bottom() > w._output_text.viewport().height():
            _bad += 1
check("N3 streaming growth keeps last line visible after adjust",
      _bad == 0, f'bad={_bad}')
w._is_streaming = False
w._char_queue.clear()
w._char_timer.stop()
w._show_output_scrollbar()
w._unlock_input_height()
w._get_current_screen_bounds = _saved_bounds
w._get_screen_bounds = _saved_bounds2
w.resize(_saved_size)
pump(80)

# N4 回退按钮补回：worker 运行期渲染被门控剥掉历史行按钮，流式结束须全行补回
# （实机报「仅最新消息有回退按钮，点一次回退后其他才出现」）
import types as _types
from PyQt6.QtWidgets import QLabel as _QL
from src.ui.chat_window import _BubbleRow as _BR
_saved_sid = cw._current_session_id
_saved_get = cw._store.get_session
cw._current_session_id = 'n4'
cw._store.get_session = lambda sid: {'messages': [
    {'role': 'user', 'content': 'q1'}, {'role': 'assistant', 'content': 'a1'},
    {'role': 'user', 'content': 'q2'}, {'role': 'assistant', 'content': 'a2'}]}
cw._worker = _types.SimpleNamespace(isRunning=lambda: True)
cw._render_messages()
_rows_all = [w for w in (cw._message_layout.itemAt(i).widget()
             for i in range(cw._message_layout.count())) if isinstance(w, _BR)]
# 等待指示气泡（worker 运行且无 chunk）是额外的流式行，不参与回退按钮口径
_rows = [r for r in _rows_all if r is not cw._stream_row]
check("N4a streaming render strips rewind buttons",
      len(_rows) == 4 and all(r._hover_btn is None for r in _rows)
      and cw._stream_row is not None,
      f'rows={len(_rows)} stream={cw._stream_row is not None}')
cw._worker = None
cw._backfill_rewind_buttons()
check("N4b backfill restores every row",
      all(r._hover_btn is not None for r in _rows))
_lbl = _rows[0].findChild(_QL, 'bubbleUser')
check("N4c backfill installs context menu",
      _lbl is not None and _lbl.contextMenuPolicy()
      == Qt.ContextMenuPolicy.CustomContextMenu)
cw._store.get_session = _saved_get
cw._current_session_id = _saved_sid
cw._render_messages()
pump(50)

# N5 单行 delegate 须折行：多行译文/原文溢出行高被拦腰截断（实机报收藏列表残行）
from PyQt6.QtGui import QImage as _QI, QPainter as _QP, QFontMetrics as _QFM
from PyQt6.QtWidgets import QListWidget as _QLW
from src.ui.list_anim import TwoLineRowDelegate as _TL, _one_line
_lw = _QLW()
_lw.addItem('waste')
_lw.item(0).setData(Qt.ItemDataRole.UserRole, 'waste')
_lw.setItemDelegate(_TL(_lw, secondary=lambda k: '[美] /weɪst/\n[n.] 废物；垃圾；浪费'))
_lw.resize(240, 120)
_lw.show()
pump(50)
_seen_txt = []
_orig_elide = _QFM.elidedText
def _spy(fm_self, text, mode, width, *a):
    _seen_txt.append(text)
    return _orig_elide(fm_self, text, mode, width, *a)
_QFM.elidedText = _spy
_img = _QI(_lw.viewport().size(), _QI.Format.Format_ARGB32)
_img.fill(0)
_p = _QP(_img)
_lw.viewport().render(_p)
_p.end()
# 恢复用转发 lambda：直接赋回捕获的 sip 描述符会失去实例自动绑定（unbound
# TypeError），del 又会连原方法一起删；lambda 显式收 self 再转调原方法最稳
_QFM.elidedText = lambda fm_self, text, mode, width, *a: _orig_elide(
    fm_self, text, mode, width, *a)
check("N5 delegate elides single-line only",
      bool(_seen_txt) and all('\n' not in s for s in _seen_txt),
      f'n={len(_seen_txt)}')
check("N5b _one_line folds newlines", _one_line('a\nb  c') == 'a b c')
_lw.close()
_lw.deleteLater()

# N6 按钮宽度恒定：呼吸点循环/起止换文案/重复周期都不跳宽（实机报生成短文抖宽）
from src.ui.busy import start_busy_dots as _sbd, reserve_width as _rw
from PyQt6.QtWidgets import QPushButton as _QPB
_b = _QPB('生成短文')
_b.show()
pump(40)
_w0 = _b.width()
_stop = _sbd(_b, '生成中')
pump(40)
_ws = [_b.width()]
for _ in range(4):
    pump(340)
    _ws.append(_b.width())
_stop()
pump(40)
_ws.append(_b.width())
check("N6 busy dots width constant", len(set(_ws)) == 1 and _ws[0] >= _w0,
      f'ws={_ws} w0={_w0}')
_stop2 = _sbd(_b, '生成中')
pump(340)
_w2 = _b.width()
_stop2()
pump(40)
check("N6b repeat cycle no growth", _b.width() == _ws[0] and _w2 == _ws[0],
      f'w2={_w2} after={_b.width()}')
_b.close()
_b.deleteLater()
_rw_conn = getattr(cw, '_mcp_connecting', False)
cw._mcp_connecting = True
cw._update_mcp_btn_text()
pump(30)
_wm1 = cw._mcp_btn.width()
cw._mcp_connecting = False
cw._update_mcp_btn_text()
pump(30)
_wm2 = cw._mcp_btn.width()
cw._mcp_connecting = _rw_conn
cw._update_mcp_btn_text()
check("N6c mcp label swap width constant", _wm1 == _wm2, f'{_wm1} vs {_wm2}')

# N7 流式末行可见 + 不抖动：增长期（滚动条透明）不滚动跟随（避免与长高
# 互相打架致文字上下跳）；到顶/固定高度（滚动条可见）才跟随；结束瞬间到
# 上限时 _final_height_adjust 必须补滚到底（+16ms adjust 被跳过）
def _tail_visible(edit):
    c = edit.textCursor()
    c.movePosition(c.MoveOperation.End)
    return edit.cursorRect(c).bottom() <= edit.viewport().height()

_sb7 = w._get_current_screen_bounds
_sb7b = w._get_screen_bounds
_sz7 = w.size()
w._get_current_screen_bounds = lambda: (0, 0, 1920, 1080)
w._get_screen_bounds = lambda: (0, 0, 1920, 1080)
w.resize(760, 300)
pump(50)
# 7a 固定高度（不增长）+ 滚动条可见：溢出时跟随到底
w._fixed_height_mode = True
w._is_streaming = True
w._scrollbar_hidden = False
w._user_resized_during_streaming = False
w._char_queue.clear()
w._char_timer.stop()
w._pending_finish_callback = None
w._streaming_text = ""
w._output_text.clear()
_txt7 = '末行跟随回归文本，字数足够溢出视口。' * 80
_bad7 = 0
for _i in range(0, len(_txt7), 3):
    w._char_queue.extend(_txt7[_i:_i + 3])
    w._flush_char()
    if not _tail_visible(w._output_text):
        _bad7 += 1
check("N7a capped/fixed overflow follows to bottom", _bad7 == 0,
      f'bad={_bad7}')
# 7c 增长期（透明滚动条）不滚动：滚动值恒 0 → 文字不上下跳（抖动回归锁）
w._fixed_height_mode = False
w._scrollbar_hidden = True
w._output_text.clear()
w._output_text.verticalScrollBar().setValue(0)
_jit = 0
for _i in range(0, len(_txt7), 3):
    w._char_queue.extend(_txt7[_i:_i + 3])
    w._flush_char()
    if w._output_text.verticalScrollBar().value() != 0:
        _jit += 1
check("N7c growth hidden-scrollbar no scroll (no jitter)", _jit == 0,
      f'jit={_jit}')
# N8 可见光标跟随：副本 insertText 不移动控件光标，须 setTextCursor 写回，
# 否则流式蓝 caret 停在起点（实机报「光标一直在第一个没动」）
_cur8 = w._output_text.textCursor()
check("N8 visible caret trails stream end",
      _cur8.position() == w._output_text.document().characterCount() - 1,
      f'pos={_cur8.position()} end={w._output_text.document().characterCount() - 1}')
# 7b 结束瞬间到上限：先真实增长到顶（到顶会显滚动条并贴底），再结束补滚
w._fixed_height_mode = False
w._is_streaming = True
w._scrollbar_hidden = True
for _ in range(8):
    w._do_height_adjust()
    pump(10)
w._is_streaming = False
w._char_queue.clear()
w._char_timer.stop()
w._final_height_adjust()
pump(30)
_bar7 = w._output_text.verticalScrollBar()
check("N7b finish scrolls to bottom when capped",
      _bar7.value() == _bar7.maximum() and _tail_visible(w._output_text),
      f'val={_bar7.value()} max={_bar7.maximum()}')
w._scrollbar_hidden = False
w._fixed_height_mode = False
w._output_text.clear()
w._get_current_screen_bounds = _sb7
w._get_screen_bounds = _sb7b
w.resize(_sz7)
pump(80)

# N9 流式光标已移除：自定义呼吸竖条删除；系统光标流式期间宽 0、结束恢复 1
check("N9a custom stream caret removed",
      not hasattr(w, '_sync_stream_caret')
      and getattr(w, '_stream_caret', None) is None)
w.show_streaming_start('原文')
check("N9b native caret hidden during stream",
      w._output_text.cursorWidth() == 0, f'w={w._output_text.cursorWidth()}')
w.finish_streaming()
check("N9c native caret restored after stream",
      w._output_text.cursorWidth() == 1, f'w={w._output_text.cursorWidth()}')
w._reset_window_height()
pump(50)

# N10 流式自动跟随不再触发强制全量重绘（增长期文字闪烁源）
_repaint_calls = []
_orig_repaint = w._force_edit_viewport_repaint
w._force_edit_viewport_repaint = lambda: _repaint_calls.append(1)
w._fixed_height_mode = True
w._is_streaming = True
w._scrollbar_hidden = True
w._char_queue.clear()
w._char_timer.stop()
w._output_text.clear()
for _i in range(0, 200, 3):
    w._char_queue.extend('闪' * 3)
    w._flush_char()
check("N10 no forced repaint storm during stream", len(_repaint_calls) == 0,
      f'calls={len(_repaint_calls)}')
w._force_edit_viewport_repaint = _orig_repaint
w._is_streaming = False
w._scrollbar_hidden = False
w._fixed_height_mode = False
w._output_text.clear()
w._reset_window_height()
pump(50)

# N11 丝滑档：250Hz 帧节拍 + 分数累加器（每帧<=2字、速率~300字/秒），手动路径仍3字
check("N11a char tick 4ms (250Hz)", w._char_timer.interval() == 4,
      str(w._char_timer.interval()))
w._fixed_height_mode = True
w._is_streaming = True
w._scrollbar_hidden = True
w._char_queue.clear()
w._output_text.clear()
w._char_acc = 0.0
w._char_timer.start()
_deltas = []
_prev = 0
for _i in range(250):
    w._char_queue.extend('丝' * 4)
    # 实现按真实经过时间累加（WM_TIMER 粒度补偿）：瞬时连调 dt≈0 会一字不发。
    # 这里把上次发射时刻回拨 4ms，模拟 250Hz 节拍驱动时钟，锁意图不变。
    w._char_last_t = time.monotonic() - 0.004
    w._flush_char()
    _cur = len(w._output_text.toPlainText())
    _deltas.append(_cur - _prev)
    _prev = _cur
w._char_timer.stop()
check("N11b per-frame granularity <=2", max(_deltas) <= 2, f'max={max(_deltas)}')
check("N11c rate ~300 chars/s", abs(_prev - 300) <= 6, f'total={_prev}')
w._char_queue.clear()
w._char_queue.extend('手' * 3)
w._flush_char()
check("N11d manual path drains 3", len(w._output_text.toPlainText()) == _prev + 3,
      str(len(w._output_text.toPlainText())))
_tw_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'src', 'ui', 'translator_window.py'), encoding='utf-8').read()
check("N11e height cadence 8ms", '_height_adjust_timer.start(8)' in _tw_src)
w._is_streaming = False
w._scrollbar_hidden = False
w._fixed_height_mode = False
w._char_queue.clear()
w._output_text.clear()
w._reset_window_height()
pump(50)

# N12 点 AI 按钮后翻译窗自关、对话窗接管
from src.ui.chat_window import get_chat_window
w.show()
pump(60)
w._on_ai_clicked()
pump(120)
_cw12 = get_chat_window()
check("N12a 翻译窗已隐藏", not w.isVisible())
check("N12b 对话窗可见", _cw12.isVisible())
_cw12.close()
pump(60)

# N13 双击标题栏最大化/还原（原生 caption 拖拽模态循环吞双击的修复）
import src.ui.win_snap as _ws13
from PyQt6.QtCore import QEvent as _QE13, QPointF as _QPF13
from PyQt6.QtGui import QMouseEvent as _QME13
_orig_cap13 = _ws13.start_caption_drag
_ws13.start_caption_drag = lambda w: False  # offscreen 不走原生模态拖拽


def _press13(win, x, y):
    for _typ, _btns in ((_QE13.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                        (_QE13.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(win, _QME13(
            _typ, _QPF13(x, y), _QPF13(x, y),
            Qt.MouseButton.LeftButton, _btns, Qt.KeyboardModifier.NoModifier))
    pump(20)


w.show()
pump(60)
_tb13 = w._title_bar.geometry()
_tx13, _ty13 = _tb13.x() + 60, _tb13.y() + _tb13.height() // 2
_press13(w, _tx13, _ty13)
_press13(w, _tx13, _ty13)
check("N13a 翻译窗双击最大化", w._is_maximized)
_press13(w, _tx13, _ty13)
_press13(w, _tx13, _ty13)
check("N13b 翻译窗双击还原", not w._is_maximized)
_cw13 = get_chat_window()
_cw13.show()
pump(60)
_cb13 = _cw13._title_bar.geometry()
_cx13, _cy13 = _cb13.x() + 60, _cb13.y() + _cb13.height() // 2
_press13(_cw13, _cx13, _cy13)
_press13(_cw13, _cx13, _cy13)
check("N13c 对话窗双击最大化", _cw13._is_maximized)
_press13(_cw13, _cx13, _cy13)
_press13(_cw13, _cx13, _cy13)
check("N13d 对话窗双击还原", not _cw13._is_maximized)
_ws13.start_caption_drag = _orig_cap13
_cw13.close()
pump(60)

failed = [n for n, ok in RESULTS if not ok]
print("\n==== %d/%d PASS ====" % (len(RESULTS) - len(failed), len(RESULTS)))
if failed:
    print("FAILED: " + ", ".join(failed))
    print("ALL_PASS" if False else "HAS_FAILURE")
else:
    print("ALL_PASS")
sys.stdout.flush()
os._exit(1 if failed else 0)  # 跳过 offscreen 退出期 Qt teardown 偶发 AV