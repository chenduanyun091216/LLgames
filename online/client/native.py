"""Native LAN transport and child-process ownership."""
import asyncio
import contextlib
import errno
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import aiohttp

from online.shared.protocol import COOP_WIRE_IDS, UNIFIED_VERSION


class NativeTransport:
    def __init__(self):
        self.session = None
        self.connection = None
        self.socket = None
        self.ended = False
        self.state = None
        self.slot = 0
        self.seq = 0
        self.error = ''
        self.address = ''
        self.game_url = ''
        self.setup_url = ''
        self.entry_url = ''
        self.entry_qr = ''
        self.web_version = ''
        self.host = None
        self.host_task = None
        self.origin = ''
        self.local_tls = None
        self.orientation = 'landscape'
        self.hidden = False
        self.invite = ''
        self.leave_id = None
        self.create_id = None
        self.last_room = None

    @property
    def ready(self):
        return self.socket is not None and not self.socket.closed

    def prime_entry_preview(self):
        """Populate the LAN URL, QR matrix, and Web version before the host process starts."""
        from online.server.host import entry_qr
        from web.run_web import SETUP_PORT, TLS_DIR, WEBROOT, certificate_addresses, lan_addresses

        try:
            cert = TLS_DIR / 'cert.pem'
            addresses = lan_addresses(cert if cert.is_file() else None)
            if cert.is_file():
                signed = certificate_addresses(cert)
                covered = [address for address in addresses if address in signed]
                if covered:
                    addresses = covered
            if not addresses:
                return
            name = addresses[0]
            host = name if ':' not in name else f'[{name}]'
            url = f'http://{host}:{SETUP_PORT}/'
            qr = entry_qr(url)
            if not qr:
                return
            self.entry_url = url
            self.entry_qr = qr
            index = WEBROOT / 'index.html'
            if index.is_file():
                match = re.search(rb'id="ttgames-version"[^>]*>Web (\d{14})</small>', index.read_bytes())
                if match:
                    self.web_version = match.group(1).decode('ascii')
        except (OSError, ValueError):
            pass

    async def start_host(self):
        from web.run_web import GAME_PORT, TLS_DIR, lan_addresses

        origin = f'https://127.0.0.1:{GAME_PORT}'
        try:
            ca = TLS_DIR / 'rootCA.pem'
            trusted_ca = ca if ca.is_file() else None
            self.local_tls = ssl.create_default_context(cafile=trusted_ca)
            if await self.use_local_host(origin):
                return
            # A Web host bound to Wi-Fi can already own this machine's rooms.
            for address in await asyncio.to_thread(lan_addresses):
                if await self.use_local_host(f'https://{address}:{GAME_PORT}'):
                    return
            command = [sys.executable, '--lan-host'] if '__compiled__' in globals() or getattr(sys, 'frozen', False) else [
                sys.executable, '-m', 'online.server.serve']
            self.host = await asyncio.create_subprocess_exec(
                *command, cwd=Path(__file__).resolve().parents[2], stdout=asyncio.subprocess.PIPE,
                env=dict(os.environ, PYGAME_HIDE_SUPPORT_PROMPT='1'))
            # The first start may need to generate a CA and sign the certificate.
            info = json.loads(await asyncio.wait_for(self.host.stdout.readline(), 60))
            if trusted_ca is None and ca.is_file():
                self.local_tls = ssl.create_default_context(cafile=ca)
            if error := info.get('error'):
                if not await self.use_local_host(origin):
                    self.address = error
                return
            if not await self.use_local_host(origin):
                raise ValueError('联机网页服务未就绪')
        except (OSError, TimeoutError, ValueError, aiohttp.ClientError) as exc:
            self.address = f'联机服务启动失败：{exc}'

    async def use_local_host(self, origin):
        try:
            async with self.http().get(origin + '/health', ssl=self.local_tls) as response:
                if not response.ok:
                    raise ValueError('8001 未运行 TTgames 联机服务')
                info = await response.json()
        except aiohttp.ClientConnectorError as exc:
            # Windows IOCP may report refusal as EINVAL / ERROR_CONNECTION_REFUSED.
            if exc.errno == errno.ECONNREFUSED or getattr(exc.os_error, 'winerror', None) == 1225:
                return False
            raise
        if info.get('version') != UNIFIED_VERSION or not info.get('ready') or not info.get('url'):
            raise ValueError('8001 的 TTgames 联机服务未就绪')
        self.origin = origin
        self.game_url = info['url']
        self.setup_url = info.get('setup_url', '')
        self.entry_url = info.get('entry_url', self.setup_url or self.game_url)
        self.entry_qr = info.get('entry_qr', '')
        self.web_version = info.get('web_version', '')
        self.address = info.get('lan_warning') or self.game_url
        return True

    def open_home_link(self, url):
        import webbrowser

        webbrowser.open(url)

    def copy_invite(self):
        if sys.platform in ('darwin', 'win32'):
            command = '/usr/bin/pbcopy' if sys.platform == 'darwin' else 'clip.exe'
            subprocess.run([command], input=self.invite, text=True, timeout=2, check=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            from pygame import SCRAP_TEXT, scrap
            if not scrap.get_init():
                scrap.init()
            scrap.put(SCRAP_TEXT, self.invite.encode('utf-8'))
        return True

    def http(self):
        if self.session is None:
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8))
        return self.session

    async def request(self, path, data):
        async with self.http().post(self.target + path, json=data, headers={'Origin': self.target},
                                    ssl=self.local_tls if self.target == self.origin else True) as response:
            result = await response.json()
            if not response.ok:
                raise ValueError(result.get('error', '请求失败'))
            return result

    def begin(self, mode, value=''):
        self.reset()
        self.connection = asyncio.create_task(self.connect(mode, value))

    async def connect(self, mode, value):
        try:
            room_code = len(value) == 4 and value.isascii() and value.isdigit()
            known_host = self.last_room[0] if room_code and self.last_room and self.last_room[1] == value else ''
            if mode == 'create' or (room_code and not known_host):
                if not self.origin and self.host_task:
                    self.error = '正在准备本机联机服务…'
                    await asyncio.shield(self.host_task)
                    self.error = ''
                if not self.origin:
                    raise ValueError(self.address or '本机联机服务未就绪')
            if mode == 'create':
                self.target = self.origin
                if self.create_id is None:
                    self.create_id = secrets.token_hex(16)
                result = await self.request('/rooms', {'request_id': self.create_id})
                self.code, self.host_token, self.invite = result['code'], result['host_token'], result['invite_url']
            elif room_code:
                self.target, self.code, self.host_token = known_host or self.origin, value, None
            else:
                url = urlsplit(value if '://' in value else 'http://' + value)
                self.target = f'{url.scheme}://{url.netloc}'
                self.code = parse_qs(url.query).get('room', [''])[0]
                self.host_token = None
                if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or not self.code.isascii() or len(self.code) != 4 or not self.code.isdigit():
                    raise ValueError('请输入四位房间号或有效邀请链接')
            self.token = (self.last_room[2] if mode == 'join' and self.last_room
                          and self.last_room[:2] == (self.target, self.code) else None)
            self.room_id = None
            while True:
                rejection = None
                try:
                    rejection = await self.receive()
                except (aiohttp.ClientError, OSError, TimeoutError):
                    if self.token is None:
                        raise
                if rejection == 'invalid_reconnect_token' and self.token:
                    self.token = None
                    self.last_room = self.target, self.code, None
                    if mode == 'join' and not self.slot:
                        continue  # An explicit join can fall back to a fresh seat once.
                if rejection and (rejection != 'already_connected' or not self.token):
                    self.ended = bool(self.slot)
                    raise ValueError(rejection)
                if self.token is None:
                    raise ValueError('连接已关闭')
                self.error = '连接中断，正在重连'
                await asyncio.sleep(1)
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError) as exc:
            self.error = str(exc)

    async def receive(self):
        tls = self.local_tls if self.target == self.origin else True
        async with self.http().ws_connect(self.target + '/ws', origin=self.target, heartbeat=10,
                                          ssl=tls, compress=15,
                                          max_msg_size=16 * 1024 * 1024) as ws:
            self.socket = ws
            self.seq = 0
            hello = {'type': 'hello', 'version': UNIFIED_VERSION, 'code': self.code,
                     'extra_modes': dict.fromkeys(COOP_WIRE_IDS.values(), 1)}
            if self.token:
                hello['token'] = self.token
            elif self.host_token:
                hello['host_token'] = self.host_token
            await ws.send_json(hello)
            welcomed = False
            try:
                async for packet in ws:
                    if packet.type != aiohttp.WSMsgType.TEXT:
                        break
                    msg = packet.json()
                    if msg['type'] == 'welcome':
                        self.slot, self.token, self.room_id = msg['slot'], msg['token'], msg['room_id']
                        self.last_room = self.target, self.code, self.token
                        self.host_token = None
                        welcomed = True
                        self.error = ''
                        await ws.send_json({'type': 'orientation', 'orientation': self.orientation})
                    elif msg['type'] == 'state':
                        self.state = msg
                    elif msg['type'] == 'error':
                        self.error = msg['error']
                        if not welcomed:
                            return self.error
                if ws.close_code == 1001:
                    self.ended = True
                    raise ValueError('房间已关闭')
            finally:
                self.socket = None

    def send(self, message):
        ws = self.socket
        if not ws or ws.closed or not self.slot:
            return
        if message['type'] in ('action', 'input','mode_input','mode_action'):
            if self.state is None:
                return
            self.seq += 1
            message = dict(message, seq=self.seq, match_id=self.state['match_id'])
        async def send():
            with contextlib.suppress(aiohttp.ClientError, ConnectionError, RuntimeError):
                await ws.send_json(message)
        asyncio.create_task(send())
        return message.get("seq")

    async def leave(self):
        if self.leave_id is None:
            self.leave_id = secrets.token_hex(16)
        try:
            await self.request('/rooms/leave', {'token': self.token, 'room_id': self.room_id,
                                                'request_id': self.leave_id})
        except (aiohttp.ClientError, ValueError, TimeoutError) as exc:
            self.error = str(exc)
            return False
        self.create_id = self.leave_id = None
        self.last_room = self.target, self.code, None
        self.reset()
        return True

    def reset(self):
        if self.connection:
            self.connection.cancel()
        self.socket = self.connection = self.state = None
        self.slot = 0
        self.ended = False
        self.error = ''
        self.invite = ''

    async def close(self):
        if self.slot and not self.ended:
            await self.leave()
        self.reset()
        if self.host_task:
            self.host_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.host_task
        if self.session:
            await self.session.close()
        if self.host and self.host.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.host.terminate()
            try:
                await asyncio.wait_for(self.host.wait(), 3)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self.host.kill()
                await self.host.wait()
