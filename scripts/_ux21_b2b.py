# -*- coding: utf-8 -*-
"""美化批次 B2 续：chip 出入场 / 勾选交叉淡入 / 呼吸点 / 倒计时条 / tooltip 淡入淡出 / 首跑入场。"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]


def edit(path, old, new, count=1):
    p = ROOT / path
    t = p.read_text(encoding='utf-8')
    assert t.count(old) == count, (path, old[:70], t.count(old))
    p.write_text(t.replace(old, new), encoding='utf-8')
    print('OK', path, old[:44].replace('\n', ' '))


CI = 'src/ui/chat_images.py'
edit(CI, "from PyQt6.QtCore import Qt, QSize, pyqtSignal, QBuffer, QByteArray, QIODevice\n",
     "from PyQt6.QtCore import Qt, QSize, pyqtSignal, QBuffer, QByteArray, QIODevice, QEasingCurve\n")
edit(CI, """        self._chips.append(chip)
        self._lay.insertWidget(self._lay.count() - 1, chip)
        self.setVisible(True)
        self.changed.emit()
        return True
""", """        self._chips.append(chip)
        self._lay.insertWidget(self._lay.count() - 1, chip)
        self.setVisible(True)
        self.changed.emit()
        self._grow_chip(chip)
        return True

    def _grow_chip(self, chip):
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        old = getattr(chip, '_grow_drv', None)
        if old is not None:
            stop_driver(old)
        chip.setFixedSize(12, 12)

        def apply(v):
            s = int(round(v))
            chip.setFixedSize(s, s)

        chip._grow_drv = animate_float(chip, 12.0, float(THUMB_SIDE), 120, apply,
                                       easing=QEasingCurve.Type.OutCubic)

    def _shrink_chip(self, chip, on_done):
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float

        def apply(v):
            s = max(1, int(round(v)))
            chip.setFixedSize(s, s)

        animate_float(chip, float(THUMB_SIDE), 1.0, 120, apply,
                      easing=QEasingCurve.Type.InQuad, on_finished=on_done)
""")
edit(CI, """    def _remove_chip(self, chip):
        if chip in self._chips:
            self._chips.remove(chip)
            self._lay.removeWidget(chip)
            chip.deleteLater()
            self.setVisible(bool(self._chips))
            self.changed.emit()
""", """    def _remove_chip(self, chip):
        if chip in self._chips:
            self._chips.remove(chip)
            self.setVisible(bool(self._chips))
            self.changed.emit()

            def finish():
                self._lay.removeWidget(chip)
                chip.deleteLater()

            self._shrink_chip(chip, finish)
""")

edit('src/main.py', """        sender = self.sender()
        if sender and hasattr(self, '_cached_check_icon'):
            sender.setIcon(self._cached_check_icon if checked else self._cached_uncheck_icon)
""", """        sender = self.sender()
        if sender and hasattr(self, '_cached_check_icon'):
            try:
                from .ui.icon_flash import crossfade_icon
            except ImportError:
                from src.ui.icon_flash import crossfade_icon
            crossfade_icon(sender, sender.icon(),
                           self._cached_check_icon if checked else self._cached_uncheck_icon)
""")
for btn in ('_api_test_btn', '_vision_test_btn', '_chat_api_test_btn'):
    edit('src/main.py', f"        self.{btn}.setText(t('测试中…'))\n",
         "        try:\n"
         "            from .ui.busy import start_busy_dots\n"
         "        except ImportError:\n"
         "            from src.ui.busy import start_busy_dots\n"
         f"        start_busy_dots(self.{btn}, t('测试中'))\n")
    edit('src/main.py', f"        self.{btn}.setText(t('测试连接'))\n",
         f"        _stop = getattr(self.{btn}, '_busy_dots_stop', None)\n"
         "        if _stop:\n"
         "            _stop()\n"
         f"        self.{btn}.setText(t('测试连接'))\n")
edit('src/ui/reminder_window.py', """        theme = get_theme(self._theme_style)
        check_widget.setIcon(self._check_icon(theme, bool(checked)))
        self._persist()
""", """        theme = get_theme(self._theme_style)
        try:
            from .icon_flash import crossfade_icon
        except ImportError:
            from src.ui.icon_flash import crossfade_icon
        crossfade_icon(check_widget, check_widget.icon(),
                       self._check_icon(theme, bool(checked)))
        self._persist()
""")
edit('src/ui/vocabulary_window.py', """    def _set_big_bang_busy(self, busy: bool) -> None:
        self._bb_go_btn.setEnabled(not busy)
""", """    def _set_big_bang_busy(self, busy: bool) -> None:
        try:
            from .busy import start_busy_dots
        except ImportError:
            from src.ui.busy import start_busy_dots
        if busy:
            start_busy_dots(self._bb_go_btn, t('生成中'))
        else:
            _stop = getattr(self._bb_go_btn, '_busy_dots_stop', None)
            if _stop:
                _stop()
            self._bb_go_btn.setText(t('生成短文'))
        self._bb_go_btn.setEnabled(not busy)
""")
edit('src/ui/toast.py', """        self.adjustSize()

        _T.apply_shadow(self, _T.get_theme(), 'low')

    def _on_undo(self):
""", """        self.adjustSize()

        _T.apply_shadow(self, _T.get_theme(), 'low')

        # 剩余时间可视化：底部 2px 进度条线性收缩（清单 11）
        self._prog = QFrame(self._container)
        self._prog.setFixedHeight(2)
        self._prog.setStyleSheet(
            f"background-color: {theme['accent_color']}; border: none;")
        self._prog.move(1, self._container.height() - 3)
        full_w = max(1, self._container.width() - 2)
        self._prog.setFixedWidth(full_w)
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        self._prog_drv = animate_float(
            self, 1.0, 0.0, auto_close_ms,
            lambda p: self._prog.setFixedWidth(max(1, int(full_w * p))))

    def _stop_prog(self):
        drv = getattr(self, '_prog_drv', None)
        if drv is not None:
            try:
                from .anim_clock import stop_driver
            except ImportError:
                from src.ui.anim_clock import stop_driver
            stop_driver(drv)
            self._prog_drv = None

    def _fade_out(self):
        self._stop_prog()
        super()._fade_out()

    def _on_undo(self):
        self._stop_prog()
""")
CT = 'src/ui/custom_tooltip.py'
edit(CT, """        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
""", """        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._fade_drv = None
""")
edit(CT, """        tip._restart_hide_timer()
        tip.show()
        tip.raise_()
""", """        tip._restart_hide_timer()
        tip.show()
        tip.raise_()
        tip._fade_in()
""")
edit(CT, """    @classmethod
    def hide_tip(cls) -> None:
        if cls._instance is not None and cls._instance.isVisible():
            cls._instance.hide()
""", """    @classmethod
    def hide_tip(cls) -> None:
        if cls._instance is not None and cls._instance.isVisible():
            cls._instance._fade_out()

    def _fade_in(self) -> None:
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        if self._fade_drv is not None:
            stop_driver(self._fade_drv)
        self._fade_drv = animate_float(self, self.windowOpacity(), 1.0, 90,
                                       self.setWindowOpacity)

    def _fade_out(self) -> None:
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        if self._fade_drv is not None:
            stop_driver(self._fade_drv)

        def done():
            self._fade_drv = None
            self.hide()
            self.setWindowOpacity(1.0)

        self._fade_drv = animate_float(self, self.windowOpacity(), 0.0, 90,
                                       self.setWindowOpacity, on_finished=done)
""")
edit('src/ui/first_run_language.py', """        layout.addStretch(1)

    def _pick(self, lang: str):
""", """        layout.addStretch(1)
        try:
            from .entrance import install_entrance
        except ImportError:
            from src.ui.entrance import install_entrance
        install_entrance(self)

    def _pick(self, lang: str):
""")
print('B2b DONE')