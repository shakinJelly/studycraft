"""Start this checkout on loopback; Finder-friendly entry point with no cloud setup."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from nanobot.config.schema import BuilderConfig

ROOT = Path(__file__).resolve().parents[1]


def healthy(origin: str) -> bool:
    try:
        with urllib.request.urlopen(origin + '/health', timeout=1) as response:
            data = json.load(response)
            return data.get('ok') is True and data.get('service') == 'studycraft'
    except (OSError, ValueError, urllib.error.URLError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description='启动本地 StudyCraft')
    parser.add_argument('--no-browser', action='store_true', help='只启动服务，不自动打开浏览器')
    args = parser.parse_args()
    os.chdir(ROOT)
    config = BuilderConfig()
    origin = f'http://127.0.0.1:{config.port}'
    if healthy(origin):
        print(f'StudyCraft 已经在运行：{origin}', flush=True)
        if not args.no_browser:
            webbrowser.open(origin)
        return 0

    # Bun can be installed normally or kept beside this checkout on the prepared Mac.
    bun = shutil.which('bun')
    bundled_bun = ROOT.parent / '.tools' / 'bun-darwin-aarch64' / 'bun'
    if not bun and bundled_bun.is_file():
        bun = str(bundled_bun)
    if not bun:
        print('找不到 Bun，请按 README 安装 Bun 1.3.12 后重试。', file=sys.stderr)
        return 1
    print('正在准备本地工作台…', flush=True)
    if not (ROOT / 'webui' / 'node_modules').is_dir():
        subprocess.run([bun, 'install', '--frozen-lockfile'], cwd=ROOT / 'webui', check=True)
    subprocess.run([bun, '--bun', 'run', 'build:studycraft'], cwd=ROOT / 'webui', check=True)

    environment = dict(os.environ)
    # This launcher never exposes the service to the LAN or uses a cloud Origin.
    environment.update(STUDYCRAFT_HOST='127.0.0.1', STUDYCRAFT_PUBLIC_ORIGIN='')
    child = subprocess.Popen(
        [sys.executable, '-m', 'nanobot', 'gateway', '--builder'], cwd=ROOT, env=environment,
    )
    try:
        for _ in range(60):
            if child.poll() is not None:
                print('启动失败，请查看上面的错误信息。', file=sys.stderr)
                return child.returncode or 1
            if healthy(origin):
                print(f'\nStudyCraft 已就绪：{origin}\n保留此终端窗口；按 Control+C 停止服务。', flush=True)
                if not args.no_browser:
                    webbrowser.open(origin)
                return child.wait()
            time.sleep(0.5)
        print('启动超过 30 秒仍未就绪，请检查端口是否被其他程序占用。', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\n正在停止 StudyCraft…', flush=True)
        return 0
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == '__main__':
    raise SystemExit(main())
