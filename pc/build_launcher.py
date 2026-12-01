"""Build a desktop launcher for this checkout and Python environment."""
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
TITLE = '海洋生物入侵'
ICONS = ROOT / 'assets' / 'icons'


def build_macos(output):
    contents = output / f'{TITLE}.app' / 'Contents'
    executable = contents / 'MacOS' / 'TTgames'
    executable.parent.mkdir(parents=True, exist_ok=True)
    resources = contents / 'Resources'
    resources.mkdir(exist_ok=True)
    shutil.copyfile(ICONS / 'app.icns', resources / 'app.icns')
    (contents / 'Info.plist').write_bytes(plistlib.dumps({
        'CFBundleDisplayName': TITLE,
        'CFBundleName': TITLE,
        'CFBundleIdentifier': 'com.ttgames.oceaninvaders.desktop',
        'CFBundleExecutable': executable.name,
        'CFBundleIconFile': 'app.icns',
        'CFBundlePackageType': 'APPL',
    }))
    executable.write_text(
        '#!/bin/sh\n'
        f'cd {shlex.quote(str(ROOT))} || exit 1\n'
        f'exec {shlex.quote(sys.executable)} {shlex.quote(str(ROOT / "run.py"))} --fullscreen\n',
        encoding='utf-8',
    )
    executable.chmod(0o755)
    return contents.parent


def build_windows(output):
    shortcut = output / f'{TITLE}.lnk'
    python = Path(sys.executable).with_name('pythonw.exe')
    if not python.is_file():
        raise FileNotFoundError(python)
    script = """
        $ErrorActionPreference = 'Stop'
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($env:TTGAMES_SHORTCUT)
        $shortcut.TargetPath = $env:TTGAMES_PYTHONW
        $shortcut.WorkingDirectory = $env:TTGAMES_ROOT
        $shortcut.Arguments = 'run.py'
        $shortcut.IconLocation = $env:TTGAMES_ICON + ',0'
        $shortcut.Save()
    """
    subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
        env={**os.environ, 'TTGAMES_SHORTCUT': str(shortcut), 'TTGAMES_PYTHONW': str(python),
             'TTGAMES_ROOT': str(ROOT), 'TTGAMES_ICON': str(ICONS / 'app.ico')},
        check=True,
    )
    return shortcut


def main():
    builders = {'darwin': build_macos, 'win32': build_windows}
    if sys.platform not in builders:
        raise SystemExit('双击启动入口支持 macOS 和 Windows。')
    output = ROOT / 'build'
    output.mkdir(exist_ok=True)
    print(builders[sys.platform](output))


if __name__ == '__main__':
    main()
