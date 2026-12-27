# -*- coding: utf-8 -*-
"""质感批次最小回归（1/2/3/4/5/6/7/9/10/12）。

旧四回归脚本被清理后重建的最小集：锁本批改动 + 几条先前关键不变量。
offscreen 运行：.venv\\Scripts\\python.exe scripts\\test_quality_batch.py
"""
import os
import re
import sys
import time
import glob
import ast

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from PyQt6.QtWidgets import (QApplication, QWidget, QScrollArea, QLabel,
                             QPushButton, QLineEdit, QListWidget, QVBoxLayout)
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QIcon, QPixmap, QPalette

app = QApplication.instance() or QApplication([])

RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond), detail))
    print(('PASS ' if cond else 'FAIL ') + name + (('  | ' + detail) if detail and not cond else ''))


def pump(ms):
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < ms:
        app.processEvents()
        time.sleep(0.004)


SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')


def src_text(rel):
    with open(os.path.join(SRC, rel), encoding='utf-8') as f:
        return f.read()


def all_src():
    return {f: open(f, encoding='utf-8').read()
            for f in glob.glob(os.path.join(SRC, '**', '*.py'), recursive=True)}


FILES = all_src()

# -- 1 圆角代币 ----------------------------------------------------------
from src.utils import theme as T
check('Q1a 六档代币存在', all(hasattr(T, n) for n in
      ('R_IND', 'R_SMALL', 'R_CTRL', 'R_CARD', 'R_WIN')) and callable(T.pill))
check('Q1b pill=尺寸/2', T.pill(22) == 11 and T.pill(28) == 14 and T.pill(30) == 15)
lit = [(f, i + 1) for f, t in FILES.items()
       for i, l in enumerate(t.splitlines()) if re.search(r'border-radius:\s*\d+px', l)]
check('Q1c 无裸圆角数字', not lit, str(lit[:5]))
check('Q1d 翻译框半径走代币', 'R_CTRL' in src_text('ui/translator_window.py')
      and '_EDIT_BOX_RADIUS = _T.R_CTRL' in src_text('ui/translator_window.py'))

# -- 2 阴影代币 ----------------------------------------------------------
blur_sites = [(f, i + 1) for f, t in FILES.items()
              if not f.endswith(os.path.join('utils', 'theme.py'))
              for i, l in enumerate(t.splitlines()) if 'setBlurRadius' in l]
check('Q2a 阴影只走 apply_shadow', not blur_sites, str(blur_sites[:5]))
w = QWidget()
eff = T.apply_shadow(w, T.get_theme('dark'), 'low')
check('Q2b low=8/2/alpha60(dark)', eff.blurRadius() == 8 and eff.offset().y() == 2
      and eff.color().alpha() == 60)
eff2 = T.apply_shadow(w, T.get_theme('light'), 'high')
check('Q2c high=20/4/alpha50(light)', eff2.blurRadius() == 20 and eff2.offset().y() == 4
      and eff2.color().alpha() == 50)
check('Q2d 无硬黑阴影残留', 'QColor(0, 0, 0, 100)' not in src_text('main.py')
      and 'QColor(0, 0, 0, 120)' not in src_text('ui/word_popup.py'))

# -- 3 选中对比 ----------------------------------------------------------
th = T.get_theme('light')
want = T.contrast_text_on(th['accent_color'])
menu = T.get_menu_style(th)
combo = T.get_combobox_style(th)
check('Q3a 菜单选中字走对比函数', ('color: %s;' % want) in menu
      and "color: {contrast_text_on(theme['accent_color'])}" in src_text('utils/theme.py'))
check('Q3b 下拉选中字走对比函数', ('selection-color: %s;' % want) in combo)
check('Q3c chat 输入选中字走对比函数',
      'selection-color: {_T.contrast_text_on(accent)}' in src_text('ui/chat_window.py'))

# -- 4 占位符代币 --------------------------------------------------------
T.apply_placeholder_palette(th)
le = QLineEdit()
got = le.palette().color(QPalette.ColorRole.PlaceholderText).name()
check('Q4a 占位符色=代币', got == th['text_placeholder'], '%s vs %s' % (got, th['text_placeholder']))
check('Q4b 三条主题路径都接线', src_text('main.py').count('apply_placeholder_palette') >= 1
      and 'def _apply_theme' in src_text('main.py'))

# -- 5 字号/间距 ---------------------------------------------------------
flit = [(f, i + 1) for f, t in FILES.items()
        for i, l in enumerate(t.splitlines()) if re.search(r'font-size:\s*\d+px', l)]
check('Q5a 无裸字号数字', not flit, str(flit[:5]))
odd = [(f, i + 1) for f, t in FILES.items()
       for i, l in enumerate(t.splitlines())
       if re.search(r'padding:\s*[0-9px ]*\b(3|5|7|9|10|14)px', l)]
check('Q5b padding 全偶数网格', not odd, str(odd[:5]))
check('Q5c 七档字号刻度', [T.TYPE_MICRO, T.TYPE_CAPTION, T.TYPE_BODY, T.TYPE_TITLE,
                          T.TYPE_HEAD, T.TYPE_SUBHEAD, T.TYPE_DISPLAY]
      == [11, 12, 13, 14, 16, 18, 20])

# -- 6 词汇列表 hover/selected ------------------------------------------
voc = src_text('ui/vocabulary_window.py')
check('Q6a vocab hover:!selected', voc.count('QListWidget::item:hover:!selected') >= 2)
check('Q6b vocab selected 对比字', voc.count('QListWidget::item:selected') >= 2
      and 'contrast_text_on' in voc)
check('Q6c vocab 焦点框代理', 'suppress_item_focus_rect(self._list)' in voc)
lw = QListWidget()
from src.ui.focus_rect import suppress_item_focus_rect
suppress_item_focus_rect(lw)
check('Q6d 代理生效', lw.style() is not app.style())

# -- 7 滚动条闲时淡显隐 --------------------------------------------------
from src.ui.scroll_fade import attach_scroll_fade
host = QWidget()
host.resize(300, 200)
sa = QScrollArea(host)
sa.setGeometry(0, 0, 300, 200)
inner = QLabel('x' * 4000)
inner.setWordWrap(True)
sa.setWidget(inner)
sa.setWidgetResizable(True)
fader = attach_scroll_fade(sa)
check('Q7a 初始全透明', fader._alpha == 0.0)
fader.wake()
pump(300)
check('Q7b 活动淡入到 1', fader._alpha > 0.95, str(fader._alpha))
app.sendEvent(sa.viewport(), QEvent(QEvent.Type.Leave))
pump(1600)
check('Q7c 闲时淡出到 0', fader._alpha < 0.05, str(fader._alpha))
check('Q7d 五表面接线', all('attach_scroll_fade' in src_text(p) for p in
      ('ui/history_window.py', 'ui/vocabulary_window.py', 'ui/help_window.py',
       'ui/reminder_window.py', 'ui/chat_window.py')))
check('Q7e 主题切换自动重贴', 'theme_changed.connect(self.refresh_theme)'
      in src_text('ui/scroll_fade.py'))

# -- 9 chat eased 追底 ---------------------------------------------------
chat = src_text('ui/chat_window.py')
tree = ast.parse(chat)
fn = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
check('Q9a 流式追底同帧贴底/思考eased', 'setValue' in ast.dump(fn['_on_main_range_changed'])
      and '_follow_reason_eased' in ast.dump(fn['_on_reason_range_changed']))
check('Q9b 追底中间值不算用户意图', '_main_auto_scrolling' in ast.dump(fn['_on_main_scroll_moved'])
      and '_reason_auto_scrolling' in ast.dump(fn['_on_reason_scroll_moved']))
check('Q9c 滚轮让权', '_cancel_main_follow_anim' in ast.dump(fn['eventFilter'])
      and '_cancel_reason_follow_anim' in ast.dump(fn['eventFilter']))
check('Q9d 思考框硬约束未破坏', '_animate_grow' in chat)
# 生成期思考框内部滚动条不跳动：小增量同帧贴底 + 清 eased，防 setRange
# 触发的 eased 与 setValue 互相覆盖「贴底→拉回」振荡
check('Q9e 思考追底小增量同帧贴底', '<= 120' in chat
      and '_cancel_reason_follow_anim' in ast.dump(fn['_on_reason_range_changed'])
      and 'setValue' in ast.dump(fn['_on_reason_range_changed']))
check('Q9f 同帧贴底后清 eased 驱动',
      '_cancel_reason_follow_anim' in ast.dump(fn['_update_stream_display']))
# 收起＝瞬时落位（无高度动画）+ settle 后单次补底：长富文本每帧重绘 ~12ms，
# 高度动画仅 ~20 帧、数百像素收起每帧跳 15~25px=实机抖；任何滚动补偿/容器定高/
# 冻结历史都消不掉该渲染成本阶梯 → 瞬时一次落位无逐帧抖。展开仍动画。
check('Q9g 收起瞬时落位+settle补底',
      '_lockstep' not in ast.dump(fn['_toggle_reasoning_collapse'])
      and 'scroll.applyHeight(target)' in chat
      and '_settle_collapse' in chat)
# 思考先行流式行不做 grow_in 入场：其 maximumHeight 缓动与思考框逐行长高+占位
# 冲突，解除瞬间跳到真实高=思考框刚出来抖一下
check('Q9i 思考行免入场动画', 'not streaming_reasoning' in chat
      and 'grow_in(row)' in chat)
# 思考增长占位补偿已弃用：框高/占位高布局 settle 不同步→行高瞬时回落±一行→主滚动抖
check('Q9j 思考增长无占位补偿', '_ReserveWidget(self._stream_reason_scroll' not in chat)
# 用户气泡宽度：QSS 字体族与度量字体一致 + 落布局后按自身关换行 sizeHint 精修，
# 防 idealWidth/字体不符 → 气泡过窄逐字换行
check('Q9k 用户气泡单行宽精修', "_refit_user_bubble" in chat
      and "font-family: 'Microsoft YaHei'" in chat)
# 末行贴底双保险：rangeChanged 对非流式长高一律补偿（不再限定稿后 1s
# settle 窗口——窗口外的晚 settle/贴底缩窗/缓存恢复晚布局曾留永久缺口），
# 且同帧刷新边缘遮罩（遮罩曾不在 rangeChanged 更新而常亮染半透明末行）；
# 无 range 变化的缺口仍由守卫周期核对（deadline+tick）
check('Q9h 定稿贴底补偿+遮罩同步', '_update_edge_fades' in ast.dump(fn['_on_main_range_changed'])
      and '_arm_finish_settle' in ast.dump(fn['_on_finished'])
      and '_finish_settle_deadline' in ast.dump(fn['_arm_finish_settle'])
      and '_finish_settle_tick' in ast.dump(fn['_arm_finish_settle']))

# -- 10 图标微反馈 -------------------------------------------------------
from src.ui.icon_flash import flash_icon
b = QPushButton()
pa, pb = QPixmap(4, 4), QPixmap(4, 4)
pa.fill(Qt.GlobalColor.red)
pb.fill(Qt.GlobalColor.green)
ia, ib = QIcon(pa), QIcon(pb)
b.setIcon(ia)
flash_icon(b, ib, ia, ms=300)
check('Q10a 立即 morph', b.icon().cacheKey() == ib.cacheKey())
pump(500)
check('Q10b 到时复原', b.icon().cacheKey() == ia.cacheKey())
check('Q10c 复制接线+✓图标', '_create_check_icon' in src_text('ui/translator_window.py')
      and 'flash_icon(self._copy_output_btn' in src_text('ui/translator_window.py'))
check('Q10d 单词卡收藏 pulse', 'AnimatedButton()' in src_text('ui/word_popup.py')
      and 'self._collect_btn.pulse()' in src_text('ui/word_popup.py'))

# -- 12 次级窗入场 -------------------------------------------------------
from src.ui.entrance import install_entrance
win = QWidget()
win.setWindowTitle('entrance-probe')
win.resize(200, 100)
win.move(300, 300)
install_entrance(win)
win.show()
app.processEvents()
check('Q12a 次级窗瞬时显示(入场已还原)', win.windowOpacity() == 1.0
      and not getattr(win, '_entrance_running', False), str(win.windowOpacity()))
pump(300)
check('Q12b 落定不透明+归位', win.windowOpacity() == 1.0 and win.y() == 300,
      '%s %s' % (win.windowOpacity(), win.y()))
check('Q12c 五窗接线', all('install_entrance(self)' in src_text(p) for p in
      ('ui/history_window.py', 'ui/vocabulary_window.py', 'ui/help_window.py',
       'ui/reminder_window.py', 'ui/chat_window.py')))
check('Q12d 主窗不做入场', 'install_entrance' not in src_text('ui/translator_window.py'))
check('Q12e 设置窗接线(隐藏→显示才播)', 'was_visible = self.isVisible()' in src_text('main.py')
      and 'if not was_visible:' in src_text('main.py')
      and 'play_window_entrance(self)' in src_text('main.py'))
# 预渲染守卫：离屏 show 不播入场、不落定覆写坐标
pre = QWidget()
pre.resize(120, 80)
pre.move(-9999, -9999)
install_entrance(pre)
pre.show()
pump(300)
check('Q12f 离屏预渲染不播入场', pre.windowOpacity() == 1.0
      and pre.x() == -9999 and pre.y() == -9999 and not getattr(pre, '_entrance_running', False),
      '%s %s %s' % (pre.windowOpacity(), pre.x(), pre.y()))
pre.hide()

# -- 焦点描边：真实裁剪+小数原点四边等宽 + 蓝绿焦点环 ---------------------
import subprocess
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_r = subprocess.run([sys.executable, os.path.join(_root, 'scripts', 'test_focus_edges.py')],
                    capture_output=True, text=True)
check('L8 真实裁剪+小数原点四边单像素等宽',
      _r.returncode == 0 and 'ALL_EDGES_OK' in _r.stdout, _r.stdout[-300:])
from src.utils.theme import focus_ring_color, get_theme as _gt
check('L9 焦点色固定=强调色(原来的蓝)',
      focus_ring_color(_gt()).lower() == _gt()['accent_color'].lower())
# L10 自定义功能已下线：无代币/无默认配置键/无设置行/无中英键
from src.config import get_config as _gcq
check('L10 焦点色自定义已下线',
      'focus_ring' not in _gt()
      and 'focus_ring' not in _gcq()._get_default_config()['theme']
      and '_focus_color_btn' not in src_text('main.py')
      and 'Focus ring:' not in src_text('utils/i18n_en.py'))
# L11 下拉框焦点边框=强调色（三处 combo 样式统一）
from src.utils.theme import get_combobox_style
_cb = get_combobox_style(_gt())
check('L11a get_combobox_style 焦点=accent',
      'QComboBox:focus' in _cb
      and ('border-color: %s;' % _gt()['accent_color']) in _cb.split('QComboBox:focus')[1].split('}')[0])
from src.ui.reminder_window import ReminderWindow as _RW
_rc = _RW._combo_style(_gt())
check('L11b 提醒 combo 焦点=accent',
      'QComboBox:focus' in _rc
      and ('border-color: %s;' % _gt()['accent_color']) in _rc.split('QComboBox:focus')[1].split('}')[0])
check('L11c 设置 combo 焦点=accent',
      "QComboBox:focus {{" in src_text('main.py')
      and "border-color: {t['accent_color']};" in src_text('main.py'))
# L12 首跑语言选择：模块存在 + 启动接线 + 标记默认 False
check('L12a 首跑模块+启动接线',
      'def run_first_run_language_check' in src_text('ui/first_run_language.py')
      and 'run_first_run_language_check()' in src_text('main.py'))
check('L12b 首跑标记默认False',
      _gcq()._get_default_config()['ui'].get('first_run_done') is False)
# L12c 首跑异常分支曾误用未绑定的 logger（NameError 会炸启动）；锁死全文件无未绑定 logger
import ast as _ast
_tree = _ast.parse(src_text('main.py'))
_bad_logger = []
for _fn in [n for n in _ast.walk(_tree) if isinstance(n, _ast.FunctionDef)]:
    _assigned = {n.id for n in _ast.walk(_fn)
                 if isinstance(n, _ast.Name) and isinstance(n.ctx, _ast.Store)}
    _assigned |= {a.arg for a in _fn.args.args}
    for n in _ast.walk(_fn):
        if (isinstance(n, _ast.Name) and n.id == 'logger'
                and isinstance(n.ctx, _ast.Load) and 'logger' not in _assigned):
            _bad_logger.append(n.lineno)
check('L12c main 无未绑定 logger 引用', not _bad_logger, f'lines={_bad_logger}')

# -- 11 行距设置 ---------------------------------------------------------
from PyQt6.QtWidgets import QTextEdit
from PyQt6.QtGui import QTextBlockFormat
from src.utils.line_height import (get_line_height, apply_line_height, bind_line_height,
                                   line_height_manager, DEFAULT_LINE_HEIGHT)
_orig_lh = get_line_height()
check('Q11a 默认 1.0', DEFAULT_LINE_HEIGHT == 1.0)
te = QTextEdit()
te.setPlainText('a\nb\nc')
bind_line_height(te)


def lh_of(doc):
    bf = doc.firstBlock().blockFormat()
    return bf.lineHeight(), bf.lineHeightType()


h, ty = lh_of(te.document())
check('Q11b 绑定即刷 ProportionalHeight',
      abs(h - get_line_height() * 100) < 1e-6
      and ty == QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
te.setPlainText('x\ny\nz\nw')
h2, _ = lh_of(te.document())
check('Q11c 写入自动重刷', abs(h2 - get_line_height() * 100) < 1e-6)
line_height_manager().set_value(1.6)
h3, _ = lh_of(te.document())
check('Q11d 设置变更实时生效', abs(h3 - 160) < 1e-6 and abs(get_line_height() - 1.6) < 1e-9)
line_height_manager().set_value(_orig_lh)
big = QTextEdit()
big.setPlainText('\n'.join('line %d' % i for i in range(200)))
t0 = time.monotonic()
apply_line_height(big)
dt = (time.monotonic() - t0) * 1000
check('Q11e 200块 merge < 8ms', dt < 8.0, '%.2fms' % dt)
check('Q11f 翻译窗两框接线', 'bind_line_height(self._input_text)' in src_text('ui/translator_window.py')
      and 'bind_line_height(self._output_text)' in src_text('ui/translator_window.py'))
check('Q11g 设置页接线+保存广播', '_line_height_combo' in src_text('main.py')
      and 'line_height_manager().set_value' in src_text('main.py'))
check('Q11h 中英 key 同步', all(k in src_text('utils/i18n_en.py')
      for k in ('行距:', '舒适 (1.4)', '原文/译文框的行距倍数')))
check('Q11i config 默认键', "'line_height': 1.0" in src_text('config.py'))

# -- 先前关键不变量 ------------------------------------------------------
check('P1 动画时钟高帧档', re.search(r'TICK_MS = (4|8)\b', src_text('ui/anim_clock.py')) is not None)
check('P2 看门狗 5 分钟', 'WATCHDOG_INTERVAL_MS = 5 * 60 * 1000'
      in src_text('utils/hotkey_manager.py'))
check('P3 按钮按压克制档', 'PRESS_SCALE = 0.94' in src_text('ui/animated_button.py'))
check('P4 圆角盒物理像素描边', 'devicePixelRatio' in src_text('ui/rounded_box.py'))

# -- P0 修复锁 ------------------------------------------------------------
import os as _os
from src import config as _cfg
check('P0a 版本单一来源+真更新日志',
      _cfg.APP_VERSION == '2.2.0'
      and _cfg.UPDATE_INFO_TEXT.startswith('v' + _cfg.APP_VERSION)
      and '哈' not in _cfg.UPDATE_INFO_TEXT)
_bsrc = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'build.py'), encoding='utf-8').read()
_snip = _bsrc[_bsrc.index('sys.path.insert(0, str(Path(__file__).parent))'):_bsrc.index('APP_NAME =')]
_ns = {'sys': sys, 'Path': __import__('pathlib').Path,
       '__file__': _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'build.py')}
exec(_snip, _ns)
check('P0b build 版本=config', _ns['VERSION'] == _cfg.APP_VERSION)
from src.utils.i18n_en import EN as _EN
check('P0c 更新日志双语', 't(UPDATE_INFO_TEXT)' in src_text('ui/help_window.py')
      and _cfg.UPDATE_INFO_TEXT in _EN
      and _EN[_cfg.UPDATE_INFO_TEXT].startswith('v' + _cfg.APP_VERSION))
_zh_keys = [k for k in _EN if '19. 音标' in k]
check('P0d 帮助补 19-21 中英', len(_zh_keys) == 1
      and '19. Phonetics' in _EN[_zh_keys[0]]
      and '20. Line spacing' in _EN[_zh_keys[0]]
      and '21. Undo' in _EN[_zh_keys[0]])
_os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtWidgets import QApplication as _QA
_app = _QA.instance() or _QA([])
from src.main import StyledSpinBox as _MS
from src.ui.reminder_window import StyledSpinBox as _RS
from src.utils.theme import get_theme as _gt2
_cfgobj = _cfg.get_config()
_old_style = _cfgobj.get('theme.popup_style', 'dark')
_ok = True
for _style in ('dark', 'light'):
    _cfgobj.set('theme.popup_style', _style)
    _th = _gt2()
    for _cls in (_MS, _RS):
        _w = _cls()
        _w.set_arrow_color(_th['text_secondary'])
        _b, _h, _pr = _w._state_colors()
        _ok = _ok and _h.name() == _th['text_primary'].lower() and _pr.name() == _th['accent_color'].lower()
        _w.deleteLater()
_cfgobj.set('theme.popup_style', _old_style)
check('P0e 箭头 hover/pressed 主题派生(dark+light)', _ok)
# i18n 覆盖：字面量解码后与 EN 键比较；仅允许 docstring 示例两条缺失
import re as _re
import ast as _ast
_used = set()
_root = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'src')
for _r, _d, _fs in _os.walk(_root):
    _d[:] = [x for x in _d if x != '__pycache__']
    for _f in _fs:
        if _f.endswith('.py') and _f != 'i18n_en.py':
            _t = open(_os.path.join(_r, _f), encoding='utf-8').read()
            for _m in _re.finditer(r"\bt\(\s*('(?:[^'\\]|\\.)+'|\"(?:[^\"\\]|\\.)+\")\s*[,)]", _t):
                try:
                    _used.add(_ast.literal_eval(_m.group(1)))
                except Exception:
                    pass
_missing = _used - set(_EN)
check('P0f i18n 无新增缺失', _missing <= {'共 {0} 条', '已用 {used} / {total}'})

# -- 上线硬伤修复锁（H 系列）------------------------------------------------
import subprocess as _sp
import json as _json
import urllib.request as _ur
import urllib.error as _ue
from src import config as _C2
from src.utils import update_checker as _U2

def _git2(*a):
    return _sp.run(['git'] + list(a), cwd=ROOT, capture_output=True, text=True)

ROOT = _os.path.dirname(SRC)
_defs2 = _C2.Config._get_default_config(None)

_all_src = ''
for _r, _d, _fs in _os.walk(_os.path.join(ROOT, 'src')):
    _d[:] = [x for x in _d if x != '__pycache__']
    for _f in _fs:
        if _f.endswith('.py'):
            _all_src += open(_os.path.join(_r, _f), encoding='utf-8').read()
check('H1 无 SQAG 残留 + 署名取自 config',
      'SQAG' not in _all_src
      and 'by {VERSION_AUTHOR}' in src_text('ui/help_window.py')
      and 'VERSION_AUTHOR' in src_text('ui/help_window.py'))
check('H2 联系我们=GitHub Issues',
      _C2.CONTACT_URL == 'https://github.com/RegLance/QTranslator/issues')
check('H3 更新链接指向真实仓库 + 检查走 https',
      _C2.UPDATE_GITHUB_URL == 'https://github.com/RegLance/QTranslator/releases'
      and _C2.UPDATE_CHECK_URL.startswith('https://')
      and '109.105.111.17' not in _C2.UPDATE_CHECK_URL)
_cfg_src = src_text('config.py')
check('H4 默认 base_url 集中在 URLs 段取值',
      hasattr(_C2, 'DEFAULT_TRANSLATOR_BASE_URL')
      and _defs2['translator']['base_url'] == _C2.DEFAULT_TRANSLATOR_BASE_URL
      and _C2.DEFAULT_TRANSLATOR_BASE_URL == 'http://109.105.111.17:8000/qsprite/qwenchat'
      and _cfg_src.index('DEFAULT_TRANSLATOR_BASE_URL =') < _cfg_src.index("'base_url': DEFAULT_TRANSLATOR_BASE_URL")
      and _cfg_src.index('DEFAULT_TRANSLATOR_BASE_URL =') < _cfg_src.index('def _get_default_config'))
_lic = open(_os.path.join(ROOT, 'LICENSE'), encoding='utf-8').read() if _os.path.exists(_os.path.join(ROOT, 'LICENSE')) else ''
check('H5 LICENSE 补齐(MIT)', 'MIT License' in _lic and 'RegLance' in _lic)
_gi = open(_os.path.join(ROOT, '.gitignore'), encoding='utf-8').read()
check('H6 scripts/测试不再被忽略',
      _git2('check-ignore', '-q', 'scripts/test_ux_batch.py').returncode != 0
      and '\nscripts/\n' not in _gi and '\ntest_*.py\n' not in _gi
      and 'scripts/_trash/' in _gi)
_builds = ['build.py', 'build_onedir.py', 'qtranslator.spec', 'qtranslator_onedir.spec']
check('H7 UPX 全关(杀软误报)',
      all('upx=True' not in open(_os.path.join(ROOT, b), encoding='utf-8').read() for b in _builds))

class _R2:
    def __init__(self, p): self._p = p
    def read(self): return self._p
    def __enter__(self): return self
    def __exit__(self, *a): return False

def _mk(payload):
    def _f(req, timeout=None):
        if req.get_method() != 'GET' or not req.full_url.startswith('https://'):
            raise AssertionError('update check must be GET over https')
        return _R2(_json.dumps(payload).encode())
    return _f

_o2 = _ur.urlopen
try:
    _ur.urlopen = _mk({'tag_name': 'v9.9.9'})
    _h_new = _U2.check_for_update()
    _ur.urlopen = _mk({'tag_name': 'v' + _C2.APP_VERSION})
    _h_same = _U2.check_for_update()
    def _404b(req, timeout=None):
        raise _ue.HTTPError(req.full_url, 404, 'Not Found', {}, None)
    _ur.urlopen = _404b
    _h_404 = _U2.check_for_update()
finally:
    _ur.urlopen = _o2
check('H8 更新检查解析/404 静默',
      _h_new == '9.9.9' and _h_same is None and _h_404 is None)
check('H9 node.exe 已放回仓库(跟踪+在磁盘+未被忽略)',
      _git2('ls-files', 'native/node/win-x64/node.exe').stdout.strip() != ''
      and _os.path.exists(_os.path.join(ROOT, 'native', 'node', 'win-x64', 'node.exe'))
      and _git2('check-ignore', '-q', 'native/node/win-x64/node.exe').returncode != 0)
# -- Node 运行时获取路径（H11/H12）------------------------------------------
_prep = _os.path.join(ROOT, 'scripts', 'prepare_node_runtime.py')
_prep_src = open(_prep, encoding='utf-8').read() if _os.path.exists(_prep) else ''
check('H11a prepare 脚本已补回且含校验/镜像/强制',
      _prep_src != '' and 'SHASUMS256' in _prep_src
      and 'npmmirror' in _prep_src and '--force' in _prep_src
      and 'calculate_sha256(zip_path)' in _prep_src)
_env2 = dict(_os.environ, PYTHONIOENCODING='utf-8')
_h_help = _sp.run([sys.executable, _prep, '--help'], cwd=ROOT,
                  capture_output=True, text=True, encoding='utf-8', env=_env2, timeout=90)
_h_run = _sp.run([sys.executable, _prep], cwd=ROOT,
                 capture_output=True, text=True, encoding='utf-8', env=_env2, timeout=180)
check('H11b prepare 脚本可运行且幂等跳过',
      _h_help.returncode == 0 and _h_run.returncode == 0
      and '无需重新下载' in (_h_run.stdout or ''),
      f'help={_h_help.returncode} run={_h_run.returncode}')
check('H12 build 缺失提示完整(脚本/手动/系统Node)',
      all(all(k in open(_os.path.join(ROOT, b), encoding='utf-8').read()
              for k in ('prepare_node_runtime.py', 'nodejs.org/dist', '>=18', '--mirror npmmirror'))
          for b in ('build.py', 'build_onedir.py')))

fails = [r for r in RESULTS if not r[1]]
print('\n%d/%d %s' % (len(RESULTS) - len(fails), len(RESULTS),
                      'ALL_PASS' if not fails else 'FAILURES: ' + ', '.join(f[0] for f in fails)))
sys.exit(1 if fails else 0)
