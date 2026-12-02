#!/bin/sh
set -eu

cd -- "$(dirname -- "$0")"
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) python=.venv/Scripts/python.exe ;;
    *) python=.venv/bin/python ;;
esac
if [ ! -x "$python" ]; then
    printf '%s\n' '请先按 README.md 的「安装与启动」创建 .venv 并安装项目依赖。' >&2
    exit 1
fi

export PYTHONUTF8=1
"$python" -m web.run_web --build-only --force
printf 'Web 包已生成于 %s/build/web-offline/\n' "$PWD"
