# -*- coding: utf-8 -*-
"""美化批次 B（清单 5-15）：微动画补齐。"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'src' / 'ui'


def edit(path, old, new, count=1):
    p = ROOT / path if not str(path).startswith('src') else ROOT / path
    t = p.read_text(encoding='utf-8')
    assert t.count(old) == count, (path, old[:60], t.count(old))
    p.write_text(t.replace(old, new), encoding='utf-8')
    print('OK', path, old[:48].replace('\n', ' '))


# ---------------- 5 翻译窗三功能按钮选中交叉淡入 ----------------
edit('src/ui/translator_window.py', """        # 根据默认功能应用样式
        if self._default_function == 'translate':
            self._translate_btn.setStyleSheet(selected_style)
            self._polishing_btn.setStyleSheet(normal_style)
            self._summarize_btn.setStyleSheet(normal_style)
        elif self._default_function == 'polishing':
            self._translate_btn.setStyleSheet(normal_style)
            self._polishing_btn.setStyleSheet(selected_style)
            self._summarize_btn.setStyleSheet(normal_style)
        elif self._default_function == 'summarize':
            self._translate_btn.setStyleSheet(normal_style)
            self._polishing_btn.setStyleSheet(normal_style)
            self._summarize_btn.setStyleSheet(selected_style)
""", """        # 根据默认功能应用样式（120ms 颜色交叉淡入，不再瞬切）
        for _btn, _name in ((self._translate_btn, 'translate'),
                            (self._polishing_btn, 'polishing'),
                            (self._summarize_btn, 'summarize')):
            self._crossfade_function_btn(_btn, self._default_function == _name, theme)
""")

edit('src/ui/translator_window.py', """    def _execute_default_function(self):
""", """    _FN_FADE_MS = 120

    def _fn_style(self, bg, fg, bd):
        return f\"\"\"
            QPushButton {{
                background-color: {bg.name()};
                color: {fg.name()};
                border: 1px solid {bd.name()};
                border-radius: {_T.R_SMALL}px;
                padding: 0 8px;
                font-size: {_T.TYPE_BODY}px;
            }}
            QPushButton:hover {{ background-color: {bg.darker(106).name()}; }}
            QPushButton:pressed {{ background-color: {bg.darker(112).name()}; }}
            QPushButton:focus {{ border: 1px solid {bd.name()}; outline: none; }}
            QPushButton:disabled {{ background-color: {bg.name()}; color: {fg.name()}; }}
        \"\"\"

    def _crossfade_function_btn(self, btn, selected, theme):
        \"\"\"选中/未选中底色+文字色+描边色 120ms 插值过渡（中断续接）。\"\"\"
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        target = (QColor(theme['accent_color'] if selected else theme['button_bg']),
                  QColor('#ffffff' if selected else theme['text_primary']),
                  QColor(theme['accent_color'] if selected else theme['border_color']))
        cur = getattr(btn, '_fn_colors', None)
        if cur is None:
            btn._fn_colors = target
            btn.setStyleSheet(self._fn_style(*target))
            return
        old = getattr(btn, '_fn_drv', None)
        if old is not None:
            stop_driver(old)
        start = cur

        def apply(p):
            cols = tuple(QColor(int(a.red() + (b.red() - a.red()) * p),
                                int(a.green() + (b.green() - a.green()) * p),
                                int(a.blue() + (b.blue() - a.blue()) * p))
                         for a, b in zip(start, target))
            btn._fn_colors = cols
            btn.setStyleSheet(self._fn_style(*cols))

        btn._fn_drv = animate_float(btn, 0.0, 1.0, self._FN_FADE_MS, apply)

    def _execute_default_function(self):
""")

# ---------------- 14a 翻译窗流式呼吸光标 ----------------
edit('src/ui/translator_window.py', """            self._fade_scrollbar(edit_name, sb, theme,
                                 1.0 if show else 0.0,
                                 1.0 if prev_shown else 0.0)
""", """            self._fade_scrollbar(edit_name, sb, theme,
                                 1.0 if show else 0.0,
                                 1.0 if prev_shown else 0.0)
        self._sync_stream_caret()

    # ---- 流式呼吸光标（清单 14）：输出框末尾 2px 竖条，alpha 呼吸 ----
    def _sync_stream_caret(self):
        streaming = bool(getattr(self, '_scrollbar_hidden', False))
        caret = getattr(self, '_stream_caret', None)
        if not streaming:
            if caret is not None:
                self._stop_caret_breathe()
                caret.hide()
            return
        if caret is None:
            caret = QLabel(self._output_text.viewport())
            caret.setFixedWidth(2)
            caret.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._stream_caret = caret
            self._caret_alpha = 0.9
        try:
            rect = self._output_text.cursorRect(self._output_text.textCursor())
            caret.setFixedHeight(max(8, rect.height()))
            caret.move(rect.right() + 1, rect.top())
            caret.show()
            caret.raise_()
        except RuntimeError:
            return
        self._start_caret_breathe()

    def _start_caret_breathe(self):
        if getattr(self, '_caret_drv', None) is not None:
            return
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float

        def apply(a):
            self._caret_alpha = a
            c = getattr(self, '_stream_caret', None)
            if c is not None:
                col = QColor(get_theme(self._theme_style)['accent_color'])
                c.setStyleSheet(f'background-color: rgba({col.red()},{col.green()},'
                                f'{col.blue()},{a:.2f}); border: none;')

        def down():
            self._caret_drv = animate_float(self, 0.9, 0.25, 600, apply,
                                            on_finished=up)

        def up():
            if not getattr(self, '_scrollbar_hidden', False):
                self._caret_drv = None
                return
            self._caret_drv = animate_float(self, 0.25, 0.9, 600, apply,
                                            on_finished=down)

        self._caret_drv = animate_float(self, 0.9, 0.25, 600, apply,
                                        on_finished=up)

    def _stop_caret_breathe(self):
        drv = getattr(self, '_caret_drv', None)
        if drv is not None:
            try:
                from .anim_clock import stop_driver
            except ImportError:
                from src.ui.anim_clock import stop_driver
            stop_driver(drv)
            self._caret_drv = None
""")

# ---------------- 15 ⬆️ 更新按钮慢呼吸 ----------------
edit('src/ui/translator_window.py', """        self._update_available = True
        self._update_btn.show()
""", """        self._update_available = True
        self._update_btn.show()
        self._start_update_breathe()
""")
edit('src/ui/translator_window.py', """    def _on_no_update(self):
        \"\"\"无新版本\"\"\"
        self._update_available = False
        self._update_btn.hide()
""", """    def _on_no_update(self):
        \"\"\"无新版本\"\"\"
        self._update_available = False
        self._stop_update_breathe()
        self._update_btn.hide()

    def _start_update_breathe(self):
        \"\"\"⬆️ 按钮 2s 周期 ±3% 慢呼吸（克制档），点击/隐藏即停。\"\"\"
        if getattr(self, '_upd_drv', None) is not None:
            return
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        btn = self._update_btn

        def down():
            self._upd_drv = animate_float(btn, 1.0, 0.97, 1000,
                                          lambda v: setattr(btn, 'pressScale', v),
                                          on_finished=up)

        def up():
            if not btn.isVisible():
                self._upd_drv = None
                btn.pressScale = 1.0
                return
            self._upd_drv = animate_float(btn, 0.97, 1.0, 1000,
                                          lambda v: setattr(btn, 'pressScale', v),
                                          on_finished=down)

        self._upd_down = down
        down()

    def _stop_update_breathe(self):
        drv = getattr(self, '_upd_drv', None)
        if drv is not None:
            try:
                from .anim_clock import stop_driver
            except ImportError:
                from src.ui.anim_clock import stop_driver
            stop_driver(drv)
            self._upd_drv = None
        try:
            self._update_btn.pressScale = 1.0
        except RuntimeError:
            pass
""")
edit('src/ui/translator_window.py', """        self._update_btn.clicked.connect(self._on_update_clicked)
""", """        self._update_btn.clicked.connect(self._on_update_clicked)
        self._update_btn.clicked.connect(self._stop_update_breathe)
""")
print('B translator done')