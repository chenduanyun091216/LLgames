"""HTTP entry page and public certificate download for the LAN game."""
import threading
from contextlib import contextmanager
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def render_setup_page(game_port, *, launcher=False, has_certificate=True):
    page = Path(__file__).with_name('setup.html').read_text(encoding='utf-8')
    return (page.replace('__GAME_PORT__', str(game_port or ''))
            .replace('__LAUNCHER__', str(launcher).lower())
            .replace('__HAS_CERTIFICATE__', str(has_certificate).lower()))


class SetupHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, page, certificate):
        self.routes = {
            '/': ('text/html; charset=utf-8', page),
            '/rootCA.cer': ('application/x-x509-ca-cert', certificate),
        }
        super().__init__(*args)

    def do_HEAD(self):
        path = self.path.partition('?')[0]
        response = self.routes.get(path)
        if response is None:
            self.send_error(404)
            return None
        content_type, payload = response
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        if path == '/':
            self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.end_headers()
        return payload

    def do_GET(self):
        payload = self.do_HEAD()
        if payload is not None:
            self.wfile.write(payload)


@contextmanager
def setup_listener(host, port, game_port, certificate):
    page = render_setup_page(game_port).encode('utf-8')
    handler = partial(SetupHandler, page=page, certificate=certificate)
    with ThreadingHTTPServer((host, port), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()
