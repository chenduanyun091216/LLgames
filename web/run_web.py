#!/usr/bin/env python3
"""构建离线浏览器版并在局域网提供服务。"""
import argparse
import asyncio
import ipaddress
import os
import signal
import time
import errno
import socket
import ssl
import subprocess
import sys
import threading
import re
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


from .build import MAIN_BUILD, WEB_SOURCE, build_web

TLS_DIR = MAIN_BUILD.work_dir / 'tls'
GAME_PORT = 8001
SETUP_PORT = 8000
PROXY_IPV4_RANGE = ipaddress.IPv4Network('198.18.0.0/15')
WEBROOT = MAIN_BUILD.webroot


class OfflineHandler(SimpleHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            # The client closed the connection during request or response I/O.
            self.close_connection = True
        except ssl.SSLError as exc:
            if exc.reason not in ('SSLV3_ALERT_CERTIFICATE_UNKNOWN', 'TLSV1_ALERT_UNKNOWN_CA'):
                raise
            self.close_connection = True
            self.log_error('客户端拒绝了 HTTPS 证书，已关闭本次连接（%s）', exc.reason)

    def send_head(self):
        self._gzip_response = False
        self._resource_path = urlsplit(self.path).path
        original_path = self.path
        encodings = {}
        for entry in self.headers.get('Accept-Encoding', '').lower().split(','):
            name, _, quality = entry.partition(';')
            encodings[name.strip()] = quality.partition('=')[2].strip() if quality else '1'
        try:
            accepts_gzip = float(encodings.get('gzip', encodings.get('*', '0'))) > 0
        except ValueError:
            accepts_gzip = False
        if accepts_gzip:
            compressed_path = self._resource_path + '.gz'
            compressed = Path(self.translate_path(compressed_path))
            if compressed.is_file() and not self._resource_path.endswith('.tar.gz'):
                self.path = compressed_path
                self._gzip_response = True
        try:
            return super().send_head()
        finally:
            self.path = original_path

    def end_headers(self):
        path = getattr(self, '_resource_path', '')
        versioned = (re.search(r'/runtime-[0-9a-f]{16}/cdn/', path) or
                     re.search(r'/(?:ttgames|shell)-[0-9a-f]{16}\.(?:tar\.gz|js|css)$', path))
        # Apply immutable only to resources that exist; a missing deployment file must stay retryable.
        cache = ('public, max-age=31536000, immutable'
                 if versioned and Path(self.translate_path(path)).is_file() else 'no-cache')
        self.send_header('Cache-Control', cache)
        self.send_header('Vary', 'Accept-Encoding')
        if getattr(self, '_gzip_response', False):
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Access-Control-Allow-Origin', '*')
        super().end_headers()

    def guess_type(self, path):
        if path.endswith('.gz'):
            path = path[:-3]
        if path.endswith('.wasm'):
            return 'application/wasm'
        return super().guess_type(path)


class SetupHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, page, certificate):
        self.routes = {
            '/': ('text/html; charset=utf-8', page),
            '/rootCA.cer': ('application/x-x509-ca-cert', certificate),
        }
        super().__init__(*args)

    def do_HEAD(self):
        response = self.routes.get(self.path)
        if response is None:
            self.send_error(404)
            return None
        content_type, payload = response
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        return payload

    def do_GET(self):
        payload = self.do_HEAD()
        if payload is not None:
            self.wfile.write(payload)


def certificate_addresses(cert):
    if cert is not None:
        # CPython 的证书解析可读取已签发的 IP，避免主机名解析只返回虚拟网卡。
        try:
            names = ssl._ssl._test_decode_cert(os.fspath(cert)).get('subjectAltName', ())
        except (OSError, ValueError):
            names = ()
        signed_addresses = {
            address for kind, address in names
            if kind == 'IP Address' and ':' not in address and not address.startswith('127.')
        }
        return signed_addresses
    return set()


def windows_lan_addresses():
    # Enumerate active Ethernet and Wi-Fi adapters even when a VPN owns the default route.
    command = r"""
foreach ($adapter in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($adapter.OperationalStatus -ne 'Up' -or
        $adapter.NetworkInterfaceType -notmatch 'Ethernet|^Wireless80211$') { continue }
    $properties = $adapter.GetIPProperties()
    $hasGateway = [int][bool]($properties.GatewayAddresses | Where-Object {
        $_.Address.AddressFamily -eq 'InterNetwork' -and $_.Address -ne [System.Net.IPAddress]::Any
    })
    foreach ($entry in $properties.UnicastAddresses) {
        if ($entry.Address.AddressFamily -eq 'InterNetwork') {
            '{0} {1}' -f $hasGateway, $entry.Address
        }
    }
}
"""
    try:
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, text=True, check=True, timeout=5,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError):
        return []
    with_gateway, directly_connected = set(), set()
    for line in result.stdout.splitlines():
        gateway, _, raw_address = line.strip().partition(' ')
        if gateway not in ('0', '1'):
            continue
        address = ipaddress.IPv4Address(raw_address)
        if (address.is_private and address not in PROXY_IPV4_RANGE
                and not (address.is_loopback or address.is_link_local or address.is_unspecified)):
            (with_gateway if gateway == '1' else directly_connected).add(raw_address)
    return sorted(with_gateway or directly_connected)


def lan_addresses(cert=None):
    if sys.platform == 'win32':
        addresses = windows_lan_addresses()
        if addresses:
            return addresses
    if sys.platform == 'darwin':
        try:
            result = subprocess.run(['/sbin/ifconfig', '-a'], capture_output=True,
                                    text=True, check=True, timeout=5)
            addresses = set()
            for interface in re.split(r'(?m)^(?=\S)', result.stdout):
                if re.match(r'en\d+:', interface) and 'status: active' in interface:
                    addresses.update(re.findall(r'(?m)^\s+inet (\S+)', interface))
            if addresses:
                return sorted(addresses)
        except (OSError, subprocess.SubprocessError):
            pass

    # UDP connect selects a local address without sending a packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(('1.1.1.1', 443))
            address = route.getsockname()[0]
            if ipaddress.IPv4Address(address) not in PROXY_IPV4_RANGE:
                return [address]
    except OSError:
        pass

    addresses = set()
    for address in certificate_addresses(cert):
        if ipaddress.IPv4Address(address) in PROXY_IPV4_RANGE:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.bind((address, 0))
            addresses.add(address)
        except OSError:
            continue
    if addresses:
        return sorted(addresses)
    try:
        for result in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = result[4][0]
            if not address.startswith('127.') and ipaddress.IPv4Address(address) not in PROXY_IPV4_RANGE:
                addresses.add(address)
    except OSError:
        pass
    return sorted(addresses)


def release_port(port):
    """启动前强制结束指定 TCP 端口的监听进程，不依赖终端密码输入。"""
    if sys.platform == 'win32':
        return  # Windows 直接绑定端口，端口占用时由系统报告。
    try:
        result = subprocess.run(
            ['lsof', '-t', f'-iTCP:{port}', '-sTCP:LISTEN'],
            capture_output=True, text=True, timeout=5,
        )
    except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f'无法检查端口 {port}，请确认 lsof 可用且有执行权限') from exc
    if result.returncode not in (0, 1):
        raise RuntimeError(f'lsof 检查端口 {port} 失败：{result.stderr.strip()}')
    for pid in sorted({int(value) for value in result.stdout.split()}):
        if pid == os.getpid():
            continue
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            continue
        except PermissionError as exc:
            raise RuntimeError(f'没有权限结束占用端口 {port} 的进程 {pid}，请手动结束该进程') from exc
        print(f'已结束占用端口 {port} 的进程：{pid}')


def serve(host, port, tls=None, setup_port=8000, setup_certificate=None, cert=None):
    release_port(port)
    handler = partial(OfflineHandler, directory=str(WEBROOT))
    # SIGKILL 已发送后，给操作系统最多一秒释放监听套接字。
    for attempt in range(21):
        try:
            server = ThreadingHTTPServer((host, port), handler)
            break
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE or attempt == 20:
                raise
            time.sleep(0.05)
    scheme = 'https' if tls else 'http'
    setup_server = setup_thread = None
    try:
        if tls:
            server.socket = tls.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        if tls and setup_certificate is not None:
            page = (WEB_SOURCE / 'setup.html').read_text(encoding='utf-8')
            page = page.replace('__GAME_PORT__', str(server.server_port)).encode('utf-8')
            setup_handler = partial(SetupHandler, page=page, certificate=setup_certificate)
            setup_server = ThreadingHTTPServer((host, setup_port), setup_handler)
            setup_thread = threading.Thread(target=setup_server.serve_forever)
            setup_thread.start()
            print(f'证书安装入口本机地址：http://127.0.0.1:{setup_server.server_port}/')
        print(f'浏览器游戏本机地址：{scheme}://127.0.0.1:{server.server_port}/')
        signed_addresses = certificate_addresses(cert)
        for address in ([host] if host != '0.0.0.0' else lan_addresses(cert)):
            if address.startswith('127.'):
                continue
            if cert is not None and address not in signed_addresses:
                print(f'当前局域网 IP：{address}。HTTPS 证书未覆盖该地址，请重新签发证书后重启。')
                continue
            if setup_server:
                print(f'1. 首次安装证书 → http://{address}:{setup_server.server_port}/')
                print(f'2. 打开游戏 → {scheme}://{address}:{server.server_port}/')
            else:
                print(f'打开游戏 → {scheme}://{address}:{server.server_port}/')
        print('按 Ctrl+C 停止服务。')
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n网页服务已停止。')
    finally:
        server.server_close()
        if setup_server:
            if setup_thread.is_alive():
                setup_server.shutdown()
                setup_thread.join()
            setup_server.server_close()


def load_lan_tls(cert, key, ca=None):
    if any(path.resolve().is_relative_to(WEBROOT.resolve()) for path in (cert, key)):
        raise ValueError('HTTPS 证书和私钥必须放在静态站点目录之外')
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key, password=lambda: b'')
    if ca is None and cert.resolve() == (TLS_DIR / 'cert.pem').resolve():
        local_ca = TLS_DIR / 'rootCA.pem'
        if local_ca.is_file():
            ca = local_ca
    setup_certificate = None
    if ca is not None:
        pem = ca.read_text(encoding='ascii').strip()
        if not re.fullmatch(r'-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----', pem):
            raise ValueError('必须提供单个公共 PEM 证书')
        ssl.create_default_context(cadata=pem)
        setup_certificate = ssl.PEM_cert_to_DER_cert(pem)
    return tls, setup_certificate


def serve_lan_site(host, port, setup_port, tls, setup_certificate, cert):
    from online.server.serve import serve as serve_lan

    setup_server = None
    try:
        addresses = lan_addresses(cert if tls else None) if host == '0.0.0.0' else [host]
        lan_warning = ''
        if tls and cert and host == '0.0.0.0':
            signed = certificate_addresses(cert)
            covered = [address for address in addresses if address in signed]
            if covered:
                addresses = covered
            elif addresses:
                lan_warning = f'联机证书未覆盖 {addresses[0]}，请重新签发证书后重启'
        if tls and setup_certificate is not None:
            page = (WEB_SOURCE / 'setup.html').read_text(encoding='utf-8')
            page = page.replace('__GAME_PORT__', str(port)).encode('utf-8')
            handler = partial(SetupHandler, page=page, certificate=setup_certificate)
            setup_server = ThreadingHTTPServer((host, setup_port), handler)
            threading.Thread(target=setup_server.serve_forever, daemon=True).start()
        asyncio.run(serve_lan(host, port, root=WEBROOT, tls=tls, addresses=addresses,
                              lan_warning=lan_warning,
                              setup_port=setup_server.server_port if setup_server else None))
    except KeyboardInterrupt:
        pass
    finally:
        if setup_server is not None:
            setup_server.shutdown()
            setup_server.server_close()


def main():
    parser = argparse.ArgumentParser(prog='python -m web.run_web',
                                     description='构建并通过局域网 HTTPS 提供 TTgames 手机网页版本')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=GAME_PORT)
    parser.add_argument('--build-only', action='store_true')
    parser.add_argument('--force', action='store_true', help='强制重新构建网页资源')
    parser.add_argument('--cert', type=Path, default=TLS_DIR / 'cert.pem', help='HTTPS PEM 证书路径')
    parser.add_argument('--key', type=Path, default=TLS_DIR / 'key.pem', help='HTTPS PEM 私钥路径')
    parser.add_argument('--setup-port', type=int, default=SETUP_PORT, help='证书安装入口的 HTTP 端口')
    parser.add_argument('--setup-ca', type=Path, help='供手机安装的根 CA 公共 PEM 证书')
    parser.add_argument('--http', action='store_true', help='使用普通 HTTP 调试，或在 HTTPS 反向代理后运行')
    args = parser.parse_args()

    tls = setup_certificate = None
    if not args.build_only and not args.http:
        try:
            tls, setup_certificate = load_lan_tls(args.cert, args.key, args.setup_ca)
        except (OSError, ValueError) as exc:
            parser.error(f'无法加载 HTTPS 证书：{exc}。请按 README.md 的「手机 HTTPS」一节配置证书。')

    build_web(MAIN_BUILD, force=args.force)
    if not args.build_only:
        serve_lan_site(args.host, args.port, args.setup_port, tls, setup_certificate, args.cert)


if __name__ == '__main__':
    main()
