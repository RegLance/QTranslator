"""AI 对话会话存储模块 - QTranslator

会话（session）与上下文（messages）全部保存在本地 JSON 文件中
（AppData/Local/QTranslator/chat_sessions.json），不上传任何服务器。
"""
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from ..config import get_config
    from ..utils.logger import log_info, log_error, log_debug
    from ..utils.i18n import t
    from ..ui.chat_images import delete_attachments, message_images
except ImportError:
    from src.config import get_config
    from src.utils.logger import log_info, log_error, log_debug
    from src.utils.i18n import t
    from src.ui.chat_images import delete_attachments, message_images


def _now_ms() -> int:
    return int(time.time() * 1000)


def _new_session_id() -> str:
    return uuid.uuid4().hex[:16]


class ChatStore:
    """AI 对话会话本地存储（JSON 文件持久化）"""

    def __init__(self):
        self._path: Path = get_config().app_dir / "chat_sessions.json"
        self._sessions: List[Dict[str, Any]] = []
        self._load()

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------
    def _load(self):
        try:
            if self._path.exists():
                with open(self._path, 'r', encoding='utf-8-sig') as f:
                    data = json.load(f)
                sessions = data.get('sessions', []) if isinstance(data, dict) else []
                # 基本结构校验，坏数据直接丢弃避免崩溃
                self._sessions = [
                    s for s in sessions
                    if isinstance(s, dict) and s.get('id') and isinstance(s.get('messages'), list)
                ]
                # 旧数据无手动排序字段：按更新时间倒序补 order，保证拖拽排序有基准
                if any('order' not in s for s in self._sessions):
                    for i, s in enumerate(sorted(
                            self._sessions, key=lambda x: -x.get('updated_at', 0))):
                        s.setdefault('order', i)
                    self._save()
                log_debug(f"已加载 {len(self._sessions)} 个对话会话: {self._path}")
        except Exception as e:
            log_error(f"加载对话会话失败: {e}")
            self._sessions = []

    def _save(self):
        try:
            tmp_path = self._path.with_suffix('.json.tmp')
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump({'sessions': self._sessions}, f, ensure_ascii=False, indent=1)
            tmp_path.replace(self._path)
        except Exception as e:
            log_error(f"保存对话会话失败: {e}")

    # ------------------------------------------------------------------
    # 会话管理
    # ------------------------------------------------------------------
    def list_sessions(self) -> List[Dict[str, Any]]:
        """置顶优先，其余按手动 order（拖拽排序）；旧数据 order 已在加载时补齐"""
        ordered = sorted(self._sessions,
                         key=lambda s: (0 if s.get('pinned') else 1, s.get('order', 0)))
        return ordered

    def set_session_pinned(self, session_id: str, pinned: bool):
        """置顶/取消置顶；置顶时移到置顶组最前"""
        s = self.get_session(session_id)
        if not s:
            return
        s['pinned'] = bool(pinned)
        if pinned:
            pinned_orders = [x.get('order', 0) for x in self._sessions
                             if x.get('pinned') and x is not s]
            s['order'] = (min(pinned_orders) - 1) if pinned_orders else -1
        self._save()

    def reorder_sessions(self, ordered_ids: List[str]):
        """按拖拽后的可见顺序重写 order（仅传入的 id，其余保持相对位置）"""
        for i, sid in enumerate(ordered_ids):
            s = self.get_session(sid)
            if s is not None:
                s['order'] = i
        self._save()

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        for s in self._sessions:
            if s.get('id') == session_id:
                return s
        return None

    def create_session(self, title: str = "新对话", skill: str = "") -> Dict[str, Any]:
        """新建会话并置顶"""
        orders = [s.get('order', 0) for s in self._sessions if not s.get('pinned')]
        session = {
            'id': _new_session_id(),
            'title': title or "新对话",
            'skill': skill or "",       # 该会话激活的 Skill 名称（可为空）
            'summary': "",              # 历史对话的滚动摘要（上下文压缩产物）
            'summary_count': 0,         # 已被摘要覆盖的消息条数
            'pinned': False,            # 置顶标记
            'order': (min(orders) - 1) if orders else 0,  # 手动排序：新会话在非置顶组最前
            'created_at': _now_ms(),
            'updated_at': _now_ms(),
            'messages': [],             # [{"role": "user"/"assistant", "content": str}]
        }
        self._sessions.append(session)
        self._save()
        log_info(f"新建对话会话: {session['id']}")
        return session

    def delete_session(self, session_id: str) -> bool:
        before = len(self._sessions)
        gone = [s for s in self._sessions if s.get('id') == session_id]
        self._sessions = [s for s in self._sessions if s.get('id') != session_id]
        if len(self._sessions) != before:
            # 会话删除后其图片附件不再有引用，一并清理
            delete_attachments([r for s in gone for m in s.get('messages', [])
                                for r in message_images(m)])
            self._save()
            log_info(f"删除对话会话: {session_id}")
            return True
        return False

    def rename_session(self, session_id: str, title: str):
        s = self.get_session(session_id)
        if s and title and title.strip():
            s['title'] = title.strip()[:60]
            self._save()

    def set_session_skill(self, session_id: str, skill_name: str):
        s = self.get_session(session_id)
        if s:
            s['skill'] = skill_name or ""
            self._save()

    def set_session_summary(self, session_id: str, summary: str, covered_count: int):
        """保存上下文压缩后的滚动摘要及其覆盖的消息条数"""
        s = self.get_session(session_id)
        if not s:
            return
        s['summary'] = summary or ""
        covered = max(0, int(covered_count or 0))
        s['summary_count'] = min(covered, len(s.get('messages', [])))
        self._save()

    # ------------------------------------------------------------------
    # 消息管理
    # ------------------------------------------------------------------
    def append_message(self, session_id: str, role: str, content: str,
                       images: Optional[List[str]] = None, error: bool = False):
        """追加消息；images 为已落盘附件的相对路径列表（仅用户消息会带）；
        error=True 标记请求失败提示（渲染为普通消息，但不送入模型上下文）"""
        s = self.get_session(session_id)
        if not s:
            return
        msg: Dict[str, Any] = {'role': role, 'content': content, 'ts': _now_ms()}
        if error:
            msg['error'] = True
        imgs = [r for r in (images or []) if isinstance(r, str) and r]
        if imgs:
            msg['images'] = imgs
        s['messages'].append(msg)
        s['updated_at'] = _now_ms()
        # 首条用户消息作为会话标题（纯图片消息用 [图片] 占位）
        if role == 'user' and (not s.get('title') or s['title'] == "新对话"):
            title = (content or '').strip().replace('\n', ' ')
            if not title and imgs:
                title = t('[图片]')
            s['title'] = title[:24] + ('…' if len(title) > 24 else '')
        self._save()

    def update_last_assistant_message(self, session_id: str, content: str,
                                      reasoning: str = ""):
        """流式输出完成后，覆盖写入最后一条 assistant 消息（可附带思考过程）"""
        s = self.get_session(session_id)
        if not s:
            return
        if s['messages'] and s['messages'][-1].get('role') == 'assistant':
            msg = s['messages'][-1]
            msg['content'] = content
        else:
            msg = {'role': 'assistant', 'content': content}
            s['messages'].append(msg)
        # 定稿时刻即该条消息的时间戳（消息流时间分隔用）
        msg['ts'] = _now_ms()
        # 思考模型的思考过程随消息保存（仅展示用，不参与上下文）
        if reasoning:
            msg['reasoning'] = reasoning
        else:
            msg.pop('reasoning', None)
        s['updated_at'] = msg['ts']
        self._save()

    def remove_trailing_empty_assistant(self, session_id: str):
        """移除末尾的空 assistant 占位消息（请求失败/取消后不残留空消息）"""
        s = self.get_session(session_id)
        if not s or not s['messages']:
            return
        last = s['messages'][-1]
        if (last.get('role') == 'assistant' and not last.get('content')
                and not last.get('reasoning')):
            s['messages'].pop()
            s['updated_at'] = _now_ms()
            self._save()

    def truncate_messages(self, session_id: str, keep_count: int):
        """回退对话：保留前 keep_count 条消息，删除其后全部。
        回退点落在摘要覆盖范围内时清空摘要（摘要含被删消息的信息，
        不清空会让后续上下文残留「未来」内容）"""
        s = self.get_session(session_id)
        if not s:
            return
        keep = max(0, int(keep_count))
        msgs = s.get('messages', [])
        if keep >= len(msgs):
            return
        # 被丢弃消息的图片附件随之清理（回退后不再引用）
        delete_attachments([r for m in msgs[keep:] for r in message_images(m)])
        s['messages'] = msgs[:keep]
        # summary 是前 summary_count 条消息的压缩产物；保留条数不超过
        # 摘要覆盖数时，摘要必然含被删消息信息，必须一并清空
        if keep <= int(s.get('summary_count', 0) or 0):
            s['summary'] = ""
            s['summary_count'] = 0
        s['updated_at'] = _now_ms()
        self._save()
        log_info(f"对话已回退: {session_id}, 保留 {keep} 条消息")

    def get_context_messages(self, session_id: str) -> List[Dict[str, Any]]:
        """获取会话的全部上下文消息（不限制条数，超窗口由摘要压缩处理）。
        带图片的用户消息即使正文为空也保留（图片本身就是内容）"""
        s = self.get_session(session_id)
        if not s:
            return []
        msgs = []
        for m in s['messages']:
            if m.get('role') not in ('user', 'assistant'):
                continue
            if not m.get('content') and not message_images(m):
                continue
            entry: Dict[str, Any] = {'role': m['role'], 'content': m['content']}
            imgs = message_images(m)
            if imgs:
                entry['images'] = imgs
            msgs.append(entry)
        return msgs

    def clear_messages(self, session_id: str):
        s = self.get_session(session_id)
        if s:
            delete_attachments([r for m in s.get('messages', [])
                                for r in message_images(m)])
            s['messages'] = []
            s['summary'] = ""
            s['summary_count'] = 0
            s['updated_at'] = _now_ms()
            self._save()


# 全局实例
_store_instance: Optional[ChatStore] = None


def get_chat_store() -> ChatStore:
    global _store_instance
    if _store_instance is None:
        _store_instance = ChatStore()
    return _store_instance
