#!/bin/sh
set -eu

cd -- "$(dirname -- "$0")"
case "$(uname -s)" in
    Darwin) python=.venv/bin/python ;;
    MINGW*|MSYS*|CYGWIN*) python=.venv/Scripts/python.exe ;;
    *)
        printf '%s\n' '请在 macOS 终端或 Windows 的 Git Bash 中打包桌面应用。' >&2
        exit 1
        ;;
esac

if [ ! -x "$python" ]; then
    printf '%s\n' '请先按 README.md 的「安装与启动」创建 .venv 并安装项目依赖。' >&2
    exit 1
fi

export PYTHONUTF8=1
"$python" -m pip --disable-pip-version-check install 'Nuitka==4.4'
exec "$python" -m pc.build_desktop --output-dir dist "$@"
