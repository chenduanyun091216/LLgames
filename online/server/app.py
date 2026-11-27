"""Two-player authoritative room and restricted aiohttp HTTP/WebSocket transport."""
import asyncio
import contextlib
import ipaddress
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web
from online.shared.world import WORLD_SIZES
from online.shared.protocol import (decode, ProtocolError, MAX_MESSAGE, VERSION,
                                    COOP_MODES, DUEL_RESULT_ACTIONS)

STATIC_ROOT = Path(__file__).resolve().parents[1] / 'build' / 'web'
ROOM_KEY = web.AppKey('room', object)
HOST_KEY = web.AppKey('host', object)
VERSIONED_ASSET = re.compile(
    r'(?:runtime-[0-9a-f]{16}/cdn/.+|ttgames-[0-9a-f]{16}\.tar\.gz|'
    r'(?:shell|bridge|integrated)-[0-9a-f]{16}\.(?:js|css))'
)

@dataclass
class Peer:
    slot: int
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    ws: object = None
    orientation: str = None
    ready: bool = False
    suspended: bool = False
    seq: int = -1
    last_input: float = 0
    input_seq: int = -1
    queue: object = None
    sender: object = None
    dropped_at: float = None
    manual_pause: bool = False

class Room:
    def __init__(self, factory=None, code=None):
        self.code = code or f"{secrets.randbelow(10_000):04d}"
        self.factory = factory
        self.players = []
        self.game = None
        self.match_id = secrets.token_hex(16)
        self.task = None
        self.orientation = None
        self.difficulty = 'medium'
        self.failed = False
        self.last_state = None

    def clear_input(self, peer=None):
        if self.game:
            if (getattr(self, 'mode', None) == 'tide_race' and peer is not None
                    and peer.slot not in self.game.required_slots()):
                return
            if getattr(self, 'mode', None) in ('boss_duel', 'tide_race'):
                self.game.invalidate()
            elif getattr(self, 'mode', None) == 'sub_courier':
                self.game.reset_input()
            for p in self.players:
                self.game.set_input(p.slot, 0, 0, False)

    def fail(self):
        if not self.failed:
            logging.getLogger(__name__).exception("Authoritative simulation failed; room paused")
        self.failed = True
        with contextlib.suppress(Exception):
            self.clear_input()

    def pause_reason(self):
        if self.failed:
            return 'server_error'
        minimum = 1 if self.game and (getattr(self.game, 'infinite_mode', False) or getattr(self.game, 'departed', set())) else 2
        players = self.players
        if getattr(self, 'mode', None) == 'tide_race' and self.game and self.game.result is None:
            required = self.game.required_slots()
            minimum = len(required)
            players = [p for p in players if p.slot in required]
        if len(players) < minimum or any(p.ws is None for p in players):
            return 'disconnected'
        if any(p.suspended for p in players):
            return 'suspended'
        if self.orientation not in WORLD_SIZES or any(p.orientation != self.orientation for p in players):
            return 'orientation_mismatch'
        if any(p.manual_pause for p in players):
            return 'manual_pause'
        return None

    def start(self, difficulty, **options):
        if self.factory is None and options.get('mode') == 'run_gun':
            from game_core.modes.run_gun.room import RunGunRoom
            factory = RunGunRoom
        elif self.factory is None and options.get('mode') == 'sub_courier':
            from game_core.modes.sub_courier.room import SubCourierRoom
            factory = SubCourierRoom
        elif self.factory is None and options.get('mode') == 'tide_race':
            from game_core.modes.tide_race.room import TideRaceRoom
            factory = TideRaceRoom
        elif self.factory is None and options.get('mode') == 'boss_duel':
            from game_core.modes.boss_duel.game import BossDuel
            factory = BossDuel.from_room
        elif self.factory is None:
            from online.adapters.core_adapter import OnlineGame
            factory = OnlineGame
        else:
            factory = self.factory
        self.game = factory(difficulty=difficulty, orientation=self.orientation, **options)
        self.failed = False
        self.last_state = None
        self.difficulty = difficulty
        self.match_id = secrets.token_hex(16)
        for p in self.players:
            p.last_input = 0
        self.clear_input()

    def snapshot(self):
        state = self.last_state if self.failed else None
        if self.game and not self.failed:
            try:
                state = self.game.snapshot()
            except Exception:
                self.fail()
                state = self.last_state
        state = dict(state) if state is not None else {'tick':0, 'phase':'lobby', 'players':[], 'gold':0, 'lives':0, 'world':{}}
        game_players = {p['slot']:p for p in state.get('players', [])}
        state['players'] = [dict(game_players.get(p.slot, {'slot':p.slot,'alive':True,'hp':0,'max_hp':0,'shop_open':False}), connected=p.ws is not None, ready=p.ready, orientation=p.orientation, manual_pause=p.manual_pause,
                                 input_seq=p.input_seq, input_age_ms=max(0, (time.monotonic() - p.last_input) * 1000)) for p in self.players]
        reason = self.pause_reason() or state.get('pause_reason')
        state.update(orientation=self.orientation, world_size=list(WORLD_SIZES[self.orientation]) if self.orientation else None, type='state', version=VERSION, match_id=self.match_id, difficulty=self.difficulty, paused=bool(reason or state.get('paused')), pause_reason=reason)
        return state

    def broadcast(self):
        peers = [p for p in self.players if p.ws is not None]
        if not peers:
            return
        try:
            state = self.snapshot()
            payload = json.dumps(state, allow_nan=False, separators=(',', ':'))
        except (TypeError, ValueError, OverflowError, RecursionError):
            self.fail()
            payload = json.dumps(self.snapshot(), allow_nan=False, separators=(',', ':'))
        if not self.failed:
            self.last_state = state
        for p in peers:
            if p.queue.full():
                p.queue.get_nowait()
            p.queue.put_nowait(payload)

    async def run(self):
        next_tick = time.monotonic()
        count = 0
        while True:
            now = time.monotonic()
            if self.game and not self.failed:
                try:
                    for p in self.players:
                        if now - p.last_input > .4:
                            self.game.set_input(p.slot, 0, 0, False)
                    if not self.pause_reason():
                        self.advance()
                except Exception:
                    self.fail()
            count += 1
            if count % 2 == 0:  # Publish 30 snapshots per second from the 60 Hz simulation.
                self.broadcast()
            next_tick += 1/60
            if next_tick < now - .1:
                next_tick = now
            await asyncio.sleep(max(0, next_tick - time.monotonic()))

    def advance(self):
        self.game.step()

    def handle(self, peer, msg):
        kind = msg['type']
        if kind == 'orientation':
            if peer.orientation == msg['orientation'] and getattr(self, 'mode', None) in ('boss_duel', 'sub_courier'):
                return None
            peer.orientation = msg['orientation']
            self.clear_input(peer)
            return None
        if kind == 'room_orientation':
            if peer.slot != 1:
                return 'host_only'
            if self.game and self.game.phase == 'playing':
                return 'match_in_progress'
            if self.orientation != msg['orientation']:
                self.orientation = msg['orientation']
                for p in self.players:
                    p.ready = False
                self.clear_input()
            return None
        if kind == 'ready':
            if self.game and self.game.phase == 'playing':
                return 'match_in_progress'
            peer.ready = msg['ready']
            return None
        if kind == 'start':
            if peer.slot != 1:
                return 'host_only'
            if self.game and self.game.phase == 'playing':
                return 'match_in_progress'
            if len(self.players) != 2 or any(p.ws is None or not p.ready for p in self.players):
                return 'players_not_ready'
            if self.pause_reason():
                return self.pause_reason()
            self.start(msg['difficulty'])
            return None
        if kind not in ('input', 'action','mode_input','mode_action'):
            return 'unexpected_message'
        if msg['match_id'] != self.match_id:
            return 'stale_match'
        if msg['seq'] <= peer.seq:
            return 'stale_sequence'
        peer.seq = msg['seq']
        if kind == 'action' and msg['action'] in ('suspend','resume'):
            if peer.suspended == (msg['action'] == 'suspend') and getattr(self, 'mode', None) in ('boss_duel', 'sub_courier'):
                return None
            peer.suspended = msg['action'] == 'suspend'
            self.clear_input(peer)
            return None
        if self.game is None:
            return 'not_started'
        if kind == 'action' and msg['action'] == 'restart':
            if getattr(self, 'mode', None) in ('boss_duel', 'sub_courier', 'tide_race'):
                return 'unexpected_action'
            if peer.slot != 1:
                return 'host_only'
            if len(self.players) != 2 or any(p.ws is None or not p.ready for p in self.players):
                return 'players_not_ready'
            if self.pause_reason() not in (None, 'server_error'):
                return self.pause_reason()
            if any(p.orientation != self.orientation or p.suspended for p in self.players):
                return 'players_not_ready'
            self.start(self.difficulty)
            return None
        if kind == 'action' and msg['action'] in ('pause', 'unpause'):
            if peer.manual_pause == (msg['action'] == 'pause') and getattr(self, 'mode', None) in ('boss_duel', 'sub_courier'):
                return None
            peer.manual_pause = msg['action'] == 'pause'
            self.clear_input(peer)
            return None
        terminal_action = (kind == 'mode_action' and getattr(self, 'mode', None) in ('boss_duel', 'sub_courier', 'tide_race')
                           and msg['action'] in DUEL_RESULT_ACTIONS)
        if self.pause_reason() and not terminal_action and not (kind == 'action' and msg['action'] == 'shop_close'):
            return 'paused'
        if kind in ('mode_input','mode_action'):
            if getattr(self, 'mode', None) not in COOP_MODES or msg['epoch'] != self.game.epoch:
                return 'stale_mode_input'
            if terminal_action:
                return self.duel_result_action(peer, msg['action'])
            peer.last_input = time.monotonic()
            peer.input_seq = msg['seq']
            return self.game.mode_input(peer.slot,msg)
        if kind == 'input':
            if getattr(self, 'mode', None) in ('boss_duel', 'sub_courier', 'tide_race'):
                return 'unexpected_message'
            peer.last_input = time.monotonic()
            peer.input_seq = msg["seq"]
            self.game.set_input(peer.slot, msg['dx'], msg['dy'], msg['shoot'])
            return None
        return self.game.action(peer.slot, msg['action'], msg.get('key'))


def allowed_host(host):
    try:
        parsed = urlsplit('//' + host)
        name = parsed.hostname
        _ = parsed.port
        if parsed.username or parsed.password or parsed.path or not name:
            return False
        if name == 'localhost':
            return True
        ip = ipaddress.ip_address(name)
        return ip.is_loopback or (ip.is_private and not ip.is_unspecified and not ip.is_multicast and not ip.is_reserved)
    except ValueError:
        return False

@web.middleware
async def guard(request, handler):
    if not allowed_host(request.host):
        raise web.HTTPForbidden(text='Host must be a loopback or private LAN IP')
    origin = request.headers.get('Origin')
    if (request.path == '/ws' or request.method == 'POST') and origin != f'{request.scheme}://{request.host}':
        raise web.HTTPForbidden(text='Same-origin browser connection required')
    response = await handler(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers.setdefault('Cache-Control', 'no-store')
    response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
    response.headers['Cross-Origin-Embedder-Policy'] = 'require-corp'
    response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
    return response

async def send_states(peer):
    ws, queue = peer.ws, peer.queue
    try:
        while True:
            payload = await queue.get()
            await asyncio.wait_for(ws.send_str(payload), 2)
    except (TimeoutError, ConnectionError, RuntimeError):
        await ws.close()

async def websocket(request):
    host = request.app.get(HOST_KEY)
    room = request.app[ROOM_KEY] if host is None else None
    version = VERSION if host is None else host.version
    ws = web.WebSocketResponse(max_msg_size=MAX_MESSAGE, heartbeat=10, receive_timeout=30, compress=False)
    await ws.prepare(request)
    peer = None
    async def error(message):
        await asyncio.wait_for(ws.send_json({'type':'error','error':message}), 2)
    try:
        first = await asyncio.wait_for(ws.receive(), 5)
        hello = decode(first.data if first.type == WSMsgType.TEXT else None, version)
        if hello['type'] != 'hello':
            raise ProtocolError('hello_required')
        if host is not None:
            room, peer = host.admit(hello)
        if room is None or not secrets.compare_digest(hello['code'], room.code):
            raise ProtocolError('wrong_room_code')
        token = hello.get('token')
        if host is not None:
            pass  # Admission is atomic in the unified host.
        elif token:
            peer = next((p for p in room.players if secrets.compare_digest(p.token, token)), None)
            if peer is None:
                raise ProtocolError('invalid_reconnect_token')
            if peer.ws is not None:
                peer = None
                raise ProtocolError('already_connected')
        else:
            if len(room.players) >= 2:
                raise ProtocolError('room_full')
            peer = Peer(len(room.players) + 1)
            room.players.append(peer)
        peer.ws, peer.seq, peer.suspended = ws, -1, False
        peer.orientation = None
        peer.dropped_at = None
        peer.last_input = 0
        peer.queue = asyncio.Queue(maxsize=1)
        await ws.send_json({'type':'welcome','version':version,'slot':peer.slot,'token':peer.token,'match_id':room.match_id, **({'room_id':room.id} if host else {})})
        peer.sender = asyncio.create_task(send_states(peer))
        room.clear_input(peer)
        room.broadcast()
        credit, last = 120., time.monotonic()
        async for incoming in ws:
            if incoming.type != WSMsgType.TEXT:
                break
            now = time.monotonic()
            credit = min(120, credit + (now-last)*90) - 1
            last = now
            if credit < 0:
                raise ProtocolError('rate_limit')
            msg = decode(incoming.data, version)
            if host is not None and msg['type'] == 'orientation' and peer.slot == 1:
                room.host_token = None
            try:
                problem = room.handle(peer, msg)
            except Exception:
                room.fail()
                problem = 'server_error'
            if problem:
                await error(problem)
    except (ProtocolError, TimeoutError) as exc:
        with contextlib.suppress(ConnectionError, TimeoutError, RuntimeError):
            await error(str(exc) or 'timeout')
    finally:
        if peer is not None and peer.ws is ws:
            sender = peer.sender
            peer.ws = None
            peer.dropped_at = host.clock() if host else time.monotonic()
            if sender:
                sender.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await sender
            room.clear_input(peer)
            room.broadcast()
        await ws.close()
    return ws

async def static_file(request):
    rel = request.match_info.get('path', '') or 'index.html'
    host = request.app.get(HOST_KEY)
    root = STATIC_ROOT if host is None else host.static_root
    target = (root / rel).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_file():
        raise web.HTTPNotFound()
    headers = {}
    if VERSIONED_ASSET.fullmatch(rel):
        headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    return web.FileResponse(target, headers=headers)

async def lifecycle(app):
    room = app[ROOM_KEY]
    room.task = asyncio.create_task(room.run())
    yield
    room.task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await room.task
    for peer in room.players:
        if peer.ws is not None:
            await peer.ws.close(code=1001, message=b'Server stopping')

def create_app(factory=None, code=None):
    app = web.Application(middlewares=[guard], client_max_size=MAX_MESSAGE)
    app[ROOM_KEY] = Room(factory=factory, code=code)
    app.cleanup_ctx.append(lifecycle)
    app.router.add_get('/ws', websocket)
    app.router.add_get('/{path:.*}', static_file)
    return app
