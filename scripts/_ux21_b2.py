# -*- coding: utf-8 -*-
"""美化批次 B2：chat 光标呼吸/定稿落定/会话选中滑动/附件 chip 出入场/预览淡入，
设置勾选交叉淡入、测试按钮呼吸点、撤销 toast 倒计时条、tooltip 淡入淡出、首跑入场。"""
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


C = 'src/ui/chat_window.py'

# ---- 14b chat 呼吸光标 ----
edit(C, """            _se = streaming_extra.lstrip()
            content_html = (_format_content(_se) if _se else "") + "▍"
""", """            _se = streaming_extra.lstrip()
            _base = _format_content(_se) if _se else ""
            self._stream_base_html = _base
            content_html = _base + self._caret_span()
""")
edit(C, """            disp = body.lstrip()
            body_html = (_format_content(disp) if disp else "") + "▍"
""", """            disp = body.lstrip()
            self._stream_base_html = _format_content(disp) if disp else ""
            body_html = self._stream_base_html + self._caret_span()
""")
edit(C, """    def _on_chunk(self, chunk: str):
        self._stream_buffer += chunk
        self._schedule_flush()
""", """    def _on_chunk(self, chunk: str):
        self._stream_buffer += chunk
        self._start_caret_breathe()
        self._schedule_flush()
""")
edit(C, """    def _schedule_flush(self):
""", """    def _caret_span(self):
        col = QColor(get_theme()['accent_color'])
        a = getattr(self, '_caret_alpha', 0.9)
        return (f'<span style="color:rgba({col.red()},{col.green()},'
                f'{col.blue()},{a:.2f});">▍</span>')

    def _start_caret_breathe(self):
        if getattr(self, '_caret_timer', None) is not None:
            return
        import math
        import time as _time
        timer = QTimer(self)
        timer.setInterval(120)
        t0 = _time.monotonic()

        def tick():
            self._caret_alpha = 0.35 + 0.55 * (
                0.5 + 0.5 * math.sin((_time.monotonic() - t0) * 2 * math.pi / 1.2))
            lbl = getattr(self, '_stream_label', None)
            base = getattr(self, '_stream_base_html', None)
            if lbl is not None and base is not None and lbl.isVisible():
                lbl.setText(base + self._caret_span())

        timer.timeout.connect(tick)
        timer.start()
        self._caret_timer = timer

    def _stop_caret_breathe(self):
        t = getattr(self, '_caret_timer', None)
        if t is not None:
            t.stop()
            t.deleteLater()
            self._caret_timer = None

    def _settle_stream_bubble(self, label):
        \"\"\"定稿落定微动画：气泡底色 120ms 从透明淡入到常态（不改几何）。\"\"\"
        import re as _re
        try:
            from .anim_clock import animate_float
        except ImportError:
            from src.ui.anim_clock import animate_float
        base = label.styleSheet()
        m = _re.search(r'background-color:\\s*(#[0-9a-fA-F]{6})', base)
        if not m:
            return
        col = QColor(m.group(1))

        def apply(p):
            rgba = f'rgba({col.red()},{col.green()},{col.blue()},{p:.2f})'
            label.setStyleSheet(_re.sub(
                r'background-color:\\s*#[0-9a-fA-F]{6}',
                'background-color: ' + rgba, base, count=1))

        animate_float(label, 0.0, 1.0, 120, apply,
                      on_finished=lambda: label.setStyleSheet(base))

    def _schedule_flush(self):
""")
edit(C, """        session = self._store.get_session(self._current_session_id) \\
            if self._current_session_id else None
        messages = (session or {}).get('messages', [])
        last = messages[-1] if messages else None
""", """        self._stop_caret_breathe()
        session = self._store.get_session(self._current_session_id) \\
            if self._current_session_id else None
        messages = (session or {}).get('messages', [])
        last = messages[-1] if messages else None
""")
edit(C, """        label.setText(_format_content(last.get('content', '')))
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
""", """        label.setText(_format_content(last.get('content', '')))
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._settle_stream_bubble(label)
""")
edit(C, """    def _cancel_worker(self):
        worker = self._worker
        self._worker = None
        self._flush_timer.stop()
""", """    def _cancel_worker(self):
        worker = self._worker
        self._worker = None
        self._flush_timer.stop()
        self._stop_caret_breathe()
""")
edit(C, """        self._render_messages(streaming_extra=msg)

    def _cancel_worker(self):
""", """        self._stop_caret_breathe()
        self._render_messages(streaming_extra=msg)

    def _cancel_worker(self):
""")

# ---- 7 会话选中：背景淡入 + 左侧 accent 条滑动 ----
edit(C, """            #sessionList::item:selected {{ background-color: transparent; color: {item_text}; border: 1px solid {text2}; }}
""", """            #sessionList::item:selected {{ background-color: transparent; color: {item_text}; border: none; }}
""")
edit(C, """    def paint(self, painter, option, index):
        super().paint(painter, option, index)
""", """    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        # 选中态微动画：accent 淡底 + 左侧 2px 竖条滑到选中行（清单 7）
        if index.row() == getattr(self, '_sel_row', -1):
            from PyQt6.QtCore import QRectF
            th = get_theme()
            acc = QColor(th['accent_color'])
            p = getattr(self, '_sel_p', 1.0)
            bgc = QColor(acc)
            bgc.setAlphaF(0.10 * p)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bgc)
            painter.drawRoundedRect(option.rect.adjusted(2, 1, -2, -1), 6, 6)
            bar_y = getattr(self, '_bar_y', None)
            if bar_y is not None:
                painter.setClipRect(option.rect)
                painter.setBrush(acc)
                bh = 16
                painter.drawRoundedRect(
                    QRectF(option.rect.left() + 3, bar_y + (option.rect.height() - bh) / 2.0, 2, bh), 1, 1)
            painter.restore()
""")
edit(C, """        self._session_list.setItemDelegate(SessionItemDelegate(self._session_list))
""", """        self._session_list.setItemDelegate(SessionItemDelegate(self._session_list))
        self._session_list.currentRowChanged.connect(self._animate_session_selection)
""")
edit(C, """    def _delete_session(self, sid):
""", """    def _animate_session_selection(self, row):
        \"\"\"选中行背景 120ms 淡入 + 左侧 accent 条 160ms 滑过去。\"\"\"
        try:
            from .anim_clock import animate_float, stop_driver
        except ImportError:
            from src.ui.anim_clock import animate_float, stop_driver
        dlg = self._session_list.itemDelegate()
        item = self._session_list.item(row) if row >= 0 else None
        new_top = float(self._session_list.visualItemRect(item).top()) if item is not None else None
        old_top = getattr(dlg, '_bar_y', None)
        dlg._sel_row = row
        for drv in getattr(dlg, '_sel_drvs', ()):
            stop_driver(drv)
        drvs = []
        if new_top is None:
            dlg._sel_p = 0.0
            dlg._bar_y = None
            self._session_list.viewport().update()
            return
        if old_top is None:
            old_top = new_top
            dlg._sel_p = 1.0
        else:
            dlg._sel_p = 0.0
            drvs.append(animate_float(dlg, 0.0, 1.0, 120,
                                      lambda v: setattr(dlg, '_sel_p', v)))
        drvs.append(animate_float(dlg, old_top, new_top, 160,
                                  lambda v: setattr(dlg, '_bar_y', v)))
        dlg._sel_drvs = drvs
        # 每帧重绘视口（动画最长 160ms，220ms 后停刷新计时器）
        tick = QTimer(self)
        tick.setInterval(8)
        tick.timeout.connect(self._session_list.viewport().update)
        tick.start()
        QTimer.singleShot(220, lambda: (tick.stop(), tick.deleteLater()))

    def _delete_session(self, sid):
""")

# ---- 8b 气泡缩略图预览淡入 ----
edit(C, """                lab.clicked.connect(lambda im=img: ImagePreviewDialog(im, self).exec())
""", """                lab.clicked.connect(lambda im=img: exec_preview_with_fade(im, self))
""")
edit(C, """        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
        MAX_ATTACHMENTS, build_content, content_text, content_image_count,
        estimate_content_tokens, message_images, has_images_in,
        save_attachment, load_image, image_error_hint, make_attach_icon,
        BUBBLE_THUMB_MAX,
    )
except ImportError:
    from src.ui.chat_images import (
        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
""", """        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
        exec_preview_with_fade,
        MAX_ATTACHMENTS, build_content, content_text, content_image_count,
        estimate_content_tokens, message_images, has_images_in,
        save_attachment, load_image, image_error_hint, make_attach_icon,
        BUBBLE_THUMB_MAX,
    )
except ImportError:
    from src.ui.chat_images import (
        AttachmentStrip, ChatInputEdit, ThumbLabel, ImagePreviewDialog,
        exec_preview_with_fade,
""")

# ---- chat_images：chip 出入场 + 预览淡入 ----
CI = 'src/ui/chat_images.py'
edit(CI, """    def _preview(self):
        ImagePreviewDialog(self.image, self).exec()
""", """    def _preview(self):
        exec_preview_with_fade(self.image, self)
""")
edit(CI, """class ImagePreviewDialog(QDialog):
""", """def exec_preview_with_fade(image: QImage, parent=None):
    \"\"\"预览对话框 120ms 淡入（顶层窗口 windowOpacity，分数 DPI 安全）。\"\"\"
    try:
        from .anim_clock import animate_float
    except ImportError:
        from src.ui.anim_clock import animate_float
    dlg = ImagePreviewDialog(image, parent)
    dlg.setWindowOpacity(0.0)
    dlg.show()
    animate_float(dlg, 0.0, 1.0, 120, dlg.setWindowOpacity)
    return dlg.exec()


class ImagePreviewDialog(QDialog):
""")
edit(CI, """        self._layout.insertWidget(self._layout.count() - 1, chip)
        self._chips.append(chip)
        self._sync_visibility()
        return chip
""", """        self._layout.insertWidget(self._layout.count() - 1, chip)
        self._chips.append(chip)
        self._sync_visibility()
        self._grow_chip(chip)
        return chip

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
edit(CI, """        if chip in self._chips:
            self._chips.remove(chip)
            self._layout.removeWidget(chip)
            chip.deleteLater()
            self._sync_visibility()
""", """        if chip in self._chips:
            self._chips.remove(chip)
            self._sync_visibility()

            def finish():
                self._layout.removeWidget(chip)
                chip.deleteLater()

            self._shrink_chip(chip, finish)
""")
edit(CI, """from PyQt6.QtCore import pyqtSignal, Qt, QSize
""", """from PyQt6.QtCore import pyqtSignal, Qt, QSize, QEasingCurve
""")

# ---- 9 设置/提醒勾选图标交叉淡入 ----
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

# ---- 10 测试按钮 / 生成短文 呼吸点 ----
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

# ---- 11 撤销 toast 倒计时进度条 ----
edit('src/ui/toast.py', """        self.adjustSize()

        _T.apply_shadow(self, _T.get_theme(), 'low')

    def _on_undo(self):
""", """        self.adjustSize()

        _T.apply_shadow(self, _T.get_theme(), 'low')

        # 剩余时间可视化：底部 2px 进度条 6s 线性收缩（清单 11）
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

# ---- 12 tooltip 淡入淡出 ----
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

# ---- 13 首跑小窗入场 ----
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
print('B2 DONE')