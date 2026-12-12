# -*- coding: utf-8 -*-
"""帮助页冒烟测试：帮助窗口渲染 + 中英切换后新文案均生效。

运行：python scripts/test_help_smoke.py （offscreen，无需真实显示）
覆盖：功能介绍/使用方法/注意事项三段新增内容（悬浮工具栏、自定义功能、
提醒、界面语言、字体、置顶/固定大小、识图模型配置、Skills/MCP 入口、
上下文管理、写作换行键/动画、TTS 音色语速音量、启用划词、历史操作、
Ctrl+Shift+P），以及英文模式无中文残留、切回中文正常。
注：更新信息段 UPDATE_INFO_TEXT 目前为占位文本，校验时剔除。
"""
import os
import re
import sys
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication, QLabel, QTextBrowser
from PyQt6.QtCore import QEvent

app = QApplication([])

from src.utils.i18n import set_language
from src.ui.help_window import HelpWindow

w = HelpWindow()


def all_text(win):
    parts = []
    for lab in win.findChildren(QLabel):
        parts.append(lab.text())
    for tb in win.findChildren(QTextBrowser):
        parts.append(tb.toPlainText())
    return '\n'.join(parts)


def flush_deletes():
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


zh = all_text(w)
zh_need = ['悬浮工具栏', '自定义功能', '提醒', 'Ctrl+Shift+P', '界面语言', '始终置顶',
           '固定窗口大小', '识图模型', '打开技能目录', '打开 MCP 配置', '摘要',
           '换行快捷键', '音色', '启用划词', '导出为 JSON', '字体大小']
missing = [k for k in zh_need if k not in zh]
assert not missing, f'中文缺失: {missing}'
print(f'ZH_OK ({len(zh_need)} 项新内容全部渲染)')

set_language('en', persist=False)
w.retranslate_ui()
flush_deletes()
en = all_text(w)
en_need = ['floating toolbar', 'Custom actions', 'Reminders', 'Ctrl+Shift+P',
           'UI language', 'always on top', 'fixed window size', 'vision model',
           'Open skills folder', 'Open MCP config', 'summary', 'newline key',
           'voice', 'Enable selection', 'JSON', 'font size']
missing = [k for k in en_need if k not in en]
assert not missing, f'英文缺失: {missing}'
for marker in ('是一款智能翻译助手', '首次使用', '请确保已正确配置'):
    assert marker not in en, f'英文模式仍含中文段: {marker}'
en_check = re.sub(r'哈+', '', en)  # 剔除更新信息段的占位文本
zh_chars = re.findall(r'[\u4e00-\u9fff]+', en_check)
assert not zh_chars, f'英文模式残留中文: {zh_chars[:5]}'
print(f'EN_OK ({len(en_need)} 项新内容全部渲染，无中文残留)')

set_language('zh', persist=False)
w.retranslate_ui()
flush_deletes()
zh2 = all_text(w)
assert '悬浮工具栏' in zh2
print('SWITCH_BACK_OK')
print('ALL_PASS')