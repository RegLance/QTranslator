# -*- coding: utf-8 -*-
"""AI 对话发图片回归：附件链路 / 多模态组装 / 识图路由 / 存储清理 / 上下文估算 / i18n。

运行：.venv\\Scripts\\python.exe scripts\\test_chat_images.py
（offscreen 平台；ChatWorker 被替换为不联网的假线程，绝不发真实请求；
 存储与配置全部指向临时目录，不碰用户真实数据。）
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)
sys.stdout.reconfigure(encoding="utf-8")

from PyQt6.QtWidgets import QApplication, QLabel, QScrollArea
from PyQt6.QtCore import QMimeData, QUrl, Qt, QPoint, QEvent
from PyQt6.QtGui import QImage, QColor, QKeyEvent

app = QApplication([])

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def pump(ms=60):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        # processEvents 默认不派发 DeferredDelete：不补这一句，deleteLater
        # 的旧控件会一直挂在父控件下被 findChildren 数到（真实事件循环会派发）
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        time.sleep(0.002)


# ---- 隔离：临时 app_dir + 内存配置（不写用户 config.yaml） ----
from src.config import get_config
import src.core.chat_store as cs

cfg = get_config()
_TMP = Path(tempfile.mkdtemp(prefix="qt_chat_img_"))
cfg._app_dir = _TMP
cs._store_instance = None

from src.ui import chat_window as cw
from src.ui.chat_images import (
    MAX_ATTACHMENTS, MAX_SIDE, IMAGE_TOKEN_COST, normalize_image, save_attachment,
    load_image, data_url, delete_attachments, attachment_abspath, build_content,
    content_text, content_image_count, estimate_content_tokens, message_images,
    has_images_in, image_error_hint, ChatInputEdit, ThumbLabel, AttachmentStrip,
)
from src.utils.i18n_en import EN


def solid_img(w=900, h=600, alpha=False):
    fmt = QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32
    im = QImage(w, h, fmt)
    im.fill(QColor(200, 60, 60, 128 if alpha else 255))
    return im


# ================= 1. 图片规范化 =================
big = solid_img(3000, 1500)
norm = normalize_image(big)
check("N1 超大图压缩到最长边上限", norm is not None and
      max(QImage.fromData(norm[0]).width(), QImage.fromData(norm[0]).height()) <= MAX_SIDE,
      f"{QImage.fromData(norm[0]).width()}x{QImage.fromData(norm[0]).height()}")
check("N2 不透明图走 JPEG", norm[1] == ".jpg", norm[1])
a = normalize_image(solid_img(400, 300, alpha=True))
check("N3 透明图走 PNG", a is not None and a[1] == ".png", a[1] if a else "None")
check("N4 空图返回 None", normalize_image(QImage()) is None)

# ================= 2. 落盘 / 读取 / 安全 =================
rel = save_attachment(norm[0], norm[1])
check("S1 附件落盘返回相对路径", bool(rel) and rel.startswith("chat_images/"), str(rel))
check("S2 读回图片有效", load_image(rel) is not None)
du = data_url(rel)
check("S3 data URL 前缀正确", du.startswith("data:image/jpeg;base64,"), du[:32])
check("S4 越界路径被拒绝", attachment_abspath("../config.yaml") is None and
      attachment_abspath("chat_images/../../x.png") is None)
check("S5 不存在的附件返回 None", load_image("chat_images/nope.png") is None and
      data_url("chat_images/nope.png") is None)

# ================= 3. 多模态组装 =================
c_text = build_content("你好", [])
check("C1 无图返回纯字符串", isinstance(c_text, str) and c_text == "你好")
c_mix = build_content("描述这张图", [rel])
check("C2 有图返回 parts", isinstance(c_mix, list) and len(c_mix) == 2 and
      c_mix[0]["type"] == "text" and c_mix[1]["type"] == "image_url")
c_only = build_content("", [rel])
check("C3 纯图片消息只有 image_url", isinstance(c_only, list) and len(c_only) == 1 and
      c_only[0]["type"] == "image_url")
check("C4 附件丢失时退回文本", build_content("x", ["chat_images/nope.png"]) == "x")
check("C5 content_text 只取文本段", content_text(c_mix) == "描述这张图")
check("C6 图片计数", content_image_count(c_mix) == 1 and content_image_count("x") == 0)

# ================= 4. 上下文估算（base64 不当文本） =================
tok = estimate_content_tokens(c_mix, lambda s: len(s))
check("T1 图片按固定成本估算", tok == IMAGE_TOKEN_COST + len("描述这张图"), str(tok))
api_tok = cw._estimate_api_tokens([{"role": "user", "content": c_mix}])
check("T2 API 预算不被 base64 撑爆", api_tok < IMAGE_TOKEN_COST + 200, str(api_tok))
check("T3 has_images_in 识别带图历史", has_images_in([{"content": c_mix}]) and
      not has_images_in([{"content": "纯文本"}]))

# ================= 5. 错误提示 =================
check("E1 图片类错误给排查建议", bool(image_error_hint("Invalid content type: image_url")))
check("E2 普通错误不加图片提示", image_error_hint("rate limit exceeded") == "")

# ================= 6. 存储层 =================
store = cs.get_chat_store()
s = store.create_session()
sid = s["id"]
store.append_message(sid, "user", "", images=[rel])
msgs = store.get_session(sid)["messages"]
check("D1 图片路径随消息持久化", msgs[-1].get("images") == [rel])
check("D2 纯图片消息标题用 [图片]", store.get_session(sid)["title"] == "[图片]",
      store.get_session(sid)["title"])
ctx = store.get_context_messages(sid)
check("D3 纯图片消息不被上下文过滤掉", len(ctx) == 1 and ctx[0].get("images") == [rel])
rel2 = save_attachment(a[0], a[1])
store.append_message(sid, "user", "第二张", images=[rel2])
store.append_message(sid, "assistant", "好的")
store.truncate_messages(sid, 1)
check("D4 回退清理被丢弃消息的图片", not (cfg.app_dir / rel2).exists() and
      (cfg.app_dir / rel).exists())
store.clear_messages(sid)
check("D5 清空上下文清理图片", not (cfg.app_dir / rel).exists())
rel3 = save_attachment(norm[0], norm[1])
store.append_message(sid, "user", "x", images=[rel3])
store.delete_session(sid)
check("D6 删除会话清理图片", not (cfg.app_dir / rel3).exists())

# ================= 7. 假 worker（不联网） =================
class FakeWorker(cw.ChatWorker):
    made = []

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        FakeWorker.made.append(self)

    def start(self, *a, **k):
        pass  # 不启动线程、不发请求

    def run(self):
        pass


cw.ChatWorker = FakeWorker

win = cw.ChatWindow()
win.show()
pump(120)
check("W1 输入框支持图片粘贴/拖拽", isinstance(win._input_edit, ChatInputEdit) and
      win._input_edit.acceptDrops())
check("W2 附件条初始隐藏", win._attach_strip.isHidden())
check("W3 附件按钮存在", win._attach_btn is not None and win._attach_btn.width() == 30)

# 粘贴路径
md = QMimeData()
md.setImageData(solid_img(320, 200))
win._input_edit.insertFromMimeData(md)
pump(40)
check("W4 Ctrl+V 图片进附件条", win._attach_strip.count() == 1 and
      not win._attach_strip.isHidden())
check("W5 粘贴图片不插入富文本", win._input_edit.toPlainText() == "")

# 拖拽文件路径
png_path = _TMP / "drop_test.png"
solid_img(200, 120).save(str(png_path), "PNG")
md2 = QMimeData()
md2.setUrls([QUrl.fromLocalFile(str(png_path))])
check("W6 图片文件可被接受", win._input_edit.canInsertFromMimeData(md2))
win._input_edit.insertFromMimeData(md2)
pump(40)
check("W7 拖拽图片文件进附件条", win._attach_strip.count() == 2)

# 上限与移除
for _ in range(8):
    win._attach_image(solid_img(60, 40))
check("W8 附件数量上限", win._attach_strip.count() == MAX_ATTACHMENTS,
      str(win._attach_strip.count()))
chip = win._attach_strip._chips[0]
win._attach_strip._remove_chip(chip)
check("W9 单张移除", win._attach_strip.count() == MAX_ATTACHMENTS - 1)
win._attach_strip.clear()
check("W10 清空附件条", win._attach_strip.count() == 0 and win._attach_strip.isHidden())
win._attach_image(solid_img(80, 60))
win._on_new_session()
pump(40)
check("W11 切会话丢弃未发送附件", win._attach_strip.count() == 0)

# ================= 8. 发送（纯图片，无正文） =================
win._attach_image(solid_img(500, 300))
win._input_edit.clear()
win.send_message()
pump(80)
sess = win._store.get_session(win._current_session_id)
user_msgs = [m for m in sess["messages"] if m["role"] == "user"]
check("F1 纯图片可发送", len(user_msgs) == 1 and bool(user_msgs[0].get("images")))
check("F2 发送后附件条清空", win._attach_strip.count() == 0)
w = FakeWorker.made[-1]
hist = w._history
check("F3 历史组装为多模态 parts", isinstance(hist[-1]["content"], list) and
      any(p.get("type") == "image_url" for p in hist[-1]["content"]))
check("F4 图片文件已落盘", (cfg.app_dir / user_msgs[0]["images"][0]).exists())

# 完成 → 气泡渲染缩略图
win._on_finished("看到了，一只红色的图。", "")
pump(80)
thumbs = win.findChildren(ThumbLabel)
check("F5 用户气泡渲染图片缩略图", len(thumbs) >= 1, str(len(thumbs)))
check("F6 助手回复正常落库",
      win._store.get_session(win._current_session_id)["messages"][-1]["content"]
      == "看到了，一只红色的图。")

# ================= 9. 模型路由：只走 AI 对话配置 =================
cfg._config.setdefault("vision", {})
cfg._config["vision"].update({"use_shared_model": False,
                              "base_url": "https://vision.example/v1",
                              "api_key": "vk", "model": "qwen-vl-plus", "timeout": 60})
chat_model = (cfg.get("translator.model") if cfg.get("chat.use_shared_api", True)
              else (cfg.get("chat.model") or cfg.get("translator.model")))
win._attach_image(solid_img(300, 200))
win.send_message("这是什么")
pump(60)
w2 = FakeWorker.made[-1]
check("R1 带图请求仍走对话配置模型", w2._model == chat_model, w2._model)
check("R2 不借用识图 base_url",
      w2._client_kwargs["base_url"] != "https://vision.example/v1")
win._on_finished("红色图片", "")
pump(40)
check("R3 路由开关配置已下线",
      "images_use_vision" not in cfg._get_default_config()["chat"])
check("R4 无 _resolve_vision_api 残留", not hasattr(win, "_resolve_vision_api"))
hint = image_error_hint("Invalid content type: image_url")
check("R5 报错提示指向对话模型而非识图配置",
      "AI 对话" in hint and "识图翻译 API" not in hint)

# ================= 10. 摘要压缩不带 base64 =================
class _FakeCompletions:
    def __init__(self):
        self.last = None

    def create(self, **kw):
        self.last = kw

        class _M:
            content = "摘要文本"

        class _C:
            message = _M()

        class _R:
            choices = [_C()]
        return _R()


class _FakeClient:
    def __init__(self):
        self.chat = type("X", (), {})()
        self.chat.completions = _FakeCompletions()


relx = save_attachment(norm[0], norm[1])
histx = [{"role": "user", "content": build_content("描述这张图", [relx])},
         {"role": "assistant", "content": "红色"}]
wx = FakeWorker("sid", "sys", histx, "", 0, "m", {}, 32768)
fc = _FakeClient()
out = wx._summarize(fc, "", histx)
prompt = fc.chat.completions.last["messages"][1]["content"]
check("M1 摘要请求不含 base64", "base64" not in prompt and len(prompt) < 500,
      str(len(prompt)))
check("M2 摘要用 [图片 N 张] 标记", "[图片 1 张]" in prompt)
check("M3 摘要正常返回", out == "摘要文本")

# 压缩切分点估算同样不被 base64 干扰
check("M4 切分预算按图片固定成本", cw._estimate_api_tokens(
    [{"role": "user", "content": build_content("x", [relx])}]) < IMAGE_TOKEN_COST + 100)

# ================= 11. 设置项 / 配置默认 =================
from src.main import SettingsDialog
dlg = SettingsDialog()
check("P1 设置页无识图路由勾选", not hasattr(dlg, "_chat_images_vision_check"))
src_main = Path(_ROOT, "src", "main.py").read_text(encoding="utf-8")
check("P2 设置保存/读取无路由键残留", "images_use_vision" not in src_main)
dlg.close()

# ================= 12. i18n / 文档同步 =================
import re
ci_src = Path(_ROOT, "src", "ui", "chat_images.py").read_text(encoding="utf-8")
keys = set(re.findall(r"(?<![A-Za-z_])t\('([^']+)'\)", ci_src))
missing = [k for k in keys if k not in EN]
check("I1 chat_images 文案全有英文键", not missing, str(missing))
new_keys = ['[图片]', '[图片 {0} 张]', '已添加 {0} 张图片（最多 {1} 张）',
            '剪贴板里没有图片', '选择图片文件…', '截图',
            '添加图片（也可 Ctrl+V 粘贴或拖拽图片文件）', '最多同时发送 {0} 张图片',
            '图片无效，无法添加', '粘贴剪贴板图片', '选择图片',
            '图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;所有文件 (*)',
            '[图片保存失败，请重试]']
check("I2 对话窗新增文案有英文键", all(k in EN for k in new_keys),
      str([k for k in new_keys if k not in EN]))
help_src = Path(_ROOT, "src", "ui", "help_window.py").read_text(encoding="utf-8")
check("I3 帮助中文已写发图片", "发图片：Ctrl+V" in help_src)
check("I4 帮助英文 giant key 已同步", "Send images: Ctrl+V" in EN.get(
      next(k for k in EN if k.startswith("\n1. 首次使用")), ""))
check("I5 更新说明中英已加图片条目",
      "AI 对话支持发送图片" in Path(_ROOT, "src", "config.py").read_text(encoding="utf-8")
      and "AI Chat can send images" in str(EN.get(
          next(k for k in EN if k.startswith("v2.2.0")), "")))

# ================= 13. 会话选中焦点 / 慢响应等待指示 =================
win.show_window()
pump(120)
_sl = win._session_list
_dlg = _sl.itemDelegate()
check("N11a 进入窗口会话项有选中态", _sl.currentRow() >= 0
      and getattr(_dlg, '_sel_row', None) == _sl.currentRow(),
      f"cur={_sl.currentRow()} sel={getattr(_dlg, '_sel_row', None)}")
win._on_new_session()
pump(80)
check("N11b 新建会话后选中落在新会话", _sl.currentRow() == 0
      and getattr(_dlg, '_sel_row', None) == 0
      and _sl.item(0).data(Qt.ItemDataRole.UserRole) == win._current_session_id)
_cur_before = _sl.currentRow()
win._reload_session_list()
pump(80)
check("N11c 重刷列表不丢选中", _sl.currentRow() == _cur_before
      and getattr(_dlg, '_sel_row', None) == _cur_before)


class _RunningWorker(FakeWorker):
    def isRunning(self):
        return True


win._worker = _RunningWorker('s', '', [], '', 0, 'm', {}, 1000)
win._pending_t0 = time.monotonic() - 5
win._pending_timer.start()
win._stream_buffer = ""
win._reasoning_buffer = ""
win._render_messages()
pump(60)
_lab = win._stream_label
check("N12a 无 chunk 时显示正在思考+秒数", _lab is not None and _lab.isVisible()
      and '正在思考' in _lab.text() and '5s' in _lab.text(),
      _lab.text() if _lab else 'no label')
win._stream_buffer = '你好'
win._update_stream_display()
pump(60)
check("N12b 首个 chunk 后等待指示退场", not win._pending_timer.isActive()
      and win._stream_label is not None
      and '正在思考' not in win._stream_label.text())
win._pending_timer.start()
win._cancel_worker()
check("N12c 取消/结束停等待表", not win._pending_timer.isActive())
check("I6 正在思考文案有英文键", EN.get('正在思考…') == 'Thinking…')
win._worker = None
win._stream_buffer = ""
win._reasoning_buffer = ""
win._render_messages()
pump(40)

# ================= 14. P0：停止生成 / 代码复制 / 回底浮标 / 时间分隔 =================
import re as _re
from datetime import datetime as _dt, timedelta as _td

win.resize(760, 520)
pump(80)
_sid = win._current_session_id
_store = win._store

# --- N13 停止生成 ---
win._worker = _RunningWorker('s', '', [], '', 0, 'm', {}, 1000)
win._set_send_enabled(False)
check("N13a 生成期发送键变停止且可点", win._send_btn.isEnabled()
      and getattr(win, '_send_is_stop', False)
      and win._send_btn.toolTip() == cw.t('停止生成')
      and not win._attach_btn.isEnabled())
_store.append_message(_sid, 'assistant', '')  # 流式占位
win._stream_buffer = '部分回答'
win._reasoning_buffer = ''
win._on_send_clicked()
pump(120)
_msgs = _store.get_session(_sid)['messages']
check("N13b 停止保留已生成部分", win._worker is None
      and not getattr(win, '_send_is_stop', True)
      and _msgs[-1]['role'] == 'assistant' and _msgs[-1]['content'] == '部分回答',
      f"last={_msgs[-1].get('content')!r}")
win._worker = _RunningWorker('s', '', [], '', 0, 'm', {}, 1000)
win._set_send_enabled(False)
_store.append_message(_sid, 'assistant', '')
win._stream_buffer = ''
QApplication.sendEvent(win._input_edit, QKeyEvent(
    QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
pump(120)
check("N13c 输入框 Esc 停止生成", win._worker is None
      and not getattr(win, '_send_is_stop', True))

# --- N14 代码块复制 ---
_html = cw._format_content('```python\nprint(1)\n```')
check("N14a 代码块带复制锚点", 'copycode:' in _html and cw.t('复制代码') in _html)
check("N14b 流式期不留死链接",
      'copycode:' not in cw._format_content('```\nx\n```', code_copy=False))
_row, _lab = win._make_bubble('assistant', '```python\nprint(1)\n```')
_href = _re.search(r'href="(copycode:[^"]+)"', _lab.text()).group(1)
QApplication.clipboard().setText('')
_lab.linkActivated.emit(_href)
pump(60)
check("N14c 点击锚点复制代码本体", QApplication.clipboard().text() == 'print(1)',
      repr(QApplication.clipboard().text()))
_row.deleteLater()

# --- N15 回到底部浮标 + 自动跟随开关 ---
for _i in range(24):
    _store.append_message(_sid, 'user' if _i % 2 == 0 else 'assistant',
                          f'第{_i}条 ' + '内容' * 40)
win._render_messages()
pump(120)
_bar = win._message_scroll.verticalScrollBar()
check("N15-pre 长对话可滚动", _bar.maximum() > 0, f"max={_bar.maximum()}")
_bar.setValue(0)
pump(80)
check("N15a 离开底部显示回底浮标", win._jump_btn.isVisible())
win._jump_to_bottom()
pump(400)
check("N15b 点击浮标平滑回底并隐藏", _bar.value() >= _bar.maximum() - 2
      and not win._jump_btn.isVisible(),
      f"val={_bar.value()} max={_bar.maximum()}")
win._follow_btn.setChecked(False)
pump(60)
check("N15c 跟随开关持久化", win._config.get('chat.auto_follow') is False)
_bar.setValue(0)
pump(60)
win._worker = _RunningWorker('s', '', [], '', 0, 'm', {}, 1000)
_v0 = _bar.value()
_bar.rangeChanged.emit(0, _bar.maximum())
pump(120)
check("N15d 关闭跟随后内容长高不滚", _bar.value() == _v0,
      f"v0={_v0} now={_bar.value()}")
win._follow_btn.setChecked(True)
pump(60)
_bar.rangeChanged.emit(0, _bar.maximum())
pump(300)
check("N15e 开启跟随恢复追底", _bar.value() >= _bar.maximum() - 2)
win._cancel_worker()
pump(80)

# --- N16 时间分隔 ---
_sid2 = _store.create_session()['id']
win._select_session(_sid2)
pump(80)
_t0 = int((_dt.now() - _td(hours=5)).timestamp() * 1000)
_seq = [('user', _t0), ('assistant', _t0 + 30 * 60000),
        ('user', _t0 + 3 * 3600000), ('assistant', _t0 + 3 * 3600000 + 60000)]
for _role, _ts in _seq:
    _store.append_message(_sid2, _role, 'x')
    _store.get_session(_sid2)['messages'][-1]['ts'] = _ts
win._render_messages()
pump(100)
_seps = [w for w in (win._message_layout.itemAt(i).widget()
         for i in range(win._message_layout.count()))
         if isinstance(w, QLabel) and w.objectName() == 'msgTimeSep']
check("N16a 首条/间隔>1h 插时间分隔", len(_seps) == 2, f"seps={len(_seps)}")
check("N16b 同日近邻不插分隔", all(':' in s.text() for s in _seps))
# 旧消息无 ts：不插分隔
_sid3 = _store.create_session()['id']
win._select_session(_sid3)
pump(60)
_store.append_message(_sid3, 'user', '旧消息')
_store.get_session(_sid3)['messages'][-1].pop('ts', None)
win._render_messages()
pump(80)
_seps3 = [w for w in (win._message_layout.itemAt(i).widget()
          for i in range(win._message_layout.count()))
          if isinstance(w, QLabel) and w.objectName() == 'msgTimeSep']
check("N16c 无 ts 旧消息不插分隔", len(_seps3) == 0)
check("I7 P0 新文案英文键齐全", all(EN.get(k) for k in (
    '停止生成', '复制代码', '代码已复制', '回到底部', '跟随', '昨天', '回到最新消息')))

# --- N17 切会话不取消生成：后台继续 + 切回接管 ---
_sidA = _store.create_session()['id']
_sidB = _store.create_session()['id']
win._select_session(_sidA)
pump(60)
_store.append_message(_sidA, 'user', '问A')
_store.append_message(_sidA, 'assistant', '')  # 流式占位
wA = _RunningWorker(_sidA, '', [], '', 0, 'm', {}, 1000)
wA.chunk.connect(win._on_chunk)
wA.finished_ok.connect(win._on_finished)
win._worker = wA
win._current_session_id = _sidA
win._set_send_enabled(False)
win._stream_buffer = '前半'
win._reasoning_buffer = ''
win._select_session(_sidB)   # 切走
pump(60)
check("N17a 切走不取消worker", (not wA._cancelled)
      and win._bg_workers.get(_sidA) is wA)
check("N17b 切走清空当前流缓冲", win._stream_buffer == '' and win._worker is None)
wA.chunk.emit('后半')        # 后台期间继续产出
pump(40)
check("N17c 后台chunk累积到原会话", win._bg_text.get(_sidA) == '前半后半',
      repr(win._bg_text.get(_sidA)))
win._select_session(_sidA)   # 切回
pump(60)
check("N17d 切回接管worker继续", win._worker is wA
      and win._stream_buffer == '前半后半')
check("N17e 切回仍生成态", getattr(win, '_send_is_stop', False))
wA.finished_ok.emit('前半后半完整', '')
pump(60)
_msgsA = _store.get_session(_sidA)['messages']
check("N17f 完成定稿到原会话", _msgsA[-1]['role'] == 'assistant'
      and _msgsA[-1]['content'] == '前半后半完整', repr(_msgsA[-1].get('content')))
check("N17g 完成后清理bg恢复空闲", _sidA not in win._bg_workers
      and not getattr(win, '_send_is_stop', True))

# --- N18 重建消息视图先停追底动画（不挂已删除的滚动条） ---
win._follow_main_eased(10)
check("N18a 追底动画启动", win._main_follow_driver is not None)
win._render_messages()
pump(150)   # 若未取消，动画回调会访问已删除滚动条抛 RuntimeError
check("N18b 重建即取消追底动画", win._main_follow_driver is None
      and win._reason_follow_driver is None)

# --- N19 主滚动条加宽 + 复制代码有可见反馈 ---
from urllib.parse import quote as _quote
from src.ui.toast import SimpleToastWidget as _STW
QApplication.clipboard().setText('')
win._on_bubble_link('copycode:' + _quote('print(1)'))
pump(40)
check("N19a 复制代码写入剪贴板", QApplication.clipboard().text() == 'print(1)')
check("N19b 复制成功Toast可见", any(isinstance(w, _STW) and w.isVisible()
                                  for w in QApplication.topLevelWidgets()))
check("N19c 主滚动条加宽到12", win._message_scroll.verticalScrollBar().width() >= 12,
      win._message_scroll.verticalScrollBar().width())

# --- N20 复制锚点无焦点框/无选中高亮 + 滚动条圆角 ---
_l2 = QLabel()
win._enable_code_links(_l2)
check("N20a 气泡label不拿焦点(无虚线框)",
      _l2.focusPolicy() == Qt.FocusPolicy.NoFocus)
_l2.setText('<a href="copycode:x">复制代码</a>')
_l2.setSelection(0, 4)
_l2.linkActivated.emit('copycode:x')
pump(40)
check("N20b 点击后清除选中高亮", not _l2.hasSelectedText())
check("N20c 主滚动条圆角轨道+把手",
      'border-radius' in win._message_scroll.styleSheet()
      and 'border-radius' in win._message_scroll.verticalScrollBar().styleSheet())
_l2.deleteLater()

# --- N21 点击复制锚点就地变绿「代码已复制」并还原 ---
_l3 = QLabel()
win._enable_code_links(_l3)
_orig3 = '<a href="copycode:z" style="color:#007AFF;">复制代码</a>'
_l3.setText(_orig3)
win._send_is_stop = False
_l3.linkActivated.emit('copycode:z')
pump(40)
check("N21a 锚点就地变已复制+绿", '代码已复制' in _l3.text()
      and '#1a7f37' in _l3.text(), _l3.text())
pump(1400)
check("N21b 1.2s后还原原文", _l3.text() == _orig3, _l3.text())
_l3.deleteLater()

# --- O1 会话置顶/手动排序（隔离临时存储，不碰真实数据） ---
import tempfile as _tf
from src.core.chat_store import ChatStore as _CS
_st = _CS()
_st._path = Path(_tf.mkdtemp()) / "s.json"
_st._sessions = []
_st._save()
_sa = _st.create_session("Alpha"); _sb = _st.create_session("Beta"); _sc = _st.create_session("Gamma")
check("O1a 新会话在非置顶组最前", _st.list_sessions()[0]['id'] == _sc['id'])
_st.set_session_pinned(_sb['id'], True)
check("O1b 置顶排第一", _st.list_sessions()[0]['id'] == _sb['id'])
_st.set_session_pinned(_sb['id'], False)
_st.reorder_sessions([_sa['id'], _sc['id'], _sb['id']])
check("O1c 拖拽顺序持久化",
      [s['id'] for s in _st.list_sessions()] == [_sa['id'], _sc['id'], _sb['id']])

# --- O2 会话搜索过滤 + 过滤态禁拖拽 ---
_n_before = win._session_list.count()
win._session_search.setText("zzz_no_match_zzz")
check("O2a 搜索过滤生效", win._session_list.count() == 0)
check("O2b 过滤态禁用拖拽", not win._session_list.dragEnabled())
win._session_search.setText("")
check("O2c 清空恢复全量+可拖拽",
      win._session_list.count() == _n_before and win._session_list.dragEnabled())

# --- O3 高亮移动即切换右侧会话 ---
_ids = [win._session_list.item(i).data(Qt.ItemDataRole.UserRole)
        for i in range(win._session_list.count())]
if len(_ids) >= 2:
    _orig_sid = win._current_session_id
    _other = next(s for s in _ids if s != _orig_sid)
    _row = _ids.index(_other)
    win._session_list.setCurrentItem(win._session_list.item(_row))
    check("O3a 高亮切换同步右侧", win._current_session_id == _other)
    _back = _ids.index(_orig_sid)
    win._session_list.setCurrentItem(win._session_list.item(_back))
else:
    check("O3a 高亮切换同步右侧", True, "single session skip")

# --- O4 上下文/token 用量可视化 ---
win._refresh_ctx_usage()
check("O4a 用量标签有内容", bool(win._ctx_usage_label.text()),
      win._ctx_usage_label.text())

# --- O5 置顶组拖拽约束（置顶不可拖出、非置顶不可拖入） ---
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QDropEvent
_mk = lambda sid, pinned, order: {
    "id": sid, "title": sid, "skill": "", "summary": "", "summary_count": 0,
    "pinned": pinned, "order": order, "created_at": 0, "updated_at": 0, "messages": []}
win._store._sessions.append(_mk("pintest", True, -999))
win._store._save()
win._reload_session_list()
_lst = win._session_list
_o0 = [_lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(_lst.count())]
check("O5a 置顶排第一", _o0[0] == "pintest")
_lst.setCurrentItem(_lst.item(0)); _lst.item(0).setSelected(True)
_r = _lst.visualItemRect(_lst.item(_lst.count() - 1))
_lst.dropEvent(QDropEvent(QPointF(_r.center().x(), _r.center().y()),
                          Qt.DropAction.MoveAction, QMimeData(),
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
_o1 = [_lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(_lst.count())]
check("O5b 置顶不可拖出置顶组", _o1 == _o0)
_last = _lst.count() - 1
_lst.setCurrentItem(_lst.item(_last)); _lst.item(_last).setSelected(True)
_r0 = _lst.visualItemRect(_lst.item(0))
_lst.dropEvent(QDropEvent(QPointF(_r0.center().x(), _r0.center().y()),
                          Qt.DropAction.MoveAction, QMimeData(),
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
_o2 = [_lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(_lst.count())]
check("O5c 非置顶不可拖入置顶组", _o2 == _o0)
win._store.delete_session("pintest")

# --- O6 长会话首屏限流 + 加载更早 ---
win._store._sessions.append({
    "id": "bigtest", "title": "Big", "skill": "", "summary": "", "summary_count": 0,
    "pinned": False, "order": 999, "created_at": 0, "updated_at": 0,
    "messages": [{"role": "user" if i % 2 == 0 else "assistant",
                  "content": f"m{i}", "ts": 1701111100000 + i * 1000}
                 for i in range(150)]})
win._store._save()
win._reload_session_list()
win._select_session("bigtest")
check("O6a 首屏限流不建全量气泡", win._message_layout.count() < 150,
      win._message_layout.count())
_more = win.findChild(type(win._new_session_btn), "loadEarlier")
check("O6b 有加载更早按钮", _more is not None)
if _more is not None:
    _more.click()
    check("O6c 加载更早扩大窗口", win._msg_render_limit == 120, win._msg_render_limit)
win._store.delete_session("bigtest")
win._reload_session_list()

# --- O7 超长代码/思考首屏折叠 + 按需展开（长会话点击卡顿修复） ---
_code = "```python\n" + "\n".join(f"line_{i} = {i}" for i in range(200)) + "\n```"
_reason = "\n".join(f"thought {i}" for i in range(300))
win._store._sessions.append({
    "id": "longtest", "title": "Long", "skill": "", "summary": "", "summary_count": 0,
    "pinned": False, "order": 998, "created_at": 0, "updated_at": 0,
    "messages": [{"role": "user", "content": "q", "ts": 1701111100000},
                 {"role": "assistant", "content": _code, "reasoning": _reason,
                  "ts": 1701111101000}]})
win._store._save()
win._reload_session_list()
win._select_session("longtest")
_rl = win.findChild(QLabel, "reasoningContent")
check("O7a 思考首屏只布局预览", _rl is not None and "thought 299" not in _rl.text())
_tg = win.findChild(type(win._new_session_btn), "reasoningToggle")
if _tg is not None:
    _tg.click()  # 默认展开 → 先折叠
    pump(0.3)
    _tg.click()  # 再展开 → 加载全文
    pump(0.4)
    check("O7b 展开加载全文", "thought 299" in _rl.text())
else:
    check("O7b 展开加载全文", False, "no toggle")
_ex = [b for b in win.findChildren(type(win._new_session_btn))
       if b.objectName() == "loadEarlier" and "展开剩余" in b.text()]
check("O7c 代码折叠按钮存在", len(_ex) == 1)
if _ex:
    _ex[0].click()
    pump(0.2)
    _bl = [l for l in win.findChildren(QLabel) if l.objectName() == "bubbleAssistant"]
    check("O7d 展开后含末行代码", any("line_199" in l.text() for l in _bl))
# --- O8 发送图标不压输入框滚动条 ---
win._input_edit.setPlainText("\n".join(f"line {i}" for i in range(40)))
pump(0.2)
_sb = win._input_edit.verticalScrollBar()
check("O8a 长输入出现滚动条", _sb.isVisible())
_sx = _sb.mapTo(win, QPoint(0, 0)).x()
_br = win._send_btn.mapTo(win, QPoint(win._send_btn.width(), 0)).x()
check("O8b 发送图标在滚动条左侧", _br <= _sx, f"btn_right={_br} sb_x={_sx}")
win._input_edit.setPlainText("hi")
pump(0.2)
check("O8c 收回后图标回右下角", not _sb.isVisible()
      and win._send_btn.x() == win._input_box.width() - win._send_btn.width() - 8,
      f"sb_vis={_sb.isVisible()} btn_x={win._send_btn.x()} "
      f"expect={win._input_box.width() - win._send_btn.width() - 8}")

# --- O9 思考框有可见滚动条 + 恒定右 gutter ---
_rs = win.findChild(QScrollArea, "reasoningScroll")
check("O9a 思考框滚动条可见", _rs is not None and _rs.verticalScrollBar().isVisible())
check("O9b 右 gutter 恒定预留", _rs is not None and _rs.viewportMargins().right() > 0)

# --- O10 流式跟随期间「回到底部」浮标不随 chunk 闪烁 ---
win._select_session("longtest")
pump(0.1)
_bar = win._message_scroll.verticalScrollBar()
check("O10-pre 长会话可滚动", _bar.maximum() > 40)
win._worker = _RunningWorker('s', '', [], '', 0, 'm', {}, 1000)
win._auto_follow = True
_bar.setValue(0)          # 模拟「range 已长高、追底未到位」的中间帧
win._main_follow = True
win._update_jump_btn()
check("O10a 跟随追底滞后不显浮标", not win._jump_btn.isVisible())
win._main_follow = False  # 用户真上滚
win._update_jump_btn()
check("O10b 用户上滚显浮标", win._jump_btn.isVisible())
win._main_follow = True
win._auto_follow = False  # 关闭跟随：内容长高离底应显
win._update_jump_btn()
check("O10c 关跟随离底显浮标", win._jump_btn.isVisible())
win._auto_follow = True
win._cancel_worker()
pump(0.1)

# --- O11 条目右上铅笔行内重命名 / O12 会话 ID 展示已随跨会话引用取消移除 ---
_it = win._session_list.item(0)
_sid0 = _it.data(Qt.ItemDataRole.UserRole)
check("O12a 第二行仅时间无 ID", _sid0[:8] not in _it.text())
check("O12b tooltip 为标题无 ID", _it.toolTip() == _it.data(Qt.ItemDataRole.UserRole + 1)
      and _sid0 not in _it.toolTip())
_rc = win._session_list.visualItemRect(_it)
_top = cw.SessionItemDelegate.icon_block_top(_rc)
check("O11a 上半命中 rename",
      cw.SessionItemDelegate.hit_icon(_rc, QPoint(_rc.right() - 10, _top + 4)) == 'rename')
check("O11b 下半命中 delete",
      cw.SessionItemDelegate.hit_icon(_rc, QPoint(_rc.right() - 10, _top + 24)) == 'delete')
# 铅笔占 y0+1..15、垃圾桶 y0+25..39：分界须落在 10px 间隙内（间距防误触锁）
check("O11c 命中分界在图标间隙内",
      cw.SessionItemDelegate.hit_icon(_rc, QPoint(_rc.right() - 10, _top + 17)) == 'rename'
      and cw.SessionItemDelegate.hit_icon(_rc, QPoint(_rc.right() - 10, _top + 23)) == 'delete')
win._begin_inline_rename(_sid0)
_ed = win._session_list.itemWidget(_it)
check("O11c 行内编辑框出现", isinstance(_ed, cw._InlineRenameEdit))
if _ed is not None:
    _ed.setText("重命名测试")
    _ed.editingFinished.emit()
    pump(0.1)
    check("O11d 提交生效", (win._store.get_session(_sid0) or {}).get('title') == "重命名测试")

# --- O13 离底阈值 60px ---
win._auto_follow = False
win._worker = None
_bar.setValue(max(0, _bar.maximum() - 40))
win._update_jump_btn()
check("O13a 离底40不显浮标", not win._jump_btn.isVisible())
_bar.setValue(max(0, _bar.maximum() - 100))
win._update_jump_btn()
check("O13b 离底100显浮标", win._jump_btn.isVisible())
win._auto_follow = True

# --- O14 未打字失焦也收尾（编辑框不卡行） ---
def _item_of(sid):
    return next((win._session_list.item(i) for i in range(win._session_list.count())
                 if win._session_list.item(i).data(Qt.ItemDataRole.UserRole) == sid), None)

_sid2 = win._session_list.item(0).data(Qt.ItemDataRole.UserRole)
_old2 = (win._store.get_session(_sid2) or {}).get('title')
cw.QApplication.setActiveWindow(win)   # offscreen 下不激活则 setFocus 不生效
pump(0.05)
win._begin_inline_rename(_sid2)
_ed_a = win._session_list.itemWidget(_item_of(_sid2))
check("O14a 编辑框在行内且获焦",
      isinstance(_ed_a, cw._InlineRenameEdit) and _ed_a.hasFocus())
win._input_edit.setFocus()   # 点别处：未改内容
pump(0.15)
check("O14b 失焦后编辑框移除", win._session_list.itemWidget(_item_of(_sid2)) is None)
check("O14c 标题未变", (win._store.get_session(_sid2) or {}).get('title') == _old2)
win._begin_inline_rename(_sid2)
_ed2 = win._session_list.itemWidget(_item_of(_sid2))
_ed2.setText("失焦提交测试")
win._input_edit.setFocus()
pump(0.15)
check("O14d 失焦提交改过的内容",
      (win._store.get_session(_sid2) or {}).get('title') == "失焦提交测试")

# --- O15 视图缓存签名含首屏 limit：加载更早不被缓存吞掉（review P1） ---
win._store._sessions.append({
    "id": "cachetest", "title": "Cache", "skill": "", "summary": "", "summary_count": 0,
    "pinned": False, "order": 997, "created_at": 0, "updated_at": 0,
    "messages": [{"role": "user" if i % 2 == 0 else "assistant",
                  "content": f"m{i}", "ts": 1701111100000 + i} for i in range(130)]
                 + [{"role": "assistant",
                     "content": "```python\n" + "\n".join(f"c{i} = {i}" for i in range(200)) + "\n```",
                     "ts": 1701111100130}]})
win._store._save()
win._reload_session_list()


def _bubble_count():
    return len([l for l in win._message_container.findChildren(QLabel)
                if l.objectName() in ("bubbleUser", "bubbleAssistant")])


win._select_session("cachetest")
pump(120)
check("O15a 首屏60条", _bubble_count() == 60)
_more = [b for b in win._message_container.findChildren(type(win._new_session_btn))
         if "加载更早" in b.text()]
check("O15b 有加载更早按钮", bool(_more))
if _more:
    _more[0].click()
    pump(250)
    check("O15c 加载更早后120条（缓存不吞重建）", _bubble_count() == 120,
          f"count={_bubble_count()}")
win._select_session(_sid2)
pump(120)
win._select_session("cachetest")
pump(120)
check("O15d 切回重置首屏60条", _bubble_count() == 60)

# --- O16 连开两个行内重命名：后开的编辑框不被前一个收尾销毁（review P2） ---
win._begin_inline_rename(_sid2)
win._begin_inline_rename("cachetest")
pump(150)
_ed_b = win._session_list.itemWidget(_item_of("cachetest"))
check("O16a 后开编辑框存活", isinstance(_ed_b, cw._InlineRenameEdit))
if _ed_b is not None:
    _ed_b.setText("B名")
    win._input_edit.setFocus()
    pump(150)
    check("O16b 后框失焦提交生效",
          (win._store.get_session("cachetest") or {}).get("title") == "B名")
check("O16c 前框标题未被误改",
      (win._store.get_session(_sid2) or {}).get("title") == "失焦提交测试")

# --- O17 切走再切回恢复阅读位置（review P3） ---
win._select_session("cachetest")
pump(150)
_bar17 = win._message_scroll.verticalScrollBar()
_mid17 = _bar17.maximum() // 2
check("O17-pre 可滚动", _bar17.maximum() > 100)
_bar17.setValue(_mid17)
pump(120)
win._select_session(_sid2)
pump(120)
win._select_session("cachetest")
pump(250)
check("O17a 切回恢复原阅读位置",
      abs(win._message_scroll.verticalScrollBar().value() - _mid17) <= 2)

# --- O18 换主题后消息区内联样式跟色（review P4） ---
win._select_session("cachetest")
pump(120)
_exp18 = [b for b in win._message_container.findChildren(type(win._new_session_btn))
          if "展开剩余" in b.text()]
check("O18-pre 有展开按钮", bool(_exp18))
_style18_old = _exp18[0].styleSheet() if _exp18 else ""
_th18_old = win._config.get("theme.popup_style", "dark")
win._config.set("theme.popup_style", "light" if _th18_old == "dark" else "dark")
win._apply_theme()
pump(320)
_exp18b = [b for b in win._message_container.findChildren(type(win._new_session_btn))
           if "展开剩余" in b.text()]
check("O18a 展开按钮按新主题重样式",
      bool(_exp18b) and _exp18b[0].styleSheet() == win._load_earlier_style
      and _exp18b[0].styleSheet() != _style18_old)
win._config.set("theme.popup_style", _th18_old)
win._apply_theme()
pump(320)

win._store.delete_session("cachetest")
win._store.delete_session("longtest")
win._reload_session_list()

# --- P 输入框随内容长高（默认高度只露一行、换行顶掉首行） ---
win.show_window()
pump(120)
_ed = win._input_edit
_ed.setPlainText("line1\nline2\nline3")
pump(120)
check("P1a 三行全露无滚动余量",
      _ed.verticalScrollBar().maximum() == 0,
      f'max={_ed.verticalScrollBar().maximum()} h={_ed.height()}')
check("P1b 高度随内容增长", _ed.height() > 96, f'h={_ed.height()}')
from PyQt6.QtCore import QPoint as _QP
check("P1c 首行仍在可视区顶部",
      _ed.cursorForPosition(_QP(6, 6)).blockNumber() == 0)
_ed.clear()
pump(120)
check("P2 清空回落下限", _ed.height() == 96, f'h={_ed.height()}')
win._input_floor_h = 200
win._fit_input_height()
pump(60)
check("P3 拖拽下限不被自适应压回", _ed.height() == 200,
      f'h={_ed.height()}')
_ed.setPlainText("x\n" * 80)
pump(120)
check("P4 上限钳 420", _ed.height() == 420, f'h={_ed.height()}')
win._input_floor_h = 96
_ed.clear()
pump(120)

# ================= 汇总 =================
win.close()
pump(60)
failed = [n for n, ok in RESULTS if not ok]
print("\n==== %d/%d PASS ====" % (len(RESULTS) - len(failed), len(RESULTS)))
if failed:
    print("FAILED:", failed)
    sys.exit(1)
print("ALL_PASS")