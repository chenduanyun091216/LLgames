"""Serve the integrated build without taking over an occupied port."""
import asyncio
import errno
import ipaddress
import json
import signal
import sys
from pathlib import Path

from aiohttp import web

from .app import HOST_KEY
from .host import app_join_address, create_app_join_entry, create_host

WEBROOT = Path(__file__).resolve().parents[2] / 'build' / 'web-offline'


async def serve(host, port, *, root=WEBROOT, tls=None, addresses=(), lan_warning='',
                setup_port=None, setup_certificate=None):
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    signal_installed = False
    try:
        loop.add_signal_handler(signal.SIGTERM, stopping.set)
        signal_installed = True
    except (NotImplementedError, RuntimeError):
        pass
    if not (root / 'index.html').is_file():
        raise FileNotFoundError(f'缺少 Web 构建：{root}')
    ip = ipaddress.ip_address(host)
    if not (ip.is_private or ip.is_loopback or ip.is_unspecified) or ip.is_multicast:
        raise ValueError('联机服务只监听局域网地址')
    app = create_host(root, lan_warning=lan_warning, setup_certificate=setup_certificate)
    room_host = app[HOST_KEY]
    runner = web.AppRunner(app)
    app_runner = None
    await runner.setup()
    try:
        site = web.TCPSite(runner, host, port, ssl_context=tls)
        await site.start()
        port = site.port
        scheme = 'https' if tls else 'http'
        names = [host] if not ip.is_unspecified else [*addresses, '127.0.0.1']
        if app_join_address(names[0]):
            app_runner = web.AppRunner(create_app_join_entry(room_host))
            await app_runner.setup()
            await web.TCPSite(app_runner, host, 0).start()
            room_host.app_port = app_runner.addresses[0][1]
        names = [name if ':' not in name else f'[{name}]' for name in names]
        urls = [f'{scheme}://{name}:{port}/' for name in names]
        room_host.public_url = urls[0]
        if tls and setup_port is not None:
            # Both browser origins attach to the same application and room.
            entry = web.TCPSite(runner, host, setup_port)
            await entry.start()
            room_host.setup_url = f'http://{names[0]}:{entry.port}/'
            room_host.play_url = room_host.setup_url + 'play.html'
        print(json.dumps({'port': port, 'urls': urls, 'app_port': room_host.app_port,
                          'entry_url': room_host.entry_url}), flush=True)
        if lan_warning:
            print(lan_warning, file=sys.stderr, flush=True)
        await stopping.wait()
    finally:
        if signal_installed:
            loop.remove_signal_handler(signal.SIGTERM)
        if app_runner is not None:
            if room_host.room:
                await room_host.dispose(room_host.room)
            await app_runner.cleanup()
        await runner.cleanup()


def run_native_host():
    from web.run_web import GAME_PORT, SETUP_PORT, TLS_DIR, load_default_lan_tls, serve_lan_site

    cert = TLS_DIR / 'cert.pem'
    try:
        tls, setup_certificate = load_default_lan_tls(require_ca=True)
        serve_lan_site('0.0.0.0', GAME_PORT, SETUP_PORT, tls, setup_certificate, cert)
    except (OSError, ValueError) as exc:
        message = f'HTTPS 联机服务启动失败：{exc}'
        if isinstance(exc, OSError) and exc.errno == errno.EADDRINUSE:
            message = f'联机端口 {SETUP_PORT} 或 {GAME_PORT} 已被占用'
        print(json.dumps({'error': message}), flush=True)


if __name__ == '__main__':
    run_native_host()
