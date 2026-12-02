"""Exercise build ownership across processes without downloading or packaging the game."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from web import build


def wait_for(path):
    deadline = time.monotonic() + 10
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(f'Timed out waiting for {path}')
        time.sleep(.02)


def worker(directory, role):
    target = replace(build.MAIN_BUILD, work_dir=directory / 'work', webroot=directory / 'site',
                     manifest=directory / 'manifest.json')

    def prepare(_):
        (directory / f'{role}.prepared').touch()
        if role == 'first':
            wait_for(directory / 'release')

    def publish(target, output, manifest):
        target.webroot.mkdir(exist_ok=True)
        (target.webroot / 'index.html').write_text(role, encoding='utf-8')
        if role == 'crash':
            os._exit(17)  # Bypass Python cleanup after replacing part of the site.
        target.manifest.write_text(json.dumps(manifest), encoding='utf-8')

    def report(message, **options):
        if '等待' in message:
            (directory / f'{role}.waiting').touch()

    with (patch.object(build, 'source_manifest', return_value={'revision': 1}),
          patch.object(build, 'prepare_sources', prepare),
          patch.object(build, 'build_pygbag', return_value=target.staging),
          patch.object(build, 'finalize_webroot', publish), patch('builtins.print', report)):
        build.build_web(target, force=role == 'crash')


class BuildLockTests(unittest.TestCase):
    def test_waiter_rechecks_manifest_and_crashed_publish_can_be_rebuilt(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            args = [sys.executable, '-m', 'web.tests.test_build_lock', folder]
            processes = []
            try:
                processes.append(subprocess.Popen([*args, 'first'], cwd=build.ROOT))
                wait_for(directory / 'first.prepared')
                processes.append(subprocess.Popen([*args, 'waiter'], cwd=build.ROOT))
                wait_for(directory / 'waiter.waiting')
                self.assertFalse((directory / 'waiter.prepared').exists())
                (directory / 'release').touch()
                for process in processes:
                    self.assertEqual(process.wait(timeout=10), 0)
                self.assertFalse((directory / 'waiter.prepared').exists())
                index = directory / 'site' / 'index.html'
                self.assertEqual(index.read_text(encoding='utf-8'), 'first')

                crash = subprocess.run([*args, 'crash'], cwd=build.ROOT, timeout=10)
                self.assertEqual(crash.returncode, 17)
                self.assertEqual(index.read_text(encoding='utf-8'), 'crash')
                self.assertFalse((directory / 'manifest.json').exists())
                subprocess.run([*args, 'recovery'], cwd=build.ROOT, check=True, timeout=10)
                self.assertEqual(index.read_text(encoding='utf-8'), 'recovery')
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()
                    process.wait()


if __name__ == '__main__':
    worker(Path(sys.argv[1]), sys.argv[2])
