"""
准备嵌入式 Node.js 运行时脚本

功能：
- 从 Node.js 官方（或国内 npmmirror 镜像）下载 Windows x64 二进制包
- 对照官方 SHASUMS256.txt 校验下载包，防止损坏/被篡改
- 提取 node.exe 到 native/node/win-x64/node.exe（原子替换）
- 支持指定版本，默认 v20.12.0；记录版本/哈希/来源到 native/node/version.txt
- 幂等：已存在且版本一致、可执行时直接跳过；--force 可强制重下

为什么需要它：打包时 spec 会把整个 native/ 目录（含 node.exe）打进 exe，
最终用户因此免装 Node.js。仓库里已带一份 node.exe，克隆后可直接打包；
只有想换 Node 版本、或文件缺失/损坏时才需要跑本脚本。

使用方法：
    python scripts/prepare_node_runtime.py
    python scripts/prepare_node_runtime.py --version v20.12.0 --force
    python scripts/prepare_node_runtime.py --mirror npmmirror     # 国内加速
"""
import os
import sys
import zipfile
import hashlib
import argparse
import datetime
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
NATIVE_DIR = PROJECT_ROOT / "native"
NODE_DIR = NATIVE_DIR / "node" / "win-x64"

# 默认 Node.js 版本（与仓库内置运行时一致）
DEFAULT_VERSION = "v20.12.0"

# 下载源：官方优先，国内镜像兜底（--mirror 可强制指定）
MIRRORS = {
    "official": "https://nodejs.org/dist/{version}/",
    "npmmirror": "https://npmmirror.com/mirrors/node/{version}/",
}
ZIP_NAME = "node-{version}-win-x64.zip"
SHASUMS_NAME = "SHASUMS256.txt"
CHUNK = 1024 * 1024


def calculate_sha256(file_path: Path) -> str:
    """计算文件的 SHA256 哈希值"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            sha256_hash.update(chunk)
    return sha256_hash.hexdigest()


def _http_get(url: str, timeout: int):
    """带 UA 与超时的 GET（nodejs.org 对无 UA 请求不友好）"""
    req = urllib.request.Request(url, headers={"User-Agent": "QTranslator-node-prep/1.0"})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_expected_sha256(version: str, base_url: str, timeout: int):
    """取官方 SHASUMS256.txt 中该 ZIP 的期望哈希；取不到返回 None"""
    url = base_url + SHASUMS_NAME
    try:
        with _http_get(url, timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        for line in text.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == ZIP_NAME.format(version=version):
                return parts[0].strip().lower()
        print(f"警告: {SHASUMS_NAME} 中未找到 {ZIP_NAME.format(version=version)} 的条目")
    except Exception as e:
        print(f"警告: 无法获取校验文件 {url}: {e}")
    return None


def download_file(url: str, dest: Path, timeout: int, retries: int = 2) -> Path:
    """流式下载（带超时/重试/进度），先写 .part 再原子改名"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_err = None
    for attempt in range(1, retries + 2):
        try:
            print(f"下载中（第 {attempt} 次尝试）: {url}")
            with _http_get(url, timeout) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                next_mark = 5 * CHUNK
                with open(tmp, "wb") as f:
                    while True:
                        buf = resp.read(CHUNK)
                        if not buf:
                            break
                        f.write(buf)
                        done += len(buf)
                        if done >= next_mark:
                            if total:
                                print(f"  {done / 1048576:.1f} / {total / 1048576:.1f} MB")
                            else:
                                print(f"  {done / 1048576:.1f} MB")
                            next_mark += 5 * CHUNK
            if total and done != total:
                raise IOError(f"下载不完整: {done}/{total} 字节")
            os.replace(tmp, dest)
            print(f"下载完成: {dest}（{dest.stat().st_size / 1048576:.2f} MB）")
            return dest
        except Exception as e:
            last_err = e
            print(f"下载失败: {e}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    raise RuntimeError(f"下载失败（已重试 {retries + 1} 次）: {last_err}")


def download_node_js(version: str, download_dir: Path, mirror: str,
                     timeout: int, strict: bool) -> Path:
    """按镜像顺序下载 ZIP，并校验 SHA256"""
    order = ["official", "npmmirror"] if mirror == "auto" else [mirror]
    zip_path = download_dir / ZIP_NAME.format(version=version)
    errors = []
    for name in order:
        base = MIRRORS[name].format(version=version)
        url = base + ZIP_NAME.format(version=version)
        try:
            if zip_path.exists():
                print(f"使用已存在的下载包: {zip_path}")
            else:
                download_file(url, zip_path, timeout)
            expected = fetch_expected_sha256(version, base, timeout)
            actual = calculate_sha256(zip_path)
            print(f"SHA256: {actual}")
            if expected:
                if actual != expected:
                    print(f"校验失败！期望 {expected}，实际 {actual}")
                    zip_path.unlink(missing_ok=True)
                    raise RuntimeError("SHA256 不匹配（下载包损坏或被篡改）")
                print("SHA256 校验通过 ✓")
            elif strict:
                zip_path.unlink(missing_ok=True)
                raise RuntimeError("--strict：拿不到官方校验值，拒绝使用未校验的下载包")
            else:
                print("警告: 未能校验 SHA256（如需强制校验请加 --strict）")
            return zip_path
        except Exception as e:
            errors.append(f"{name}: {e}")
            print(f"源 {name} 失败，尝试下一个源…")
    raise RuntimeError("所有下载源均失败:\n  " + "\n  ".join(errors))


def extract_node_exe(zip_path: Path, output_dir: Path, version: str) -> Path:
    """从 ZIP 中提取 node.exe（先写临时文件再原子替换）"""
    output_dir.mkdir(parents=True, exist_ok=True)
    node_exe_path = output_dir / "node.exe"
    tmp_path = output_dir / "node.exe.tmp"

    print(f"解压: {zip_path}")
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        preferred = f"node-{version}-win-x64/node.exe"
        member = preferred if preferred in names else next(
            (n for n in names
             if n.split("/")[-1] == "node.exe" and n.count("/") == 1), None)
        if not member:
            raise FileNotFoundError("ZIP 中未找到 node.exe")
        print(f"ZIP 内路径: {member}")
        with zf.open(member) as src, open(tmp_path, "wb") as dst:
            while True:
                buf = src.read(CHUNK)
                if not buf:
                    break
                dst.write(buf)
    os.replace(tmp_path, node_exe_path)
    print(f"提取完成: {node_exe_path}（{node_exe_path.stat().st_size / 1048576:.2f} MB）")
    return node_exe_path


def read_recorded_version(node_dir: Path):
    """读 version.txt 首行记录的版本号"""
    vf = node_dir.parent / "version.txt"
    try:
        return vf.read_text(encoding="utf-8").splitlines()[0].strip()
    except Exception:
        return None


def write_version_info(version: str, node_dir: Path, sha256: str, source: str):
    """写入版本信息（版本/时间/哈希/来源）"""
    version_file = node_dir.parent / "version.txt"
    version_file.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(version_file, "w", encoding="utf-8") as f:
        f.write(f"{version}\n")
        f.write(f"下载时间: {now}\n")
        f.write(f"node.exe SHA256: {sha256}\n")
        f.write(f"来源: {source}\n")
    print(f"版本信息已写入: {version_file}")


def verify_node_exe(node_exe_path: Path) -> bool:
    """验证 node.exe 是否可执行"""
    if not node_exe_path.exists():
        print(f"node.exe 不存在: {node_exe_path}")
        return False
    try:
        result = subprocess.run([str(node_exe_path), "--version"],
                                capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            print(f"node.exe 版本: {result.stdout.strip()}")
            return True
        print(f"node.exe 执行失败: {result.stderr}")
        return False
    except Exception as e:
        print(f"验证出错: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="准备嵌入式 Node.js 运行时")
    parser.add_argument("--version", default=DEFAULT_VERSION,
                        help=f"Node.js 版本（默认: {DEFAULT_VERSION}）")
    parser.add_argument("--mirror", choices=["auto", "official", "npmmirror"], default="auto",
                        help="下载源：auto=官方优先镜像兜底（默认），可强制 official/npmmirror")
    parser.add_argument("--force", action="store_true",
                        help="即使已存在且版本一致也重新下载")
    parser.add_argument("--strict", action="store_true",
                        help="拿不到官方 SHASUMS256 校验值时直接失败")
    parser.add_argument("--timeout", type=int, default=30,
                        help="单次网络请求超时秒数（默认 30）")
    parser.add_argument("--keep-zip", action="store_true", help="保留下载的 ZIP")
    args = parser.parse_args()

    version = args.version if args.version.startswith("v") else "v" + args.version
    node_exe = NODE_DIR / "node.exe"
    print(f"Node.js 版本: {version}")
    print(f"项目根目录: {PROJECT_ROOT}")
    print(f"输出目录: {NODE_DIR}")
    print()

    # 幂等：已存在 + 版本一致 + 可执行 → 跳过（--force 或换版本时重下）
    recorded = read_recorded_version(NODE_DIR)
    if node_exe.exists() and not args.force:
        if recorded == version and verify_node_exe(node_exe):
            print(f"node.exe 已存在且版本一致（{recorded}），无需重新下载")
            return 0
        print(f"已存在 node.exe 但记录版本为 {recorded!r}（请求 {version}）或验证失败 → 重新准备")

    download_dir = PROJECT_ROOT / "downloads"
    try:
        zip_path = download_node_js(version, download_dir, args.mirror,
                                    args.timeout, args.strict)
        extract_node_exe(zip_path, NODE_DIR, version)
        if not verify_node_exe(node_exe):
            print("验证失败！")
            return 1
        write_version_info(version, NODE_DIR, calculate_sha256(node_exe),
                           MIRRORS[args.mirror if args.mirror != "auto" else "official"].format(version=version))
        print()
        print("=" * 50)
        print("准备完成!")
        print(f"node.exe 位置: {node_exe}")
        print("=" * 50)
        if not args.keep_zip:
            print(f"清理 ZIP: {zip_path}")
            zip_path.unlink(missing_ok=True)
            try:
                download_dir.rmdir()
            except OSError:
                pass
        return 0
    except Exception as e:
        print(f"准备失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())