# -*- coding: utf-8 -*-
"""API 连接测试端到端回归：本地 stub 服务（不碰用户真实 API/额度）。

覆盖：翻译 API「测试连接」按钮 → 后台线程 → ok/fail 信号 → 结果行 + 模态诊断，
以及失败诊断对 404 / 401 / 模型不存在 的映射。

运行：.venv\\Scripts\\python.exe scripts\\test_api_connect.py
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.stdout.reconfigure(encoding='utf-8')
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

from PyQt6.QtWidgets import QApplication

app = QApplication([])
from main import SettingsDialog  # noqa: E402

RESULTS = []
MODE = {"status": 200}


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(404, {"error": {"message": "no models endpoint", "type": "invalid_request_error"}})

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(n)
        try:
            MODE["last_body"] = json.loads(raw.decode('utf-8') or '{}')
        except Exception:
            MODE["last_body"] = {}
        st = MODE["status"]
        if st == 200:
            self._send(200, {
                "id": "stub", "object": "chat.completion", "created": 0, "model": "stub-model",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        elif st == 404:
            self._send(404, {"error": {"message": "Not Found", "type": "invalid_request_error"}})
        elif st == 401:
            self._send(401, {"error": {"message": "Incorrect API key provided", "type": "invalid_request_error"}})
        elif st == 'img400':
            self._send(400, {"error": {"message": "This model does not support image input", "type": "invalid_request_error"}})
        else:
            self._send(400, {"error": {"message": "The model `nope` does not exist", "type": "invalid_request_error"}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

dlg = SettingsDialog()
dlg.resize(720, 640)
dlg.show()
MODALS = []
dlg._show_modal_message_box = lambda icon, title, text: MODALS.append((icon, title, text))


def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.003)


def run_test(status, timeout_s=25):
    MODE["status"] = status
    MODALS.clear()
    dlg._api_url_edit.setText(f"http://127.0.0.1:{port}/v1")
    dlg._api_key_edit.setText("sk-stub")
    dlg._model_edit.setText("stub-model")
    dlg._on_test_translate_api()
    check(f"busy state while testing ({status})",
          not dlg._api_test_btn.isEnabled() and dlg._api_test_btn.text() == '测试中…')
    end = time.perf_counter() + timeout_s
    while time.perf_counter() < end:
        app.processEvents()
        w = dlg._api_test_worker
        if w is not None and not w.isRunning() and MODALS:
            break
        time.sleep(0.01)
    pump(120)
    return MODALS[-1] if MODALS else None


pump(150)
m = run_test(200)
check("ok: modal 测试通过", m is not None and m[1] == '测试通过', str(m and m[1]))
check("ok: translation payload is text-only",
      'image_url' not in json.dumps(MODE.get("last_body", {})))
check("ok: no inline result field", not hasattr(dlg, '_api_test_result_label'))
check("ok: button restored", dlg._api_test_btn.isEnabled()
      and dlg._api_test_btn.text() == '测试连接')

m = run_test(404)
check("404: modal 测试失败", m is not None and m[1] == '测试失败')
check("404: hint points at Base URL path", m is not None and 'Base URL' in m[2] and '/v1' in m[2])
check("404: no inline result field", not hasattr(dlg, '_api_test_result_label'))

m = run_test(401)
check("401: hint points at API Key", m is not None and 'API Key' in m[2])

m = run_test(400)
check("400 model: hint points at model name", m is not None and '模型名' in m[2])

# 表单未保存也能测：改 URL 后立刻再测，不需要点保存
dlg._api_url_edit.setText(f"http://127.0.0.1:{port}/v1/")
m = run_test(200)
check("unsaved form values are used", m is not None and m[1] == '测试通过')


# ── 识图连接测试：带 1×1 图片的多模态最小请求 ──
def run_vision_test(status, shared, timeout_s=25):
    MODE["status"] = status
    MODALS.clear()
    dlg._vision_shared_check.setChecked(shared)
    dlg._api_url_edit.setText(f"http://127.0.0.1:{port}/v1")
    dlg._api_key_edit.setText("sk-stub")
    dlg._model_edit.setText("stub-model")
    dlg._vision_api_url_edit.setText(f"http://127.0.0.1:{port}/v1")
    dlg._vision_api_key_edit.setText("sk-stub-v")
    dlg._vision_model_edit.setText("stub-vl")
    dlg._on_test_vision_api()
    check(f"vision busy state ({status}, shared={shared})",
          not dlg._vision_test_btn.isEnabled()
          and dlg._vision_test_btn.text() == '测试中…')
    end = time.perf_counter() + timeout_s
    while time.perf_counter() < end:
        app.processEvents()
        w = dlg._vision_test_worker
        if w is not None and not w.isRunning() and MODALS:
            break
        time.sleep(0.01)
    pump(120)
    return MODALS[-1] if MODALS else None


m = run_vision_test(200, shared=False)
check("vision ok: modal 测试通过", m is not None and m[1] == '测试通过')
check("vision ok: no inline result field",
      not hasattr(dlg, '_vision_test_result_label'))
_body = json.dumps(MODE.get("last_body", {}))
check("vision payload carries 1x1 png image_url",
      'image_url' in _body and 'data:image/png;base64,' in _body)
check("vision ok: uses independent vision model",
      m is not None and 'stub-vl' in m[2])
check("vision ok: button restored", dlg._vision_test_btn.isEnabled()
      and dlg._vision_test_btn.text() == '测试连接')

m = run_vision_test('img400', shared=False)
check("vision img400: hint says multimodal", m is not None
      and ('image_url' in m[2] or '多模态' in m[2]))
check("vision img400: no inline result field",
      not hasattr(dlg, '_vision_test_result_label'))

m = run_vision_test(200, shared=True)
check("vision shared: tests translation model", m is not None
      and m[1] == '测试通过' and 'stub-model' in m[2])
dlg._vision_shared_check.setChecked(False)

# ── AI 对话连接测试（组已并入 API 页，通路不变）──
MODE["status"] = 200
MODALS.clear()
dlg._chat_shared_api_check.setChecked(False)
dlg._chat_api_url_edit.setText(f"http://127.0.0.1:{port}/v1")
dlg._chat_api_key_edit.setText("sk-stub-c")
dlg._chat_model_edit.setText("stub-chat")
dlg._on_test_chat_api()
end = time.perf_counter() + 25
while time.perf_counter() < end:
    app.processEvents()
    w = dlg._chat_api_test_worker
    if w is not None and not w.isRunning() and MODALS:
        break
    time.sleep(0.01)
pump(120)
m = MODALS[-1] if MODALS else None
check("chat ok: modal 测试通过", m is not None and m[1] == '测试通过')
check("chat ok: payload text-only",
      'image_url' not in json.dumps(MODE.get("last_body", {})))
check("chat ok: button restored", dlg._chat_api_test_btn.isEnabled()
      and dlg._chat_api_test_btn.text() == '测试连接')
dlg._chat_shared_api_check.setChecked(True)

srv.shutdown()
dlg.close()
pump(60)
failed = [n for n, ok in RESULTS if not ok]
print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
if failed:
    print("FAILED: " + ", ".join(failed))
    sys.stdout.flush()
    os._exit(1)
print("ALL_PASS")
sys.stdout.flush()
os._exit(0)