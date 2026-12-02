"""Build a standalone TTgames desktop package with Nuitka on the target OS."""
import argparse
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
WEB_BUILD = ROOT / 'build' / 'web-offline'
APP_NAME = 'TTgames'
TITLE = '海洋生物入侵'
PLATFORMS = {'darwin': 'macos', 'win32': 'windows'}

# Route the compiled executable to the existing game and LAN entry points.
PACKAGED_ENTRY = """\
import os
from pathlib import Path
import sys

from web import run_web

bundle = Path(__file__).resolve().parent
macos = sys.platform == 'darwin'
run_web.WEBROOT = (bundle.parent / 'Resources' if macos else bundle / 'build') / 'web-offline'
if macos:
    state_dir = Path.home() / 'Library' / 'Application Support'
else:
    state_dir = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local'))
tls_path = os.environ.get('TTGAMES_TLS_DIR')
run_web.TLS_DIR = (Path(tls_path) if tls_path else state_dir / 'TTgames' / 'tls').expanduser().resolve()
os.environ['TTGAMES_TLS_DIR'] = str(run_web.TLS_DIR)

# The LAN client relaunches this same program, including in the macOS app bundle.
sys.executable = __compiled__.process_exe
if '--lan-host' in sys.argv:
    from online.server.serve import run_native_host
    run_native_host()
else:
    from pc.main import main
    main(start_fullscreen=macos)
"""


def nuitka_command(platform, entry, destination, include_4k, jobs):
    command = [sys.executable, '-m', 'nuitka', f'--output-dir={destination}',
               '--remove-output', '--update-check=never', f'--jobs={jobs}']
    icons = ROOT / 'assets' / 'icons'
    runtime_icon = 'app-macos.png' if platform == 'macos' else 'app.png'
    if platform == 'macos':
        command.extend([
            '--mode=app', f'--macos-app-name={TITLE}', f'--macos-app-icon={icons / "app.icns"}',
            '--macos-signed-app-name=com.ttgames.oceaninvaders.desktop',
            '--macos-app-protected-resource=NSLocalNetworkUsageDescription:在同一局域网内创建和加入游戏房间。',
        ])
    else:
        # The hidden console preserves the LAN child's piped startup response.
        command.extend(['--mode=standalone', '--assume-yes-for-downloads', '--windows-console-mode=hide',
                        f'--windows-icon-from-ico={icons / "app.ico"}'])

    asset_dirs = ['images', 'home', 'opening', 'ending']
    if (ROOT / 'assets' / 'fonts').is_dir():
        asset_dirs.append('fonts')
    if include_4k:
        asset_dirs.append('images_lg')
    for name in asset_dirs:
        command.append(f'--include-data-dir={ROOT / "assets" / name}=assets/{name}')
    command.extend([
        f'--include-data-files={icons / runtime_icon}=assets/icons/{runtime_icon}',
        f'--include-data-files={ROOT / "web" / "setup.html"}=web/setup.html',
        str(entry),
    ])
    return command


def main():
    parser = argparse.ArgumentParser(
        prog='python -m pc.build_desktop',
        description='用 Nuitka 在本机生成 TTgames 的 Windows 运行目录或 macOS 应用。',
        epilog=('联机证书可通过 TTGAMES_TLS_DIR 指定目录。默认读取 macOS 的 '
                '~/Library/Application Support/TTgames/tls 或 Windows 的 '
                '%LOCALAPPDATA%/TTgames/tls。目录中使用 cert.pem、key.pem 和 rootCA.pem。'),
    )
    parser.add_argument('--output-dir', type=Path, help='成品的父目录，默认 dist/desktop/当前平台')
    parser.add_argument('--include-4k', action='store_true', help='一并打包本地 assets/images_lg')
    parser.add_argument('--reuse-web', action='store_true', help='直接复用已有 build/web-offline')
    parser.add_argument('--jobs', type=int, default=min(os.cpu_count() or 1, 4), help='C 编译并行数')
    args = parser.parse_args()
    platform = PLATFORMS.get(sys.platform)
    if platform is None:
        parser.error('请分别在 Windows 或 macOS 上构建各自的桌面包。')
    if args.jobs < 1:
        parser.error('--jobs 必须大于 0。')
    if find_spec('nuitka') is None:
        parser.error('缺少 Nuitka，请在安装了项目依赖的环境运行 python -m pip install Nuitka==4.4。')
    if args.include_4k and not (ROOT / 'assets' / 'images_lg').is_dir():
        parser.error('找不到 4K 素材 assets/images_lg。')

    if not args.reuse_web:
        subprocess.run([sys.executable, '-m', 'web.run_web', '--build-only'], cwd=ROOT, check=True)
    if not (WEB_BUILD / 'index.html').is_file():
        parser.error('找不到 build/web-offline/index.html，请去掉 --reuse-web 生成网页资源。')

    output = (args.output_dir or ROOT / 'dist' / 'desktop' / platform).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(ROOT), env.get('PYTHONPATH'))))
    env.setdefault('NUITKA_CACHE_DIR', str(ROOT / 'build' / 'desktop' / 'nuitka-cache'))

    with TemporaryDirectory(prefix='.nuitka-', dir=output) as temporary:
        staging = Path(temporary)
        entry = staging / f'{APP_NAME}.py'
        entry.write_text(PACKAGED_ENTRY, encoding='utf-8')
        subprocess.run(nuitka_command(platform, entry, staging, args.include_4k, args.jobs),
                       cwd=ROOT, env=env, check=True)
        suffix = '.app' if platform == 'macos' else '.dist'
        package = staging / f'{APP_NAME}{suffix}'
        executable = package / ('Contents/MacOS/TTgames' if platform == 'macos' else 'TTgames.exe')
        if not executable.is_file():
            raise FileNotFoundError(f'未生成桌面程序 {executable}')
        # Keep the static site together. Its server rejects files resolving outside the Web root.
        resource_dir = package / ('Contents/Resources' if platform == 'macos' else 'build')
        shutil.copytree(WEB_BUILD, resource_dir / WEB_BUILD.name)
        if platform == 'macos':
            subprocess.run(['codesign', '--force', '--sign', '-', str(package)], check=True)
        destination = output / f'{APP_NAME}-{staging.name.removeprefix(".nuitka-")}{suffix}'
        package.rename(destination)
    print(f'构建完成 {destination}')


if __name__ == '__main__':
    main()
