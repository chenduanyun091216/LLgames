#!/usr/bin/env python3
"""Build the standalone twelve-stage co-op preview under online/."""
import argparse

from web.build import BuildTarget, ROOT, build_web

ONLINE = ROOT / 'online'
PREVIEW_BUILD = BuildTarget(
    work_dir=ONLINE / '.web-build',
    webroot=ONLINE / 'build' / 'web',
    manifest=ONLINE / 'build' / '.manifest.json',
    shell_dir=ONLINE / 'web',
    offline=False,
    entry=ONLINE / 'client/main.py',
    early_scripts=(ONLINE / 'web/bridge.js',),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--force', action='store_true', help='Rebuild (the default; cache downloads are reused)')
    parser.parse_args()
    build_web(PREVIEW_BUILD, force=True)
    print(f'Online web build: {PREVIEW_BUILD.webroot}')


if __name__ == '__main__':
    main()
