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

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QMimeData, QUrl, Qt
from PyQt6.QtGui import QImage, QColor

app = QApplication([])

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def pump(ms=60):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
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

# ================= 汇总 =================
win.close()
pump(60)
failed = [n for n, ok in RESULTS if not ok]
print("\n==== %d/%d PASS ====" % (len(RESULTS) - len(failed), len(RESULTS)))
if failed:
    print("FAILED:", failed)
    sys.exit(1)
print("ALL_PASS")