"""版本更新检查模块 - QTranslator"""
import json
import sys
import urllib.request
import urllib.error
from typing import Optional

try:
    from ..config import APP_VERSION, UPDATE_CHECK_URL, UPDATE_GITHUB_URL, TOOL_NAME, CHECK_TIMEOUT
except ImportError:
    from src.config import APP_VERSION, UPDATE_CHECK_URL, UPDATE_GITHUB_URL, TOOL_NAME, CHECK_TIMEOUT


def check_for_update() -> Optional[str]:
    """检查是否有新版本可用（GitHub Releases API，https）

    读取最新 Release 的 tag_name 与当前版本比较。相比旧的「向私人 http 端点
    POST 版本号」：链路加密不可被中间人伪造更新提示，且不依赖作者服务器在线。
    仓库尚无 Release、网络失败或 API 限流时一律静默返回 None（不打扰用户）。

    Returns:
        如果有新版本，返回新版本号（不含前缀 v）；否则返回 None。
    """
    try:
        print(f"[UpdateChecker] 开始检查更新, 当前版本: {APP_VERSION}, URL: {UPDATE_CHECK_URL}", file=sys.stderr)

        req = urllib.request.Request(
            UPDATE_CHECK_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"{TOOL_NAME}/{APP_VERSION}",
            },
            method="GET",
        )

        with urllib.request.urlopen(req, timeout=CHECK_TIMEOUT) as resp:
            data = json.loads(resp.read().decode('utf-8'))

        remote_version = str(data.get("tag_name", "")).strip().lstrip("vV")
        print(f"[UpdateChecker] 远程版本: {remote_version}, 比较结果: {_compare_versions(remote_version, APP_VERSION)}", file=sys.stderr)

        if remote_version and _compare_versions(remote_version, APP_VERSION) > 0:
            print(f"[UpdateChecker] 发现新版本: {remote_version}", file=sys.stderr)
            return remote_version

        print(f"[UpdateChecker] 无新版本", file=sys.stderr)
        return None

    except urllib.error.HTTPError as e:
        # 404 = 仓库还没有任何 Release；403 = 未认证 API 限流。均属正常情况。
        print(f"[UpdateChecker] 暂无可用更新信息 (HTTP {e.code})", file=sys.stderr)
        return None
    except Exception as e:
        print(f"[UpdateChecker] 检查更新失败: {e}", file=sys.stderr)
        return None


def _compare_versions(v1: str, v2: str) -> int:
    """比较两个语义化版本号

    Args:
        v1: 版本号1 (如 "1.2.3")
        v2: 版本号2 (如 "1.0.0")

    Returns:
        v1 > v2 返回正数，v1 == v2 返回 0，v1 < v2 返回负数
    """
    def parse_ver(v):
        parts = []
        for p in v.strip().split('.'):
            try:
                parts.append(int(p))
            except ValueError:
                parts.append(0)
        return parts

    parts1 = parse_ver(v1)
    parts2 = parse_ver(v2)

    for a, b in zip(parts1, parts2):
        if a != b:
            return a - b

    return len(parts1) - len(parts2)


def get_update_url() -> str:
    """获取更新下载地址（GitHub Releases）"""
    return UPDATE_GITHUB_URL
