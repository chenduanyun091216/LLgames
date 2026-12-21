"""One reserved room behind the unified PC/Web entry points."""
import asyncio
import contextlib
import hashlib
import ipaddress
import re
import secrets
import time
from functools import lru_cache
from urllib.parse import urlsplit

from aiohttp import web
from qrcode import QRCode

from online.shared.protocol import COOP_MODES, COOP_WIRE_IDS, MAX_MESSAGE, UNIFIED_VERSION, ProtocolError, valid_id
from web.lan_entry import render_setup_page
from .app import HOST_KEY, Peer, Room, guard, static_file, websocket


@lru_cache(maxsize=4)
def entry_qr(url):
    if not url or ipaddress.ip_address(urlsplit(url).hostname).is_loopback:
        return ''
    code = QRCode()
    code.add_data(url)
    return '\n'.join(''.join('1' if dark else '0' for dark in row) for row in code.get_matrix())


class MatchRoom(Room):
    max_players = 4

    def __init__(self, request_id, now):
        super().__init__()
        self.id = secrets.token_hex(16)
        self.host_token = secrets.token_urlsafe(32)
        self.request_id = request_id
        self.created = now
        self.mode = 'campaign'
        self.start_level = 1
        self.revision = 0
        self.notices = {}

    def snapshot(self):
        state = super().snapshot()
        available_modes = [mode for mode in COOP_MODES if self.mode_available(mode)]
        state.update(version=UNIFIED_VERSION, mode=self.mode, start_level=self.start_level, owner_slot=self.owner_slot,
                     settings_revision=self.revision, notices=list(self.notices.values()),
                     extra_modes=list(COOP_WIRE_IDS.values()), available_modes=available_modes,
                     max_players=self.max_players,
                     can_start=(self.game is None and self.players_ready() and not state['paused']
                                and (self.mode not in COOP_MODES or self.mode in available_modes)))
        return state

    def mode_available(self, mode):
        return len(self.players) >= 2 and all(mode in p.mode_caps for p in self.players)

    def start(self, difficulty):
        super().start(difficulty, mode=self.mode, start_level=self.start_level,
                      player_slots=tuple(p.slot for p in self.players))
        self.notices.clear()

    def advance(self):
        if self.mode == 'infinite':
            self.game.step(paused=self.pause_reason() is not None)
        else:
            super().advance()

    def handle(self, peer, message):
        kind = message['type']
        if kind == 'mode_caps':
            peer.mode_caps = peer.mode_caps.intersection(message['modes'])
            return None
        if kind == 'room_settings':
            if peer.slot != self.owner_slot:
                return 'host_only'
            if self.game is not None:
                return 'match_in_progress'
            if message['mode'] in COOP_MODES and not self.mode_available(message['mode']):
                return 'unsupported_mode'
            settings = (message['mode'], message['orientation'],
                        message.get('difficulty', 'hard'), message.get('start_level', 1))
            from game_core.config import LEVEL_CONFIGS
            if not 1 <= settings[3] <= len(LEVEL_CONFIGS):
                return 'invalid_start_level'
            if settings != (self.mode, self.orientation, self.difficulty, self.start_level):
                self.mode, self.orientation, self.difficulty, self.start_level = settings
                self.revision += 1
                for player in self.players:
                    player.ready = False
            return None
        if kind in ('ready', 'start') and message['settings_revision'] != self.revision:
            return 'settings_changed'
        if kind == 'start':
            if self.mode in COOP_MODES and len(self.players) >= 2 and not self.mode_available(self.mode):
                return 'unsupported_mode'
            message = dict(message, difficulty=self.difficulty)
        if (kind == 'action' and message['action'] == 'continue'
                and self.mode == 'infinite' and self.game is not None):
            if message['match_id'] != self.match_id or message['seq'] <= peer.seq:
                return 'stale_action'
            peer.seq = message['seq']
            return self.game.action(peer.slot, 'continue')
        if kind == 'ack_notice':
            event = self.notices.get(peer.slot)
            if event and message['match_id'] == self.match_id and event['event_id'] == message['event_id']:
                del self.notices[peer.slot]
            return None
        return super().handle(peer, message)

    def add(self, peer, replacing=None):
        if self.game:
            self.game.add_player(peer.slot)
        if replacing is not None:
            self._forget_peer(replacing)
        self.players.append(peer)
        self.players.sort(key=lambda p: p.slot)

    def _forget_peer(self, peer):
        self.players.remove(peer)
        self.notices.pop(peer.slot, None)
        if peer.slot == self.owner_slot and self.players:
            owner = next((p for p in self.players if p.ws is not None), self.players[0])
            self.owner_slot = owner.slot

    def remove(self, peer):
        if self.game:
            self.game.remove_player(peer.slot)
        self._forget_peer(peer)
        if self.game:
            for player in self.players:
                self.notices[player.slot] = {
                    'event_id': secrets.token_hex(16), 'recipient_slot': player.slot,
                }


class Host:
    version = UNIFIED_VERSION

    def __init__(self, static_root, clock=time.monotonic, reservation=60, reconnect=120, lan_warning=''):
        self.static_root = static_root.resolve()
        self.clock = clock
        self.reservation = reservation
        self.reconnect = reconnect
        self.room = None
        self.public_url = ''
        self.setup_url = ''
        self.play_url = ''
        self.app_port = None
        self.lan_warning = lan_warning
        self.attempts = {}
        self.receipts = {}

    @property
    def entry_url(self):
        return self.setup_url or ('' if self.lan_warning else self.public_url)

    def limited(self, address):
        now = self.clock()
        self.attempts = {key: value for key, value in self.attempts.items() if now - value[0] < 10}
        start, count = self.attempts.get(address, (now, 0))
        self.attempts[address] = start, count + 1
        return count >= 30

    def admit(self, hello):
        room = self.room
        if room is None or not secrets.compare_digest(room.code, hello['code']):
            raise ProtocolError('wrong_room_code')
        token = hello.get('token')
        host_token = hello.get('host_token')
        if token:
            peer = next((p for p in room.players if secrets.compare_digest(p.token, token)), None)
            if peer is None:
                raise ProtocolError('invalid_reconnect_token')
        elif host_token:
            if room.host_token is None or not secrets.compare_digest(room.host_token, host_token):
                raise ProtocolError('invalid_host_token')
            peer = next((p for p in room.players if p.slot == 1), None)
            if peer is None:
                peer = Peer(1, mode_caps=self.mode_caps(hello))
                room.add(peer)
        else:
            peer = self.admit_guest(room, hello)
        if peer.ws is not None:
            raise ProtocolError('already_connected')
        if room.game and room.mode in COOP_MODES and room.mode not in self.mode_caps(hello):
            raise ProtocolError('unsupported_mode')
        peer.mode_caps = self.mode_caps(hello)
        return room, peer

    @staticmethod
    def mode_caps(hello):
        capabilities = hello.get('extra_modes', {})
        return frozenset(mode for mode, wire_id in COOP_WIRE_IDS.items() if capabilities.get(wire_id) == 1)

    def admit_guest(self, room, hello):
        modes = self.mode_caps(hello)
        replacing = None
        playing = room.game is not None
        if playing:
            if room.failed:
                raise ProtocolError('server_error')
            if room.game.phase != 'playing':
                raise ProtocolError('match_ended')
            if room.mode in COOP_MODES and room.mode not in modes:
                raise ProtocolError('unsupported_mode')
            # Fill a disconnected seat first so an entrant with only the code
            # can end the wait without taking over the prior player's identity.
            replacing = min((p for p in room.players if p.dropped_at is not None),
                            key=lambda p: (p.dropped_at, p.slot), default=None)
        occupied = {p.slot for p in room.players}
        slot = replacing.slot if replacing else next(
            (s for s in range(1 if playing else 2, room.max_players + 1) if s not in occupied), None)
        if slot is None:
            raise ProtocolError('room_full')
        peer = Peer(slot, ready=playing, mode_caps=modes)
        room.add(peer, replacing)
        return peer

    async def dispose(self, room):
        if self.room is room:
            self.room = None
        room.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await room.task
        for peer in room.players:
            if peer.ws is not None:
                await peer.ws.close(code=1001, message=b'Room closed')

    async def remove(self, room, peer):
        if room.game or peer.slot != room.owner_slot:
            room.remove(peer)
            if room.players:
                room.broadcast()
                return
        await self.dispose(room)

    async def maintain(self):
        while True:
            await asyncio.sleep(.25)
            now = self.clock()
            self.receipts = {key: at for key, at in self.receipts.items() if now - at < self.reconnect}
            room = self.room
            if room is None:
                continue
            if room.host_token is not None and now - room.created >= self.reservation:
                await self.dispose(room)
                continue
            for peer in tuple(room.players):
                if peer.dropped_at is not None and now - peer.dropped_at >= self.reconnect:
                    await self.remove(room, peer)
                    if self.room is not room:
                        break


APP_JOIN_NETWORKS = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))


def app_join_address(value, *, loopback=False):
    try:
        address = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        return False
    return (loopback and address.is_loopback) or any(address in network for network in APP_JOIN_NETWORKS)


@web.middleware
async def app_join_guard(request, handler):
    destination = request.host.partition(':')[0]
    if (request.headers.get('X-TTgames-App') != '1'
            or not app_join_address(destination, loopback=True)
            or not app_join_address(request.remote, loopback=True)):
        raise web.HTTPForbidden(text='Local TTgames app connection required')
    return await handler(request)


async def leave_room(request):
    host = request.app[HOST_KEY]
    if host.limited(request.remote):
        return web.json_response({'error': 'rate_limit'}, status=429)
    try:
        body = await request.json()
    except (ValueError, UnicodeError):
        return web.json_response({'error': 'invalid_json'}, status=400)
    if not isinstance(body, dict) or not all(valid_id(body.get(k)) for k in ('token', 'request_id', 'room_id')):
        return web.json_response({'error': 'invalid_request'}, status=400)
    key = (body['room_id'], body['token'], body['request_id'])
    if key in host.receipts:
        return web.json_response({'left': True})
    room = host.room
    peer = next((p for p in room.players if secrets.compare_digest(p.token, body['token'])), None) if room and room.id == body['room_id'] else None
    if peer is None:
        return web.json_response({'error': 'invalid_reconnect_token'}, status=403)
    host.receipts[key] = host.clock()
    await host.remove(room, peer)
    if peer.ws is not None:
        await peer.ws.close()
    return web.json_response({'left': True})


async def join_room(request):
    if request.app[HOST_KEY].limited(request.remote):
        return web.json_response({'error': 'rate_limit'}, status=429)
    return await websocket(request)


def create_app_join_entry(host):
    app = web.Application(middlewares=[app_join_guard], client_max_size=MAX_MESSAGE)
    app[HOST_KEY] = host
    app.router.add_get('/ws', join_room)
    app.router.add_post('/rooms/leave', leave_room)
    return app


def create_host(static_root, *, setup_certificate=None, **options):
    host = Host(static_root, **options)
    app = web.Application(middlewares=[guard], client_max_size=MAX_MESSAGE)
    app[HOST_KEY] = host

    async def lifecycle(_):
        task = asyncio.create_task(host.maintain())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        if host.room:
            await host.dispose(host.room)

    async def health(_):
        index = host.static_root / 'index.html'
        html = index.read_bytes() if index.is_file() else b''
        version = re.search(rb'id="ttgames-version"[^>]*>Web (\d{14})</small>', html)
        return web.json_response({'version': UNIFIED_VERSION, 'ready': index.is_file(),
                                  'build': hashlib.sha256(html).hexdigest()[:16] if index.is_file() else None,
                                  'web_version': version.group(1).decode('ascii') if version else '',
                                  'url': host.public_url, 'setup_url': host.setup_url,
                                  'entry_url': host.entry_url, 'entry_qr': entry_qr(host.entry_url),
                                  'lan_warning': host.lan_warning})

    async def create(request):
        if host.limited(request.remote):
            return web.json_response({'error': 'rate_limit'}, status=429)
        try:
            body = await request.json()
        except (ValueError, UnicodeError):
            return web.json_response({'error': 'invalid_json'}, status=400)
        request_id = body.get('request_id') if isinstance(body, dict) else None
        if not valid_id(request_id):
            return web.json_response({'error': 'invalid_request_id'}, status=400)
        room = host.room
        if room and room.players and all(p.dropped_at is not None for p in room.players):
            # Keep reconnection available until somebody actually needs the empty room.
            await host.dispose(room)
            room = host.room  # Another creator may have reserved it during disposal.
        if room is None:
            room = host.room = MatchRoom(request_id, host.clock())
            room.task = asyncio.create_task(room.run())
        elif room.request_id != request_id or room.host_token is None:
            return web.json_response({'error': 'room_in_use'}, status=409)
        base = host.play_url or host.public_url or f'{request.scheme}://{request.host}/'
        invite_url = f'{base}?room={room.code}'
        if host.play_url:
            invite_url += '&direct=1'
        if host.app_port and app_join_address(urlsplit(base).hostname):
            invite_url += f'&app_port={host.app_port}'
        return web.json_response({'room_id': room.id, 'code': room.code, 'host_token': room.host_token,
                                  'invite_url': invite_url})

    async def browser_page(request):
        if host.setup_url and not request.secure:
            if request.path == '/':
                game_port = None if host.lan_warning else urlsplit(host.public_url).port
                page = render_setup_page(game_port, launcher=True, has_certificate=setup_certificate is not None)
                return web.Response(text=page, content_type='text/html',
                                    headers={'Content-Security-Policy': "frame-ancestors 'none'"})
            if request.path == '/rootCA.cer' and setup_certificate is not None and not host.lan_warning:
                return web.Response(body=setup_certificate, content_type='application/x-x509-ca-cert')
        return await static_file(request)

    app.cleanup_ctx.append(lifecycle)
    app.router.add_get('/health', health)
    app.router.add_post('/rooms', create)
    app.router.add_post('/rooms/leave', leave_room)
    app.router.add_get('/ws', join_room)
    app.router.add_get('/{path:.*}', browser_page)
    return app
