import gzip
import os
import socket
import ssl
import struct
import tempfile
import threading
import unittest
import urllib.request
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from online.tools.build_web import PREVIEW_BUILD
from web import build, run_web
from web.build import MAIN_BUILD, prepare_image
from web.lan_entry import setup_listener
from web.run_web import OfflineHandler


class WebServerTests(unittest.TestCase):
    def test_entry_points_show_beijing_build_time_and_cache_tracks_content(self):
        from PIL import Image

        instant = datetime(2026, 11, 22, 9, 37, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.mkdir()
            (source / 'index.html').write_text('<html><head>'
                                                '<link rel="icon" href="favicon.png" sizes="16x16"></head><body>'
                                                '<div id="infobox">Loading, please wait ...</div>'
                                                'ttgames.tar.gz</body></html>')
            output = root / 'web'
            target = replace(MAIN_BUILD, webroot=output, manifest=root / 'manifest.json')
            with patch.object(build, 'package_runtime'), patch.object(build.time, 'time', return_value=instant.timestamp()):
                cache_names = []
                for payload in (b'first', b'second'):
                    (source / 'ttgames.tar.gz').write_bytes(payload)
                    build.finalize_webroot(target, source, {})
                    html = (output / 'index.html').read_text(encoding='utf-8')
                    self.assertIn('id="ttgames-version" hidden>Web 20261122173700</small>', html)
                    self.assertIn('id="ttgames-startup-art"', html)
                    self.assertEqual((output / 'play.html').read_text(encoding='utf-8'), html)
                    self.assertEqual((output / 'latest.html').read_text(encoding='utf-8'), html)
                    worker = (output / 'sw.js').read_text(encoding='utf-8')
                    self.assertEqual(html.count('rel="icon"'), 1)
                    for icon_pattern, size in (('favicon-*.png', 96), ('apple-touch-icon-*.png', 180)):
                        icon_path, = output.glob(icon_pattern)
                        self.assertIn(f'href="{icon_path.name}"', html)
                        self.assertIn(f'"{icon_path.name}"', worker)
                        with Image.open(icon_path) as icon:
                            self.assertEqual(icon.size, (size, size))
                    startup = sorted(path.name for path in output.glob('startup-*.jpg'))
                    self.assertEqual(len(startup), 3)
                    self.assertIn('media="(min-aspect-ratio: 2/1)"', html)
                    self.assertTrue(all(name in html and name in worker for name in startup))
                    cache_names.append(next(line for line in worker.splitlines() if line.startswith('const version =')))
                self.assertNotEqual(*cache_names)
                preview = replace(PREVIEW_BUILD, webroot=root / 'preview', manifest=root / 'preview.json')
                (source / 'ttgames.tar.gz').write_bytes(b'preview')
                build.finalize_webroot(preview, source, {})
                self.assertFalse((preview.webroot / 'play.html').exists())
                html = (preview.webroot / 'index.html').read_text(encoding='utf-8')
                self.assertIn('<head><script src="bridge.js"></script>', html)
                self.assertTrue((preview.webroot / 'bridge.js').is_file())

    def test_tls_key_cannot_be_loaded_from_public_build(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            published = root / 'web'
            published.mkdir()
            key = published / 'server.key'
            with patch.object(run_web, 'WEBROOT', published):
                with self.assertRaisesRegex(ValueError, '静态'):
                    run_web.load_lan_tls(root / 'server.pem', key)

    def test_web_startup_signs_only_with_the_default_https_configuration(self):
        configurations = [
            ([], 'default'),
            (['--cert', 'custom.pem'], 'custom'),
            (['--key', 'custom.key'], 'custom'),
            (['--setup-ca', 'custom-ca.pem'], 'custom'),
            (['--http'], None),
            (['--build-only'], None),
        ]
        for arguments, loader in configurations:
            with self.subTest(arguments=arguments), patch('sys.argv', ['run_web', *arguments]), \
                    patch.object(run_web, 'load_default_lan_tls', return_value=(None, None)) as default, \
                    patch.object(run_web, 'load_lan_tls', return_value=(None, None)) as custom, \
                    patch.object(run_web, 'build_web'), patch.object(run_web, 'serve_lan_site'):
                run_web.main()
                self.assertEqual(default.called, loader == 'default')
                self.assertEqual(custom.called, loader == 'custom')

    def test_lan_addresses_use_current_network_instead_of_stale_certificate_ip(self):
        certificate = {'subjectAltName': (('IP Address', '172.20.10.3'),)}
        interfaces = ('en0: flags=1<UP>\n\tinet 192.168.1.10 netmask 0xffffff00\n'
                      '\tstatus: active\nutun8: flags=1<UP>\n\tinet 172.29.0.1\n')
        with patch.object(run_web.sys, 'platform', 'darwin'), \
                patch.object(run_web.subprocess, 'run') as ifconfig, \
                patch.object(ssl._ssl, '_test_decode_cert', return_value=certificate):
            ifconfig.return_value.stdout = interfaces
            self.assertEqual(run_web.lan_addresses(Path('cert.pem')), ['192.168.1.10'])

    def test_windows_lan_address_prefers_wifi_over_virtual_adapters_and_vpn_route(self):
        with patch.object(run_web.sys, 'platform', 'win32'), \
                patch.object(run_web.subprocess, 'run') as powershell, \
                patch.object(socket, 'socket') as route:
            powershell.return_value.stdout = '0 172.17.16.1\n1 198.18.0.1\n1 192.168.0.111\n'
            self.assertEqual(run_web.lan_addresses(Path('cert.pem')), ['192.168.0.111'])
            route.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows locks the current directory')
    def test_prepare_sources_reuses_staging_held_open_on_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            target = replace(MAIN_BUILD, work_dir=Path(directory).resolve())
            staging = target.staging
            staging.mkdir()
            stale = staging / 'stale'
            stale.mkdir()
            (stale / 'asset.png').touch()
            (staging / 'stale.txt').touch()
            previous_directory = Path.cwd()
            os.chdir(staging)
            try:
                with patch.multiple(build, IMAGE_SOURCE=staging / 'images',
                                    SOURCE_FILES=(), CUTSCENE_SOURCES=()), \
                        patch.object(build, 'download', side_effect=RuntimeError('stop before download')):
                    with self.assertRaisesRegex(RuntimeError, 'stop before download'):
                        build.prepare_sources(target)
                self.assertFalse(stale.exists())
                self.assertFalse((staging / 'stale.txt').exists())
                self.assertTrue((staging / 'main.py').is_file())
            finally:
                os.chdir(previous_directory)

    def test_tls_certificate_rejection_logs_without_traceback(self):
        handler = OfflineHandler.__new__(OfflineHandler)
        error = ssl.SSLError('certificate unknown')
        error.reason = 'SSLV3_ALERT_CERTIFICATE_UNKNOWN'
        with patch.object(SimpleHTTPRequestHandler, 'handle', side_effect=error), \
                patch.object(handler, 'log_error') as log_error:
            handler.handle()
            self.assertTrue(handler.close_connection)
            log_error.assert_called_once()
            error.reason = 'UNEXPECTED_MESSAGE'
            with self.assertRaises(ssl.SSLError):
                handler.handle()

    def test_setup_serves_only_guide_and_public_certificate(self):
        with setup_listener('127.0.0.1', 0, 8129, b'public certificate') as port:
            base = f'http://127.0.0.1:{port}'
            with urllib.request.urlopen(base + '/?room=0123') as response:
                self.assertIn(b"const gamePort = '8129'", response.read())
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
            with urllib.request.urlopen(base + '/rootCA.cer') as response:
                self.assertEqual(response.headers.get_content_type(), 'application/x-x509-ca-cert')
                self.assertEqual(response.read(), b'public certificate')
            for path in ('/key.pem', '/rootCA-key.pem', '/index.html', '/sw.js'):
                with self.assertRaises(urllib.error.HTTPError) as missing:
                    urllib.request.urlopen(base + path)
                self.assertEqual(missing.exception.code, 404)

    def test_web_images_downsample_sprite_frames_and_bound_background_size(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, source_size, default_size, hd_size in (
                ('anim_player1_run.png', (2880, 720), (288, 288), (384, 384)),
                ('bg1.png', (2880, 720), (1620, 405), (2160, 540)),
                ('bg2.png', (1920, 2880), (1200, 1800), (1600, 2400)),
            ):
                source = root / name
                Image.new('RGBA', source_size, (10, 20, 30, 150)).save(source)
                output = root / 'output'
                output.mkdir(exist_ok=True)
                hd_output = root / 'hd'
                prepare_image(source, output, hd_output)
                for directory, expected_size in ((output, default_size), (hd_output, hd_size)):
                    if name.startswith('anim'):
                        for index in range(4):
                            with Image.open(directory / source.stem / f'{index}.png') as image:
                                self.assertEqual(image.size, expected_size)
                                self.assertEqual(image.getpixel((0, 0)), (10, 20, 30, 150))
                    else:
                        with Image.open(directory / source.with_suffix('.jpg').name) as image:
                            self.assertEqual(image.size, expected_size)
                            self.assertEqual(image.format, 'JPEG')
                with Image.open(source) as image:
                    self.assertEqual(image.size, source_size)

    def test_evacuation_paintings_are_native_pngs_shared_by_both_quality_tiers(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('evacuation-harbor.png', 'evacuation-harbor-rescue.png'):
                source = root / name
                Image.new('RGB', (1672, 941), (26, 82, 91)).save(source)
                prepare_image(source, root / 'standard', root / 'hd')
                self.assertEqual((root / 'standard' / name).read_bytes(), source.read_bytes())
                self.assertFalse((root / 'hd' / name).exists())
                self.assertFalse((root / 'standard' / source.with_suffix('.jpg').name).exists())

    def test_high_resolution_evacuation_png_has_native_hd_and_smaller_default(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'evacuation-skyisland.png'
            Image.new('RGB', (3072, 1728), (26, 82, 91)).save(source)
            prepare_image(source, root / 'standard', root / 'hd')
            self.assertEqual((root / 'hd' / source.name).read_bytes(), source.read_bytes())
            with Image.open(root / 'standard' / source.name) as image:
                self.assertEqual(image.size, (1672, 940))
                self.assertEqual(image.format, 'PNG')

    def test_replacing_the_pc_pack_cannot_change_staged_web_images(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            standard = root / 'assets' / 'images'
            large = standard.with_name('images_lg')
            sprite = Path('enemies/enemy_sample.png')
            for pack in (standard, large):
                (pack / sprite).parent.mkdir(parents=True)
            Image.new('RGBA', (800, 600), (0, 255, 0, 128)).save(standard / sprite)
            Image.new('RGBA', (960, 720), 'red').save(large / sprite)

            def staged_images(work_dir):
                build.prepare_game_images(work_dir)
                return {p.relative_to(work_dir): p.read_bytes() for p in work_dir.rglob('*.png')}

            with patch.object(build, 'IMAGE_SOURCE', standard):
                before = staged_images(root / 'before')
                large.rename(large.with_name('original-4k'))
                (large / sprite).parent.mkdir(parents=True)
                Image.new('RGBA', (1200, 800), 'blue').save(large / sprite)
                after = staged_images(root / 'after')

            self.assertEqual(set(before), {Path('assets/images') / sprite, Path('assets/images-hd') / sprite})
            self.assertEqual(before, after)

    def test_level_card_portrait_is_packaged_at_display_size_with_alpha(self):
        from PIL import Image
        from game_core.asset_loader import level_title_preview_path
        from game_core.game import level_title_assets

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            images, hd = root / 'images', root / 'images-hd'
            name = level_title_assets(6)[-1]
            original = hd / 'bosses' / 'boss' / 'boss.png'
            original.parent.mkdir(parents=True)
            image = Image.new('RGBA', (1000, 1000))
            image.paste((128, 80, 200, 192), (100, 200, 900, 600))
            image.save(original)

            build.prepare_level_title_images(images, hd)

            with Image.open(images / level_title_preview_path(name)) as card:
                self.assertEqual(card.size, (416, 208))
                self.assertEqual(card.getpixel((208, 104))[3], 192)
                for actual, expected in zip(card.getpixel((208, 104))[:3], (128, 80, 200)):
                    self.assertAlmostEqual(actual, expected, delta=1)
            with Image.open(original) as battle_art:
                self.assertEqual(battle_art.size, (1000, 1000))

    def test_web_atlas_preserves_each_frame_without_blending_into_its_neighbor(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'anim_boss_ancient_whale.png'
            columns, rows, edge = 8, 6, 450
            original = Image.new('RGBA', (columns * edge, rows * edge))
            colors = [(index * 3, 20, 30, 150) for index in range(columns * rows)]
            for index, color in enumerate(colors):
                x, y = index % columns * edge, index // columns * edge
                original.paste(color, (x, y, x + edge, y + edge))
            original.save(source)
            output = root / 'output'
            output.mkdir()
            hd_output = root / 'hd'
            prepare_image(source, output, hd_output)
            for directory, cell in ((output, 336), (hd_output, 448)):
                with Image.open(directory / source.name) as image:
                    self.assertEqual(image.size, (columns * cell, rows * cell))
                    for index, color in enumerate(colors):
                        x, y = index % columns * cell, index // columns * cell
                        frame = image.crop((x, y, x + cell, y + cell))
                        self.assertEqual(frame.getextrema()[3], (150, 150))
                        self.assertEqual(frame.getpixel((0, 0)), frame.getpixel((cell - 1, cell - 1)))
                        self.assertLessEqual(abs(frame.getpixel((0, 0))[0] - color[0]), 1)
            with Image.open(source) as image:
                self.assertEqual(image.size, original.size)

    def test_shieldfish_web_poses_preserve_row_order_and_transparency(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'anim_boss_shieldfish.png'
            atlas = Image.new('RGBA', (6 * 8, 5 * 4))
            for index in range(30):
                atlas.putpixel((index % 6 * 8, index // 6 * 4), (index, 20, 30, 150))
            atlas.save(source)
            output = root / 'standard'
            prepare_image(source, output, root / 'hd')
            for index in range(30):
                with Image.open(output / source.stem / f'{index}.png') as pose:
                    self.assertEqual(pose.size, (8, 4))
                    self.assertEqual(pose.getpixel((0, 0)), (index, 20, 30, 150))
                    self.assertEqual(pose.getpixel((7, 3))[3], 0)

    def test_client_reset_during_request_line_is_quiet(self):
        connected = threading.Event()

        class ResetHandler(OfflineHandler):
            def setup(self):
                super().setup()
                connected.set()

        with HTTPServer(('127.0.0.1', 0), ResetHandler) as server, patch.object(server, 'handle_error') as log_error:
            server.timeout = 3
            with socket.create_connection(server.server_address, timeout=3) as client:
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                self.assertTrue(connected.wait(3))
                client.sendall(b'GET / HTTP/1.1')
            worker.join(3)
            self.assertFalse(worker.is_alive())
            log_error.assert_not_called()

    def test_runtime_compression_and_cache_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            payload = b'wasm-runtime' * 100
            path = Path(directory) / 'main.wasm'
            path.write_bytes(payload)
            path.with_suffix('.wasm.gz').write_bytes(gzip.compress(payload))
            server = ThreadingHTTPServer(('127.0.0.1', 0),
                                         partial(OfflineHandler, directory=directory))
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f'http://127.0.0.1:{server.server_port}/main.wasm'
                request = urllib.request.Request(url, headers={'Accept-Encoding': 'gzip'})
                with urllib.request.urlopen(request) as response:
                    self.assertEqual(response.headers['Content-Type'], 'application/wasm')
                    self.assertEqual(response.headers['Content-Encoding'], 'gzip')
                    self.assertEqual(response.headers['Cache-Control'], 'no-cache')
                    modified = response.headers['Last-Modified']
                    self.assertEqual(gzip.decompress(response.read()), payload)
                with urllib.request.urlopen(url) as response:
                    self.assertIsNone(response.headers['Content-Encoding'])
                    self.assertEqual(response.read(), payload)
                request.add_header('If-Modified-Since', modified)
                with self.assertRaises(urllib.error.HTTPError) as result:
                    urllib.request.urlopen(request)
                self.assertEqual(result.exception.code, 304)
            finally:
                server.shutdown()
                thread.join()
                server.server_close()


    def test_versioned_files_cache_without_caching_html_or_missing_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('index.html', 'sw.js', 'ttgames-0123456789abcdef.tar.gz',
                         'shell-0123456789abcdef.css', 'runtime-0123456789abcdef/cdn/main.wasm'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'payload')
            wasm = root / 'runtime-0123456789abcdef/cdn/main.wasm.gz'
            wasm.write_bytes(gzip.compress(b'payload'))
            handler = partial(OfflineHandler, directory=directory)
            with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    base = f'http://127.0.0.1:{server.server_port}/'
                    for name in ('', 'index.html', 'sw.js'):
                        with urllib.request.urlopen(base + name) as response:
                            self.assertEqual(response.headers['Cache-Control'], 'no-cache')
                    for name in ('ttgames-0123456789abcdef.tar.gz', 'shell-0123456789abcdef.css',
                                 'runtime-0123456789abcdef/cdn/main.wasm?check=1'):
                        request = urllib.request.Request(base + name, headers={'Accept-Encoding': 'gzip;q=0'})
                        with urllib.request.urlopen(request) as response:
                            self.assertIn('immutable', response.headers['Cache-Control'])
                            self.assertIsNone(response.headers['Content-Encoding'])
                    request = urllib.request.Request(base + 'runtime-0123456789abcdef/cdn/main.wasm?check=1',
                                                     headers={'Accept-Encoding': 'gzip'})
                    with urllib.request.urlopen(request) as response:
                        self.assertEqual(response.headers['Content-Encoding'], 'gzip')
                        self.assertEqual(gzip.decompress(response.read()), b'payload')
                    with self.assertRaises(urllib.error.HTTPError) as missing:
                        urllib.request.urlopen(base + 'ttgames-9999999999999999.tar.gz')
                    self.assertEqual(missing.exception.code, 404)
                    self.assertEqual(missing.exception.headers['Cache-Control'], 'no-cache')
                finally:
                    server.shutdown()
                    worker.join()


class WindowsPortTests(unittest.TestCase):
    def test_windows_does_not_run_posix_port_cleanup(self):
        from web.run_web import release_port
        with patch('web.run_web.sys.platform', 'win32'), \
                patch('web.run_web.subprocess.run') as run, patch('web.run_web.os.kill') as kill:
            release_port(8000)
        run.assert_not_called()
        kill.assert_not_called()


@patch('web.run_web.sys.platform', 'linux')
@patch('web.run_web.signal.SIGKILL', 9, create=True)
class PortCleanupTests(unittest.TestCase):
    def test_kills_only_listening_processes_on_requested_port(self):
        import signal
        from unittest.mock import patch
        from web.run_web import release_port
        with patch('web.run_web.subprocess.run') as run, \
                patch('web.run_web.os.kill') as kill:
            run.return_value.returncode = 0
            run.return_value.stdout = '12345\n12345\n'
            release_port(8000)
        self.assertEqual(run.call_args.args[0],
                         ['lsof', '-t', '-iTCP:8000', '-sTCP:LISTEN'])
        kill.assert_called_once_with(12345, signal.SIGKILL)

    def test_missing_lsof_and_permission_errors_are_explicit(self):
        from unittest.mock import patch
        from web.run_web import release_port
        with patch('web.run_web.subprocess.run', side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, 'lsof'):
                release_port(8000)
        with patch('web.run_web.subprocess.run') as run, \
                patch('web.run_web.os.kill', side_effect=PermissionError):
            run.return_value.returncode = 0
            run.return_value.stdout = '12345\n'
            with self.assertRaisesRegex(RuntimeError, '权限'):
                release_port(8000)

    def test_process_that_already_exited_is_ignored(self):
        from unittest.mock import patch
        from web.run_web import release_port
        with patch('web.run_web.subprocess.run') as run, \
                patch('web.run_web.os.kill', side_effect=ProcessLookupError):
            run.return_value.returncode = 0
            run.return_value.stdout = '12345\n'
            release_port(8000)
