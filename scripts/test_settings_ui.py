# -*- coding: utf-8 -*-
"""设置窗口分类 tab 合并回归：结构 / 居中 / 帧率 / 指示条残影 / 切页冒烟。

运行：.venv\\Scripts\\python.exe scripts\\test_settings_ui.py
（offscreen 平台，无需真实显示器；像素校验只比颜色不依赖字体。）
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

from PyQt6.QtWidgets import QApplication, QGroupBox, QLineEdit
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor

app = QApplication([])

from main import SettingsDialog
from utils.theme import get_theme

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


def settle_bar(bar, timeout_ms=2500):
    """等指示条动画真正跑完再采样，避免固定 pump 在繁忙事件循环下采到中间帧。"""
    end = time.perf_counter() + timeout_ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        drv = getattr(bar, "_driver", None)
        if drv is None or not drv.is_running():
            break
        time.sleep(0.004)
    pump(60)


dlg = SettingsDialog()
dlg.resize(720, 640)
dlg.show()
pump(120)

bar = dlg._tab_bar
stack = dlg._pages_stack
theme = get_theme()
bg_rgb = QColor(theme['bg_color']).rgb() & 0xFFFFFF
accent_rgb = QColor(theme['accent_color']).rgb() & 0xFFFFFF

# ── A. 结构 ──
check("A1 six tabs", bar.count() == 6, str(bar.count()))
check("A2 six pages", stack.count() == 6, str(stack.count()))
groups = sum(len(p.findChildren(QGroupBox)) for p in dlg._category_pages)
check("A3 fourteen group boxes reparented", groups == 14, str(groups))
check("A4 stack objectName", stack.objectName() == "settingsPagesStack")

# ── B. 居中（默认宽 + 最小宽 + 英文长标签）──
def gaps():
    first, last = bar._buttons[0], bar._buttons[-1]
    return first.x(), bar.width() - (last.x() + last.width())


def centering_ok(tag):
    l, r = gaps()
    check(tag, abs(l - r) <= 2, f"left={l} right={r}")


centering_ok("B1 centered @720")
dlg.resize(480, 640)
pump(60)
centering_ok("B2 centered @480 (min width)")
bar.set_tab_texts(['API', 'Appearance', 'Hotkeys', 'Selection', 'Features', 'General'])
pump(60)
centering_ok("B3 centered EN labels @480")
bar.set_tab_texts(['API', '外观', '快捷键', '划词', '功能', '通用'])
dlg.resize(720, 640)
pump(60)

# ── C. 帧率：指示条滑动真实帧率（用户要求硬下限 120fps）──
# 旧测法数「不同 x 坐标」且把启动延迟算进分母，会低估帧率；
# 改为数 driver.ticked 的时间戳，只取首帧→末帧区间，切页往返 3 次取中位数。
import statistics
_fps_runs = []
_target = [3]
for _ in range(3):
    _ts = []
    _target[0] = 1 if _target[0] == 3 else 3
    bar._driver.ticked.connect(lambda: _ts.append(time.perf_counter()))
    bar.set_current(_target[0])
    pump(320)
    try:
        bar._driver.ticked.disconnect()
    except TypeError:
        pass
    if len(_ts) >= 2:
        _span = _ts[-1] - _ts[0]
        _fps_runs.append((len(_ts) - 1) / _span if _span > 0 else 0.0)
    else:
        _fps_runs.append(0.0)
fps = statistics.median(_fps_runs)
check("C1 indicator fps >= 120", fps >= 120,
      f"{fps:.0f} fps median, runs={[round(v) for v in _fps_runs]}")
pump(300)
# D 段假定当前停在 tab 3：往返测帧后显式复位，避免前置条件被破坏
bar.set_current(3)
settle_bar(bar)

# ── D. 指示条残影（用户报告：滚动后留蓝条）──
def sample_at(tab_index):
    """tab 按钮正下方、指示条行中心像素（对话框坐标）。"""
    btn = bar._buttons[tab_index]
    pt = bar.mapTo(dlg, QPoint(btn.x() + btn.width() // 2, bar.height() - 2))
    return dlg.grab().toImage().pixel(pt.x(), pt.y()) & 0xFFFFFF


check("D1 settled: old position erased to bg",
      sample_at(0) == bg_rgb, f"got {sample_at(0):06X} want {bg_rgb:06X}")
check("D2 settled: active indicator accent",
      sample_at(3) == accent_rgb, f"got {sample_at(3):06X}")

bar.set_current(0)
pump(90)
mid = sample_at(3)
check("D3 mid-animation: passed position no trail",
      mid != accent_rgb, f"got {mid:06X}")
pump(400)

page = dlg._category_pages[0]
sb = page.verticalScrollBar()
check("D4 page scrollable", sb.maximum() > 0, f"max={sb.maximum()}")
sb.setValue(min(150, sb.maximum()))
pump(100)
check("D5 after scroll: no indicator trail",
      sample_at(3) == bg_rgb, f"got {sample_at(3):06X}")
check("D6 after scroll: active indicator intact",
      sample_at(0) == accent_rgb, f"got {sample_at(0):06X}")
sb.setValue(0)
pump(60)

# ── E. 逐页切换冒烟：索引 / 效果摘除 / 位置复位 ──
for i in range(6):
    bar.set_current(i)
    pump(350)
    ok = (stack.currentIndex() == i
          and stack._fade_target(stack.widget(i)).graphicsEffect() is None
          and stack.widget(i).pos() == QPoint(0, 0))
    check(f"E{i} switch to page {i} clean", ok)

# ── F. 快速连点中断：不留半透明 / 错位页 ──
bar.set_current(5)
pump(40)
bar.set_current(2)
pump(40)
bar.set_current(4)
pump(400)
clean = all(stack._fade_target(stack.widget(i)).graphicsEffect() is None
            and stack.widget(i).pos() == QPoint(0, 0) for i in range(6))
check("F1 rapid switching leaves no effects/offsets", clean)
check("F2 final index", stack.currentIndex() == 4)

# ── G. 焦点色自定义功能已下线：焦点框固定跟随强调色（原来的蓝色）──
import main as _mainmod
from utils.theme import focus_ring_color, get_theme
check("G1 no focus-customization row/controls",
      not hasattr(dlg, '_focus_color_btn') and not hasattr(dlg, '_focus_follow_check'))
check("G2 focus ring fixed to accent",
      focus_ring_color() == get_theme()['accent_color'])

# ── G5. 取色对话框：非原生 + 置顶（防被置顶翻译窗盖住）──
from unittest import mock
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QDialog
import main as _mainmod


class _StubColorDlg:
    last = None
    ColorDialogOption = _mainmod.QColorDialog.ColorDialogOption

    def __init__(self, initial, parent):
        self.opts = []
        self.flag = None
        self.pal = None
        _StubColorDlg.last = self

    def setOption(self, opt, on):
        self.opts.append((opt, on))

    def setWindowFlag(self, f, on):
        self.flag = (f, on)

    def setWindowTitle(self, s):
        self.title = s

    def show(self):
        self.shown = True

    def raise_(self):
        pass

    def activateWindow(self):
        pass

    def palette(self):
        return QPalette()

    def setPalette(self, p):
        self.pal = p

    def exec(self):
        return QDialog.DialogCode.Accepted

    def selectedColor(self):
        return QColor('#123456')


_opt = _mainmod.QColorDialog.ColorDialogOption.DontUseNativeDialog
with mock.patch.object(_mainmod, 'QColorDialog', _StubColorDlg):
    dlg._pick_accent_color()
_s = _StubColorDlg.last
check("G5 color dialog non-native + stay-on-top",
      _s is not None
      and _s.flag == (Qt.WindowType.WindowStaysOnTopHint, True)
      and (_opt, True) in _s.opts)
check("G6 picked color applied to accent state", dlg._custom_accent == '#123456')
check("G7 color dialog keeps white (light) palette",
      _s.pal is not None
      and _s.pal.color(QPalette.ColorRole.Window).lightness() > 0.8)
check("G8 modal guard released after exec",
      not getattr(dlg, '_modal_box_active', False))

# ── H. API 页：OpenAI 兼容提示 / 服务商一键填入 / 连接测试 / 失败诊断 ──
from main import _diagnose_api_error, _API_PROVIDERS
from src.utils.i18n import set_language, init_i18n
from utils.i18n_en import EN

check("H1 format hint present + themed hint class",
      'OpenAI 兼容' in dlg._api_format_hint_label.text()
      and '/v1' in dlg._api_format_hint_label.text()
      and '/chat/completions' in dlg._api_format_hint_label.text()
      and dlg._api_format_hint_label.property('class') == 'hint'
      and dlg._api_format_hint_label.wordWrap())
check("H2 provider combo lists all providers",
      dlg._provider_combo.count() == len(_API_PROVIDERS) + 1
      and dlg._provider_combo.itemData(0) is None
      and any(dlg._provider_combo.itemData(i)
              == ('https://api.deepseek.com/v1', 'deepseek-chat')
              for i in range(dlg._provider_combo.count())))

# 一键填入：Base URL 覆盖，Model 仅在为空时填
dlg._api_url_edit.setText('')
dlg._model_edit.setText('')
idx = next(i for i in range(dlg._provider_combo.count())
           if dlg._provider_combo.itemText(i) == 'DeepSeek')
dlg._provider_combo.setCurrentIndex(idx)
check("H3 provider autofill base + empty model",
      dlg._api_url_edit.text() == 'https://api.deepseek.com/v1'
      and dlg._model_edit.text() == 'deepseek-chat')
dlg._model_edit.setText('my-custom-model')
dlg._provider_combo.setCurrentIndex(0)
dlg._provider_combo.setCurrentIndex(idx)
check("H4 provider autofill keeps user model",
      dlg._model_edit.text() == 'my-custom-model')

# 识图服务商：只列多模态服务商
vitems = [dlg._vision_provider_combo.itemData(i)
          for i in range(1, dlg._vision_provider_combo.count())]
check("H5 vision combo only multimodal providers",
      len(vitems) == sum(1 for _n, _u, _m, v in _API_PROVIDERS if v)
      and all(v for _u, v in vitems)
      and ('https://api.deepseek.com/v1', 'deepseek-chat') not in vitems)
dlg._vision_shared_check.setChecked(False)
dlg._vision_api_url_edit.setText('')
dlg._vision_model_edit.setText('')
vidx = next(i for i in range(dlg._vision_provider_combo.count())
            if dlg._vision_provider_combo.itemData(i)
            == ('https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-vl-plus'))
dlg._vision_provider_combo.setCurrentIndex(vidx)
check("H6 vision provider autofill",
      dlg._vision_api_url_edit.text() == 'https://dashscope.aliyuncs.com/compatible-mode/v1'
      and dlg._vision_model_edit.text() == 'qwen-vl-plus')
dlg._vision_shared_check.setChecked(True)
check("H7 shared vision disables vision provider combo",
      not dlg._vision_provider_combo.isEnabled()
      and not dlg._vision_provider_label.isEnabled())
dlg._vision_shared_check.setChecked(False)

check("H8 tooltips on api/vision fields",
      all(w.toolTip() for w in (dlg._api_url_edit, dlg._api_key_edit, dlg._model_edit,
                                dlg._vision_api_url_edit, dlg._vision_model_edit,
                                dlg._provider_combo, dlg._vision_provider_combo,
                                dlg._api_test_btn)))
check("H9 test button wired",
      dlg._api_test_btn.objectName() == 'apiTestBtn'
      and dlg._api_test_btn.text() == '测试连接'
      and dlg._api_test_label.text() == '连接测试:'
      and not hasattr(dlg, '_api_test_result_label'))

# 模态框记录器（避免 offscreen 下 exec 阻塞）
_modals = []
dlg._show_modal_message_box = lambda icon, title, text: _modals.append((icon, title, text))

dlg._api_url_edit.setText('')
dlg._model_edit.setText('')
dlg._on_test_translate_api()
check("H10 test guards missing fields",
      _modals and _modals[-1][1] == '测试失败'
      and 'Base URL' in _modals[-1][2]
      and dlg._api_test_worker is None)

check("H11 diagnose 404 -> base url path",
      'Base URL' in _diagnose_api_error('Error code: 404 - Not Found', 'https://x/v1/chat/completions')
      and '/v1' in _diagnose_api_error('Error code: 404 - Not Found', 'https://x/v1/chat/completions'))
check("H12 diagnose 401 -> key", 'API Key' in _diagnose_api_error('Error code: 401 - Unauthorized'))
check("H13 diagnose model -> model name",
      '模型名' in _diagnose_api_error("Error code: 400 - The model `foo` does not exist"))
check("H14 diagnose 429 -> quota", '限流' in _diagnose_api_error('Error code: 429 - rate limit reached'))
check("H15 diagnose timeout -> proxy", '超时' in _diagnose_api_error('Request timed out.'))
check("H16 diagnose connection -> no proxy",
      'No Proxy' in _diagnose_api_error('Connection error: getaddrinfo failed'))
check("H17 diagnose fallback mentions compatible",
      'OpenAI 兼容' in _diagnose_api_error('something odd happened'))

dlg._api_test_base = 'https://api.deepseek.com/v1'
dlg._model_edit.setText('deepseek-chat')
dlg._on_translate_api_test_ok(0)
check("H18 test ok modal only, no inline field",
      not hasattr(dlg, '_api_test_result_label')
      and _modals[-1][1] == '测试通过' and 'deepseek-chat' in _modals[-1][2])
dlg._on_translate_api_test_fail('Error code: 404 - Not Found')
check("H19 test fail modal + actionable hint, no inline field",
      not hasattr(dlg, '_api_test_result_label')
      and _modals[-1][1] == '测试失败'
      and '排查建议' in _modals[-1][2] and 'Base URL' in _modals[-1][2])
dlg._on_translate_api_test_done()
check("H20 test button restored",
      dlg._api_test_btn.text() == '测试连接' and dlg._api_test_btn.isEnabled())

# 英文界面：新增文案全部有英文键，且 retranslate 真的切过去
_new_keys = [dlg._api_format_hint_label.text(), '服务商:', '快速填入服务商…', '识图服务商:',
             '连接测试:', '测试连接']
check("H21 new strings covered by EN dict", all(k in EN for k in _new_keys))
init_i18n()
set_language('en', persist=False)
dlg.retranslate_ui()
check("H22 retranslate to EN",
      'OpenAI-compatible' in dlg._api_format_hint_label.text()
      and dlg._provider_label.text() == 'Provider:'
      and dlg._api_test_btn.text() == EN['测试连接']
      and any(dlg._provider_combo.itemText(i) == 'Qwen (compatible mode)'
              for i in range(dlg._provider_combo.count())))
set_language('zh', persist=False)
dlg.retranslate_ui()
check("H23 retranslate back to ZH",
      'OpenAI 兼容' in dlg._api_format_hint_label.text()
      and dlg._provider_label.text() == '服务商:'
      and dlg._api_test_btn.text() == '测试连接')

# ── I. 第二批：滚轮免疫 / 三处眼睛按钮 / 识图连接测试 ──
from PyQt6.QtCore import QPointF, Qt as _Qt
from PyQt6.QtGui import QWheelEvent
import main as _mainmod2


def _wheel(widget, dy=120):
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, dy),
                     _Qt.MouseButton.NoButton, _Qt.KeyboardModifier.NoModifier,
                     _Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, ev)
    return ev


for _name, _combo in (('provider', dlg._provider_combo),
                      ('vision provider', dlg._vision_provider_combo)):
    _combo.setCurrentIndex(0)
    _ev = _wheel(_combo)
    check(f"I1 {_name} wheel hover does not switch",
          _combo.currentIndex() == 0 and not _ev.isAccepted())

dlg._provider_combo.showPopup()
pump(80)
_open = dlg._provider_combo.view().isVisible()
_ev_open = _wheel(dlg._provider_combo)
dlg._provider_combo.hidePopup()
pump(40)
dlg._provider_combo.setCurrentIndex(0)
# 弹出态滚轮交给 Qt 列表处理（事件被接受），关闭态才被我们的守卫忽略
check("I2 wheel handed to Qt while popup open", _open and _ev_open.isAccepted(),
      f"open={_open} accepted={_ev_open.isAccepted()}")

for _name, _edit, _act in (
        ('vision', dlg._vision_api_key_edit, dlg._vision_api_key_toggle_action),
        ('chat', dlg._chat_api_key_edit, dlg._chat_api_key_toggle_action)):
    check(f"I3 {_name} key starts masked with eye action",
          _edit.echoMode() == QLineEdit.EchoMode.Password
          and not _act.icon().isNull()
          and _edit.textMargins().right() == 32)
    _act.trigger()
    _shown = _edit.echoMode() == QLineEdit.EchoMode.Normal
    _act.trigger()
    check(f"I4 {_name} eye toggles plaintext and back",
          _shown and _edit.echoMode() == QLineEdit.EchoMode.Password)

check("I5 vision test button wired",
      dlg._vision_test_btn.objectName() == 'visionApiTestBtn'
      and dlg._vision_test_label.text() == '识图连接测试:'
      and not hasattr(dlg, '_vision_test_result_label'))

_modals.clear()
dlg._vision_shared_check.setChecked(False)
dlg._vision_api_url_edit.setText('')
dlg._vision_model_edit.setText('')
dlg._on_test_vision_api()
check("I6 vision test guards missing fields",
      _modals and _modals[-1][1] == '测试失败' and dlg._vision_test_worker is None)


class _StubVisionWorker:
    last = None

    class _Sig:
        def connect(self, *a):
            pass

    def __init__(self, key, base, model, timeout, parent=None):
        self.key, self.base, self.model, self.timeout = key, base, model, timeout
        self.ok = self._Sig()
        self.fail = self._Sig()
        self.finished = self._Sig()
        _StubVisionWorker.last = self

    def isRunning(self):
        return False

    def start(self):
        pass


dlg._api_url_edit.setText('https://tr.example/v1')
dlg._api_key_edit.setText('sk-tr')
dlg._model_edit.setText('tr-model')
dlg._vision_api_url_edit.setText('https://vi.example/v1')
dlg._vision_api_key_edit.setText('sk-vi')
dlg._vision_model_edit.setText('vi-model')
with mock.patch.object(_mainmod2, '_VisionApiTestWorker', _StubVisionWorker):
    dlg._vision_shared_check.setChecked(True)
    dlg._on_test_vision_api()
    _shared_base = _StubVisionWorker.last.base
    dlg._vision_shared_check.setChecked(False)
    dlg._on_test_vision_api()
    _indep_base = _StubVisionWorker.last.base
    _indep_model = _StubVisionWorker.last.model
check("I7 vision test uses shared vs independent config",
      _shared_base == 'https://tr.example/v1'
      and _indep_base == 'https://vi.example/v1'
      and _indep_model == 'vi-model')

from main import _diagnose_vision_error
check("I8 vision diagnose image unsupported",
      'image_url' in _diagnose_vision_error('Error code: 400 - model does not support image input'))
check("I9 vision diagnose model name wins over image keyword",
      '模型名' in _diagnose_vision_error("The model `qwen-vl-plus` does not exist"))
check("I10 vision diagnose falls back to generic",
      'API Key' in _diagnose_vision_error('Error code: 401 - Unauthorized'))

set_language('en', persist=False)
dlg.retranslate_ui()
check("I11 EN retranslate covers new widgets",
      dlg._vision_test_label.text() == 'Vision test:'
      and dlg._vision_test_btn.text() == EN['测试连接']
      and dlg._vision_api_key_toggle_action.toolTip() == 'Show/hide API key'
      and dlg._chat_api_key_toggle_action.toolTip() == 'Show/hide API key')
set_language('zh', persist=False)
dlg.retranslate_ui()

# ── J. 第三批：识图服务商位置 / AI 对话并入 API 页 + 服务商下拉 ──
bar.set_current(0)
pump(350)
_vp = dlg._vision_provider_combo.mapTo(dlg, QPoint(0, 0)).y()
_vs = dlg._vision_shared_check.mapTo(dlg, QPoint(0, 0)).y()
_vh = dlg._vision_hint_label.mapTo(dlg, QPoint(0, 0)).y()
check("J1 vision provider below shared-check, above hint",
      _vs < _vp < _vh, f"shared_y={_vs} provider_y={_vp} hint_y={_vh}")
check("J2 chat group lives in API page",
      dlg._category_pages[0].widget().layout().indexOf(dlg._chat_group) >= 0
      and dlg._category_pages[4].widget().layout().indexOf(dlg._chat_group) < 0)

dlg._chat_shared_api_check.setChecked(False)
pump(60)
dlg._chat_api_url_edit.setText('')
dlg._chat_model_edit.setText('')
_cidx = next(i for i in range(dlg._chat_provider_combo.count())
             if dlg._chat_provider_combo.itemText(i) == 'DeepSeek')
dlg._chat_provider_combo.setCurrentIndex(_cidx)
check("J3 chat provider autofill base + empty model",
      dlg._chat_api_url_edit.text() == 'https://api.deepseek.com/v1'
      and dlg._chat_model_edit.text() == 'deepseek-chat')
dlg._chat_model_edit.setText('my-chat-model')
dlg._chat_provider_combo.setCurrentIndex(0)
dlg._chat_provider_combo.setCurrentIndex(_cidx)
check("J4 chat provider keeps user model",
      dlg._chat_model_edit.text() == 'my-chat-model')
dlg._chat_provider_combo.setCurrentIndex(0)
_ev = _wheel(dlg._chat_provider_combo)
check("J5 chat provider wheel hover ignored",
      dlg._chat_provider_combo.currentIndex() == 0 and not _ev.isAccepted())
dlg._chat_shared_api_check.setChecked(True)
pump(40)
_greyed = (not dlg._chat_provider_combo.isEnabled()
           and not dlg._chat_provider_label.isEnabled())
dlg._chat_shared_api_check.setChecked(False)
pump(40)
check("J6 chat provider greys with shared config",
      _greyed and dlg._chat_provider_combo.isEnabled()
      and dlg._chat_provider_label.isEnabled())

dlg._vision_shared_check.setChecked(False)
dlg._vision_api_url_edit.setText('')
dlg._vision_model_edit.setText('')
_vidx = next(i for i in range(dlg._vision_provider_combo.count())
             if dlg._vision_provider_combo.itemData(i)
             == ('https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-vl-plus'))
dlg._vision_provider_combo.setCurrentIndex(_vidx)
check("J7 vision provider still autofills after reorder",
      dlg._vision_api_url_edit.text() == 'https://dashscope.aliyuncs.com/compatible-mode/v1'
      and dlg._vision_model_edit.text() == 'qwen-vl-plus')

set_language('en', persist=False)
dlg.retranslate_ui()
check("J8 EN retranslate chat provider",
      dlg._chat_provider_label.text() == 'Provider:'
      and any(dlg._chat_provider_combo.itemText(i) == 'Qwen (compatible mode)'
              for i in range(dlg._chat_provider_combo.count())))
set_language('zh', persist=False)
dlg.retranslate_ui()

# ── K. 第四批：API 三类分组 + 语种检测归功能页 ──
_pg0 = dlg._category_pages[0].widget().layout()
_order = [_pg0.indexOf(g) for g in
          (dlg._api_group, dlg._vision_group, dlg._chat_group)]
check("K1 API page order translate/vision/chat",
      all(i >= 0 for i in _order) and _order == sorted(_order), str(_order))
check("K2 group titles zh",
      dlg._api_group.title() == '翻译 API'
      and dlg._vision_group.title() == '识图翻译 API'
      and dlg._chat_group.title() == 'AI 对话')
check("K3 lang-detect group in features page, not API page",
      dlg._category_pages[4].widget().layout().indexOf(dlg._lang_detect_group) >= 0
      and _pg0.indexOf(dlg._lang_detect_group) < 0)
check("K4 lang combo + hint reparented into group",
      dlg._lang_detect_combo.parent() is dlg._lang_detect_group
      and dlg._lang_detect_hint_label.parent() is dlg._lang_detect_group)
check("K5 test buttons belong to their groups",
      dlg._vision_test_btn.parent() is dlg._vision_group
      and dlg._api_test_btn.parent() is dlg._api_group)
_ld_before = dlg._lang_detect_combo.currentData()
dlg._lang_detect_combo.setCurrentIndex(dlg._lang_detect_combo.findData('baidu'))
dlg._load_settings()
check("K6 lang-detect load wiring intact",
      dlg._lang_detect_combo.currentData() == _ld_before, str(_ld_before))
set_language('en', persist=False)
dlg.retranslate_ui()
check("K7 EN group titles",
      dlg._api_group.title() == 'Translation API'
      and dlg._vision_group.title() == 'Vision translation API'
      and dlg._lang_detect_group.title() == 'Language detection')
check("K8 EN lang-detect items",
      dlg._lang_detect_combo.itemText(0) == EN.get('百度', 'Baidu'))
set_language('zh', persist=False)
dlg.retranslate_ui()

# ── L. 第五批：服务商品牌 logo ──
from PyQt6.QtCore import QSize as _QSizeL
from PyQt6.QtGui import QImage as _QImageL
import src.ui.provider_icons as _pi
from main import _API_PROVIDERS as _APL


def _icon_px(combo, row):
    ic = combo.itemData(row, _Qt.ItemDataRole.DecorationRole)
    if ic is None or ic.isNull():
        return None
    pm = ic.pixmap(_QSizeL(16, 16))
    return None if pm.isNull() else pm.toImage()


check("L1 translate combo rows carry logos",
      all(_icon_px(dlg._provider_combo, i) is not None
          for i in range(1, dlg._provider_combo.count()))
      and dlg._provider_combo.itemData(0, _Qt.ItemDataRole.DecorationRole) is None)
check("L2 vision + chat combos carry logos",
      all(_icon_px(dlg._vision_provider_combo, i) is not None
          for i in range(1, dlg._vision_provider_combo.count()))
      and all(_icon_px(dlg._chat_provider_combo, i) is not None
              for i in range(1, dlg._chat_provider_combo.count())))
check("L3 iconSize 16 logical",
      dlg._provider_combo.iconSize() == _QSizeL(16, 16)
      and dlg._vision_provider_combo.iconSize() == _QSizeL(16, 16)
      and dlg._chat_provider_combo.iconSize() == _QSizeL(16, 16))
check("L4 all nine assets shipped",
      all(_pi.asset_path(k) is not None for k in _pi.PROVIDER_KEYS.values()),
      str([k for k in _pi.PROVIDER_KEYS.values() if _pi.asset_path(k) is None]))


def _opaque_rgb(pm_dict_color):
    pm = _pi.provider_pixmap('OpenAI', {'text_secondary': pm_dict_color})
    im = pm.toImage()
    for y in range(im.height()):
        for x in range(im.width()):
            v = im.pixel(x, y)
            if (v >> 24) & 255 == 255:
                return v & 0xFFFFFF
    return None


check("L5 monochrome follows theme color",
      _opaque_rgb('#666666') == 0x666666 and _opaque_rgb('#a6a6a6') == 0xA6A6A6)
_saved_asset = _pi.asset_path
_pi.asset_path = lambda k: None
_pi.clear_cache()
_fb = _pi.provider_pixmap('DeepSeek', {'text_secondary': '#666666'}).toImage()
_pi.asset_path = _saved_asset
_pi.clear_cache()
check("L6 missing asset falls back to letter mark",
      any((_fb.pixel(x, y) >> 24) & 255 > 200
          for y in range(0, _fb.height(), 2) for x in range(0, _fb.width(), 2)))
set_language('en', persist=False)
dlg.retranslate_ui()
check("L7 retranslate keeps logos",
      all(_icon_px(dlg._provider_combo, i) is not None
          for i in range(1, dlg._provider_combo.count())))
set_language('zh', persist=False)
dlg.retranslate_ui()
dlg.update_theme()
check("L8 update_theme refresh keeps logos",
      all(_icon_px(dlg._provider_combo, i) is not None
          for i in range(1, dlg._provider_combo.count())))

# L9 分组标题字体族须显式微软雅黑（缺省回退宋体加粗观感粗糙，用户反馈）
_ss = dlg._content_frame.styleSheet()
_gb_block = _ss.split('QGroupBox {', 1)[-1].split('}', 1)[0]
check("L9 groupbox title font-family Microsoft YaHei",
      'Microsoft YaHei' in _gb_block)

# L10 唤醒 AI 对话窗的快捷键设置行存在且可录（功能早已内置，锁防回归）
check("L10a ai_chat hotkey row exists",
      hasattr(dlg, '_ai_chat_hotkey_btn')
      and hasattr(dlg, '_ai_chat_hotkey_clear_btn')
      and dlg._ai_chat_hotkey_btn.parent() is not None)
check("L10b ai_chat label bilingual",
      dlg._ai_chat_hotkey_label.text().rstrip(':：') in ('AI 对话', 'AI Chat'))
check("L10c ai_chat value from config",
      dlg._ai_chat_hotkey_value == (dlg._config.get('hotkey.ai_chat', 'Ctrl+Shift+P') or ''))

dlg.close()
pump(50)

failed = [n for n, ok in RESULTS if not ok]
print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
if failed:
    print("FAILED: " + ", ".join(failed))
    sys.stdout.flush()
    os._exit(1)  # offscreen 退出期 Qt  teardown 偶发 AV，结果已打印即硬退出
print("ALL_PASS")
sys.stdout.flush()
os._exit(0)