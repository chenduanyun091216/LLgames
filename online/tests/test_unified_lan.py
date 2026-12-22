import asyncio
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from online.server.app import HOST_KEY
from online.server.host import create_app_join_entry, create_host, entry_qr
from online.shared.protocol import COOP_WIRE_IDS, UNIFIED_VERSION


class UnifiedLANTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.client = TestClient(TestServer(create_host(Path(self.tmp.name), setup_certificate=b'public certificate')))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.host = self.client.app[HOST_KEY]
        self.headers = {'Origin': str(self.client.make_url('/')).rstrip('/')}

    async def post(self, path, data):
        return await self.client.post(path, json=data, headers=self.headers)

    async def prepare(self):
        response = await self.post('/rooms', {'request_id': 'a' * 32})
        self.assertEqual(response.status, 200)
        return await response.json()

    async def join(self, room, host=False, *, token=None, error=None, client=None, headers=None, modes=None):
        client = self.client if client is None else client
        ws = await client.ws_connect('/ws', headers=self.headers if headers is None else headers)
        hello = dict(type='hello', version=UNIFIED_VERSION, code=room['code'])
        if host:
            hello['host_token'] = room['host_token']
        if token is not None:
            hello['token'] = token
        if isinstance(modes, dict):
            hello['extra_modes'] = modes
        elif modes is not None:
            hello['extra_modes'] = {COOP_WIRE_IDS.get(mode, mode): 1 for mode in modes}
        await ws.send_json(hello)
        result = await ws.receive_json(timeout=2)
        if error is None:
            self.assertEqual(result['type'], 'welcome')
            await ws.send_json(dict(type='orientation', orientation='landscape'))
        else:
            self.assertEqual(result, {'type': 'error', 'error': error})
            await ws.close()
        return ws, result

    async def wait_for(self, predicate):
        for _ in range(200):
            if predicate():
                return
            await asyncio.sleep(.01)
        self.fail('server state did not converge')

    async def start(self, mode, level=1, *, players=None):
        if players is None:
            room = await self.prepare()
            p2 = await self.join(room)
            p1 = await self.join(room, host=True)
            self.assertEqual([p1[1]['slot'], p2[1]['slot']], [1, 2])
            players = (p1, p2)
        p1, p2 = players[:2]
        settings = dict(type='room_settings', mode=mode, orientation='landscape')
        if mode == 'campaign':
            settings.update(difficulty='medium', start_level=level)
        await p1[0].send_json(settings)
        await self.wait_for(lambda: self.host.room.revision == 1)
        await p2[0].send_json(dict(type='ready', ready=True, settings_revision=0))
        await p1[0].send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: any(p.ready for p in self.host.room.players))
        self.assertFalse(next(p for p in self.host.room.players if p.slot == 2).ready)
        for ws, _ in players[1:]:
            await ws.send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: all(p.ready for p in self.host.room.players))
        await p1[0].send_json(dict(type='start', settings_revision=1))
        await self.wait_for(lambda: self.host.room.game is not None)
        return players

    async def test_native_host_closing_lobby_allows_immediate_creation(self):
        from online.client.native import NativeTransport
        native = NativeTransport()
        native.origin = self.headers['Origin']
        native.local_tls = True
        try:
            native.begin('create')
            await self.wait_for(lambda: native.slot == 1)
        finally:
            await native.close()
        await self.prepare()

    async def test_health_advertises_one_browser_entry_with_a_lan_qr(self):
        self.host.public_url = 'https://192.168.1.42:8001/'
        self.host.setup_url = 'http://192.168.1.42:8000/'
        self.host.play_url = self.host.setup_url + 'play.html'
        (self.host.static_root / 'play.html').write_text('game page', encoding='utf-8')
        (self.host.static_root / 'index.html').write_text(
            '<small id="ttgames-version" hidden>Web 20261220173700</small>', encoding='utf-8')
        with_setup = await (await self.client.get('/health')).json()
        self.assertEqual(with_setup['entry_url'], self.host.setup_url)
        self.assertEqual(with_setup['web_version'], '20261220173700')
        self.assertTrue(with_setup['entry_qr'])
        self.assertEqual(with_setup['entry_qr'], entry_qr(with_setup['entry_url']))

        async with self.client.get('/') as response:
            launcher = await response.text()
            self.assertIn('href="/play.html?direct=1"', launcher)
            self.assertIn('href="/?download=1"', launcher)
            self.assertIn("const gamePort = '8001'", launcher)
        async with self.client.get('/play.html?direct=1') as response:
            self.assertEqual(await response.text(), 'game page')
        async with self.client.get('/rootCA.cer') as response:
            self.assertEqual(response.content_type, 'application/x-x509-ca-cert')
            self.assertEqual(await response.read(), b'public certificate')

        self.host.lan_warning = 'Offline certificate unavailable'
        health = await (await self.client.get('/health')).json()
        self.assertEqual(health['entry_url'], self.host.setup_url)
        async with self.client.get('/rootCA.cer') as response:
            self.assertEqual(response.status, 404)

        self.host.lan_warning = ''
        self.host.setup_url = ''
        direct = await (await self.client.get('/health')).json()
        self.assertEqual(direct['entry_url'], self.host.public_url)
        self.assertNotEqual(direct['entry_qr'], with_setup['entry_qr'])

        self.host.public_url = 'https://127.0.0.1:8001/'
        loopback = await (await self.client.get('/health')).json()
        self.assertEqual(loopback['entry_url'], self.host.public_url)
        self.assertEqual(loopback['entry_qr'], '')

    async def test_app_invite_joins_the_same_four_player_room_and_can_reconnect_and_leave(self):
        app = TestClient(TestServer(create_app_join_entry(self.host)))
        self.addAsyncCleanup(app.close)
        await app.start_server()
        self.host.public_url = 'https://192.168.1.42:8001/'
        self.host.play_url = 'http://192.168.1.42:8000/play.html'
        self.host.app_port = app.port
        headers = {'X-TTgames-App': '1'}
        room = await self.prepare()
        invite = urlsplit(room['invite_url'])
        self.assertEqual((invite.scheme, invite.netloc, invite.path), ('http', '192.168.1.42:8000', '/play.html'))
        self.assertEqual(parse_qs(invite.query), {'room': [room['code']], 'direct': ['1'], 'app_port': [str(app.port)]})

        with self.assertRaises(WSServerHandshakeError) as denied:
            await app.ws_connect('/ws')
        self.assertEqual(denied.exception.status, 403)
        self.assertEqual((await app.post('/rooms', headers=headers)).status, 404)

        owner = await self.join(room, host=True)
        browser = await self.join(room)
        ios = await self.join(room, client=app, headers=headers)
        android = await self.join(room, client=app, headers=headers)
        players = (owner, browser, ios, android)
        self.assertEqual([player[1]['slot'] for player in players], [1, 2, 3, 4])
        self.assertTrue(all(player[1]['room_id'] == room['room_id'] for player in players))
        await self.start('infinite', players=players)

        await ios[0].close()
        await self.wait_for(lambda: self.host.room.players[2].dropped_at is not None)
        _, rejoined = await self.join(room, token=ios[1]['token'], client=app, headers=headers)
        self.assertEqual(rejoined['slot'], 3)
        leave = {'request_id': 'f' * 32, 'room_id': room['room_id'], 'token': rejoined['token']}
        response = await app.post('/rooms/leave', json=leave, headers=headers)
        self.assertEqual(await response.json(), {'left': True})
        self.assertEqual([p.slot for p in self.host.room.players], [1, 2, 4])

    async def test_creation_retry_and_slot_reservation(self):
        self.assertIsNone(self.host.room)
        room = await self.prepare()
        self.assertEqual(room, await self.prepare())
        response = await self.post('/rooms', {'request_id': 'b' * 32})
        self.assertEqual(response.status, 409)
        _, guest = await self.join(room)
        self.assertEqual(guest['slot'], 2)
        _, owner = await self.join(room, host=True)
        self.assertEqual(owner['slot'], 1)

    async def test_new_host_can_create_after_all_previous_players_disconnect(self):
        room = await self.prepare()
        owner, _ = await self.join(room, host=True)
        guest, _ = await self.join(room)
        await owner.close()
        self.assertEqual((await self.post('/rooms', {'request_id': 'b' * 32})).status, 409)
        await guest.close()
        await self.wait_for(lambda: all(p.dropped_at is not None for p in self.host.room.players))
        responses = await asyncio.gather(*(self.post('/rooms', {'request_id': char * 32}) for char in 'bc'))
        self.assertEqual(sorted(r.status for r in responses), [200, 409])
        new_room = await next(r for r in responses if r.status == 200).json()
        self.assertNotEqual(room['room_id'], new_room['room_id'])
        await self.join(new_room, host=True)

    async def test_campaign_start_level(self):
        await self.start('campaign', 11)
        self.assertEqual(self.host.room.game.current_level, 11)
        self.assertEqual(self.host.room.snapshot()['start_level'], 11)

    async def test_code_fills_campaign_vacancies_and_replaces_only_a_disconnected_seat(self):
        info = await self.prepare()
        p1 = await self.join(info, host=True)
        p2 = await self.join(info)
        await self.start('campaign', 3, players=(p1, p2))
        room = self.host.room
        game, match = room.game, room.match_id
        player = game.players_by_slot[2]
        player.hp, player.gold = 2, 123

        for slot in (3, 4):
            _, welcome = await self.join(info)
            self.assertEqual((welcome['slot'], welcome['match_id']), (slot, match))
        await self.join(info, error='room_full')
        await self.join(info, token=p2[1]['token'], error='already_connected')
        self.assertEqual(game.enemy_hp_mult, 1.9)
        self.assertIs(game.players_by_slot[2], player)

        await p2[0].close()
        await self.wait_for(lambda: room.pause_reason() == 'disconnected')
        reconnect, welcome = await self.join(info, token=p2[1]['token'])
        self.assertEqual((welcome['slot'], welcome['match_id']), (2, match))
        self.assertIs(game.players_by_slot[2], player)
        self.assertEqual(player.hp, 2)
        await self.wait_for(lambda: not room.pause_reason())
        await reconnect.close()
        await self.wait_for(lambda: room.pause_reason() == 'disconnected')

        new_guest, welcome = await self.join(info)
        self.assertEqual((welcome['slot'], welcome['match_id']), (2, match))
        await self.join(info, token=p2[1]['token'], error='invalid_reconnect_token')
        await self.wait_for(lambda: not room.pause_reason())
        self.assertIs(room.game, game)
        fresh = game.players_by_slot[2]
        self.assertIsNot(fresh, player)
        self.assertEqual((fresh.hp, game.gold, game.current_level), (fresh.max_hp, 123, 3))
        x = fresh.x
        await new_guest.send_json(dict(type='input', match_id=match, seq=1, dx=1, dy=0, shoot=False))
        await self.wait_for(lambda: fresh.x > x)

    async def test_active_campaign_owner_can_leave_and_rejoin_without_resetting_the_room(self):
        info = await self.prepare()
        p1 = await self.join(info, host=True)
        p2 = await self.join(info)
        await self.start('campaign', players=(p1, p2))
        room = self.host.room
        match = room.match_id
        await p1[0].send_json(dict(type='action', match_id=match, seq=1, action='shop_open'))
        await self.wait_for(lambda: room.game.paused)
        departure = dict(room_id=p1[1]['room_id'], token=p1[1]['token'], request_id='l' * 32)
        self.assertEqual((await self.post('/rooms/leave', departure)).status, 200)
        self.assertEqual(room.owner_slot, 2)
        self.assertIs(self.host.room, room)
        self.assertFalse(room.snapshot()['paused'])

        _, welcome = await self.join(info)
        self.assertEqual((welcome['slot'], welcome['match_id']), (1, match))
        self.assertEqual((await self.post('/rooms/leave', departure)).status, 200)
        await self.wait_for(lambda: not room.pause_reason())
        self.assertEqual([p.slot for p in room.players], [1, 2])
        self.assertEqual(room.snapshot()['owner_slot'], 2)
        self.assertEqual(room.handle(room.players[0], dict(type='action', match_id=match, seq=1, action='restart')),
                         'host_only')

    async def test_native_remote_guest_rejoins_with_code_after_leaving_or_timing_out(self):
        from online.client.native import NativeTransport

        info = await self.prepare()
        p1 = await self.join(info, host=True)
        native = NativeTransport()
        self.addAsyncCleanup(native.close)
        native.begin('join', info['invite_url'])
        await self.wait_for(lambda: native.slot == 2)
        await self.start('infinite', players=(p1, (native.socket, None)))
        room = self.host.room
        match = room.match_id
        initial_token = native.token
        self.assertTrue(await native.leave())

        native.begin('join', info['code'])
        await self.wait_for(lambda: native.state and native.state['world'])
        self.assertEqual((native.slot, native.state['match_id']), (2, match))
        self.assertNotEqual(native.token, initial_token)
        expired_token = native.token
        self.host.reconnect = .02
        await native.socket.close()
        await self.wait_for(lambda: [p.slot for p in room.players] == [1])
        await self.wait_for(lambda: native.ended)
        self.assertEqual(native.error, 'invalid_reconnect_token')
        await self.join(info, token=expired_token, error='invalid_reconnect_token')

        native.begin('join', info['code'])
        await self.wait_for(lambda: native.state and native.state['world'])
        self.assertEqual((native.slot, native.state['match_id']), (2, match))
        self.assertNotEqual(native.token, expired_token)

    async def test_legacy_route_clients_cannot_enable_evacuation_or_reclaim_an_active_seat(self):
        info = await self.prepare()
        owner = await self.join(info, host=True, modes=('run_gun',))
        old, seat = await self.join(info, modes={'run_gun_loadouts1': 1})
        room = self.host.room
        await old.send_json(dict(type='mode_caps', modes=['run_gun']))
        await old.send_json(dict(type='ready', ready=True, settings_revision=0))
        await self.wait_for(lambda: room.players[1].ready)
        self.assertNotIn('run_gun', room.snapshot()['available_modes'])
        await owner[0].send_json(dict(type='room_settings', mode='run_gun', orientation='landscape'))
        async with asyncio.timeout(2):
            while (reply := await owner[0].receive_json())['type'] != 'error':
                pass
        self.assertEqual(reply['error'], 'unsupported_mode')

        await old.close()
        await self.wait_for(lambda: room.players[1].dropped_at is not None)
        upgraded = await self.join(info, token=seat['token'], modes=('run_gun',))
        await self.start('run_gun', players=(owner, upgraded))
        await upgraded[0].close()
        await self.wait_for(lambda: room.players[1].dropped_at is not None)
        await self.join(info, token=seat['token'], modes={'run_gun': 1}, error='unsupported_mode')
        await self.join(info, token=seat['token'], modes={'run_gun_routes7': 1}, error='unsupported_mode')
        await self.join(info, token=seat['token'], modes={'run_gun_sorties1': 1}, error='unsupported_mode')
        await self.join(info, token=seat['token'], modes={'run_gun_loadouts1': 1}, error='unsupported_mode')
        await self.join(info, token=seat['token'], modes={'run_gun_loadouts2': 1}, error='unsupported_mode')
        self.assertEqual(room.pause_reason(), 'disconnected')
        _, welcome = await self.join(info, token=seat['token'], modes=('run_gun',))
        self.assertEqual((welcome['slot'], welcome['match_id']), (seat['slot'], room.match_id))

    async def test_evacuation_consumes_a_socket_tap_once_and_pause_cancels_an_unconsumed_tap(self):
        from game_core.modes.run_gun.controls import SHOOT, USE
        from game_core.modes.run_gun.supplies import CREW_SUPPLIES

        info = await self.prepare()
        owner = await self.join(info, host=True, modes=('run_gun',))
        guest = await self.join(info, modes=('run_gun',))
        await self.start('run_gun', players=(owner, guest))
        room, socket = self.host.room, owner[0]
        actor = room.game.actors[0]
        for teammate in room.game.party:
            teammate.x, teammate.y = CREW_SUPPLIES[0].sites[1]
        owned = actor.player.owned_characters.copy()
        advance = room.advance
        sample = dict(type='mode_input', epoch=room.game.epoch, match_id=room.match_id, x=0, y=0)
        action = dict(type='action', match_id=room.match_id)

        # Deliver real WebSocket messages in order while the host misses a simulation step.
        with patch.object(room, 'advance'):
            tick = room.game.tick
            await socket.send_json(dict(sample, seq=1, held=USE | SHOOT, aim=[-1, -1]))
            await socket.send_json(dict(sample, seq=2, held=0))
            await socket.send_json(dict(action, seq=3, action='pause'))
            await self.wait_for(lambda: room.players[0].manual_pause)
            await socket.send_json(dict(action, seq=4, action='unpause'))
            await self.wait_for(lambda: not room.players[0].manual_pause)
            self.assertEqual(room.game.tick, tick)
            advance()
            self.assertEqual(actor.player.owned_characters, owned)
            self.assertIsNone(actor.mission.crew_released[1])
            self.assertFalse(actor.bullets)
            await socket.send_json(dict(sample, seq=5, held=USE | SHOOT, aim=[-1, -.36]))
            await socket.send_json(dict(sample, seq=6, held=0))
            await socket.send_json(dict(sample, seq=7, held=0))
            await self.wait_for(lambda: room.players[0].input_seq == 7)
            self.assertEqual(room.game.tick, tick + 1)
            advance()
            self.assertEqual(room.snapshot()['world']['owned_characters'], owned + ['ice'])
            self.assertEqual(len(actor.bullets), 1)
            self.assertEqual(actor.aim, (-1, -.36))
            _, _, vx, vy, *_ = room.snapshot()['world']['bullets'][0]
            self.assertAlmostEqual(vy / vx, .36)
            self.assertFalse(actor.pressed('use'))
            self.assertFalse(actor.pressed('shoot'))
            self.assertIsNone(actor.aim_override())

    async def test_run_gun_code_join_keeps_current_stage_and_encounter(self):
        info = await self.prepare()
        p1 = await self.join(info, host=True, modes=('run_gun',))
        p2 = await self.join(info, modes=('run_gun',))
        await self.start('run_gun', players=(p1, p2))
        room = self.host.room
        game, match = room.game, room.match_id
        game.start_stage(6)
        lead = game.actors[0]
        checkpoint = (lead.EXIT - 320, 400)
        for actor in game.actors:
            actor.x, actor.y = actor.checkpoint = checkpoint
            actor.marker_index = len(actor.markers)
        operations = lead.mission.operations
        operations.index = len(operations.route)
        lead.mission.sortie.finished_at = 0
        lead.mission.crew_released[-1] = 390
        world = lead.encounter
        world.clock = 420
        emitter = world.spawn('prism', checkpoint[0] + 130, floor=400, reinforcement=False)
        world.advance(game.party)
        game.camera = checkpoint[0] - 440
        await self.join(info, error='unsupported_mode')
        departure = dict(room_id=p2[1]['room_id'], token=p2[1]['token'], request_id='r' * 32)
        self.assertEqual((await self.post('/rooms/leave', departure)).status, 200)
        self.assertTrue(game.choice)

        guest, welcome = await self.join(info, modes=('run_gun',))
        self.assertEqual((welcome['slot'], welcome['match_id']), (2, match))
        fresh = game.actors[1]
        self.assertIs(room.game, game)
        self.assertIs(fresh.encounter, lead.encounter)
        self.assertIs(fresh.mission, lead.mission)
        self.assertEqual((game.stage, fresh.marker_index, fresh.checkpoint), (6, len(lead.markers), checkpoint))
        self.assertFalse(game.choice)
        async with asyncio.timeout(2):
            while not (wire := (await guest.receive_json()).get('world')):
                pass
        self.assertEqual(wire['stage'], 6)
        self.assertEqual(wire['operations'][0], len(operations.route))
        self.assertEqual(wire['crew_released'][-1], 390)
        unit = next(u for u in wire['encounter']['units'] if u['id'] == emitter['id'])
        self.assertEqual((unit['variant'], unit['fire']), ('prism', emitter['fire']))
        ray = next(r for r in wire['encounter']['rays'] if r[6] == emitter['id'])
        self.assertEqual(ray[4], unit['fire'])

    async def test_all_seats_receive_the_party_enemy_and_boss_health(self):
        for count, enemy_hp, boss_hp in ((2, 4, 39), (3, 5, 48), (4, 6, 60)):
            with self.subTest(count=count):
                info = await self.prepare()
                room = self.host.room
                try:
                    players = [await self.join(info, host=True)]
                    for _ in range(count - 1):
                        players.append(await self.join(info))
                    await self.start('campaign', players=players)
                    room.game.spawn_enemy()
                    room.game._trigger_boss()
                    for ws, _ in players:
                        async with asyncio.timeout(3):
                            while True:
                                world = (await ws.receive_json()).get('world', {})
                                if world.get('boss'):
                                    break
                        objects = {obj['id']: obj['fields'] for obj in world['objects']}
                        enemy = objects[world['collections']['enemies'][0]]
                        boss = objects[world['boss']]
                        self.assertAlmostEqual(enemy['max_hp'], enemy_hp)
                        self.assertEqual((boss['hp'], boss['max_hp']), (boss_hp, boss_hp))
                finally:
                    await self.host.dispose(room)

    async def test_four_player_room_requires_a_ready_host_and_every_ready_guest(self):
        info = await self.prepare()
        owner, _ = await self.join(info, host=True, modes=('run_gun',))
        room = self.host.room
        await owner.send_json(dict(type='room_settings', mode='campaign', orientation='landscape',
                                   difficulty='medium', start_level=1))
        await self.wait_for(lambda: room.revision == 1)
        await owner.send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: room.players[0].ready)
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], {'type': 'start', 'settings_revision': 1}),
                         'players_not_ready')

        guests = [await self.join(info, modes=('run_gun',)) for _ in range(3)]
        self.assertEqual([data['slot'] for _, data in guests], [2, 3, 4])
        await self.join(info, error='room_full')
        for ws in (owner, *(ws for ws, _ in guests)):
            await ws.send_json(dict(type='mode_caps', modes=['run_gun']))
        await self.wait_for(lambda: 'run_gun' in room.snapshot()['available_modes'])
        await owner.send_json(dict(type='room_settings', mode='run_gun', orientation='landscape'))
        await self.wait_for(lambda: room.revision == 2)
        start = dict(type='start', settings_revision=2)
        for ws, _ in guests:
            await ws.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: all(p.ready for p in room.players[1:]))
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], start), 'players_not_ready')
        self.assertEqual(room.handle(room.players[3], start), 'host_only')

        last_ws, last = guests[2]
        await last_ws.send_json(dict(type='ready', ready=False, settings_revision=2))
        await owner.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: room.players[0].ready and not room.players[3].ready)
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], start), 'players_not_ready')
        await last_ws.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: room.snapshot()['can_start'])
        await owner.send_json(start)
        await self.wait_for(lambda: room.game is not None and room.game.tick > 0)
        players = room.game.snapshot()['players']
        self.assertEqual([p['slot'] for p in players], [1, 2, 3, 4])
        self.assertEqual(len({p['character'] for p in players}), 4)
        self.assertEqual(len({p['weapon'] for p in players}), 4)

        await last_ws.close()
        await self.wait_for(lambda: room.pause_reason() == 'disconnected')
        tick = room.game.tick
        rejoined, data = await self.join(info, token=last['token'], modes=('run_gun',))
        self.assertEqual((data['slot'], data['match_id']), (4, room.match_id))
        await self.wait_for(lambda: room.game.tick > tick)
        x = room.game.actors[3].x
        await rejoined.send_json(dict(type='mode_input', epoch=room.game.epoch, seq=1,
                                      match_id=room.match_id, x=1, y=0, held=0))
        await self.wait_for(lambda: room.game.actors[3].x > x)

    async def test_three_player_campaign_keeps_seats_and_restarts_with_the_same_team(self):
        info = await self.prepare()
        p1 = await self.join(info, host=True)
        p2, p3, p4 = [await self.join(info) for _ in range(3)]
        response = await self.post('/rooms/leave', dict(
            room_id=p3[1]['room_id'], token=p3[1]['token'], request_id='q' * 32))
        self.assertEqual(response.status, 200)
        await self.start('campaign', players=(p1, p2, p4))
        room = self.host.room
        self.assertEqual(list(room.game.players_by_slot), [1, 2, 4])
        player = room.game.players_by_slot[4]
        x = player.x
        await p4[0].send_json(dict(type='input', seq=1, match_id=room.match_id, dx=-1, dy=0, shoot=False))
        await self.wait_for(lambda: player.x < x)
        await p4[0].send_json(dict(type='action', seq=2, match_id=room.match_id, action='shop_open'))
        await self.wait_for(lambda: all(p.shop_open for p in room.game.all_players))
        await p4[0].send_json(dict(type='action', seq=3, match_id=room.match_id, action='shop_close'))
        await self.wait_for(lambda: not room.game.paused)
        match = room.match_id
        await p1[0].send_json(dict(type='action', action='restart', seq=1, match_id=match))
        await self.wait_for(lambda: room.match_id != match)
        self.assertEqual([p['slot'] for p in room.snapshot()['world']['players']], [1, 2, 4])

    async def test_gold_shortcut_credits_shared_wallet_in_battle_and_shop(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room

        def action(name, seq):
            return dict(type='action', action=name, seq=seq, match_id=room.match_id)

        await p1[0].send_json(action('add_gold', 1))
        await self.wait_for(lambda: room.game.gold == 100)
        await p1[0].send_json(action('shop_open', 2))
        await self.wait_for(lambda: room.game.paused)
        await p2[0].send_json(action('add_gold', 1))
        await self.wait_for(lambda: room.game.gold == 200)
        await p2[0].send_json(action('add_gold', 1))
        await p2[0].send_json(action('shop_close', 2))
        await self.wait_for(lambda: not room.game.all_players[1].shop_open)
        self.assertEqual([p['gold'] for p in room.snapshot()['world']['players']], [200, 200])

    async def test_defeated_campaign_player_can_leave_without_stopping_teammate(self):
        p1, p2 = await self.start('campaign')
        room = self.host.room
        game = room.game
        game.lives = 0
        game.player.gold = 0
        game._damage_target = game.all_players[0]
        game.all_players[0].invincible_until = 0
        game._damage_player(0, 100, 'test')
        response = await self.post('/rooms/leave', dict(
            room_id=p1[1]['room_id'], token=p1[1]['token'], request_id='q' * 32))
        self.assertEqual(response.status, 200)
        tick = game.tick
        await self.wait_for(lambda: game.tick > tick)
        self.assertFalse(room.snapshot()['paused'])
        self.assertTrue(game.all_players[1].alive)

    async def test_infinite_departure_keeps_p2_and_notice(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room
        match = room.match_id
        data = dict(room_id=p1[1]['room_id'], token=p1[1]['token'], request_id='z' * 32)
        for _ in range(2):
            response = await self.post('/rooms/leave', data)
            self.assertEqual(response.status, 200)
        tick = room.game.tick
        await self.wait_for(lambda: room.game.tick > tick)
        state = room.snapshot()
        self.assertEqual(state['match_id'], match)
        self.assertFalse(state['paused'])
        self.assertEqual([p['slot'] for p in state['world']['players']], [2])
        self.assertEqual(len(state['notices']), 1)
        await p2[0].send_json(dict(type='ack_notice', match_id=match, event_id=state['notices'][0]['event_id']))
        await self.wait_for(lambda: not room.notices)

    async def test_infinite_continue_revives_only_the_requesting_player_even_when_paused(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room
        game = room.game
        now = game.tick * 1000 // 60
        for player in game.all_players:
            with game._for_player(player):
                game._damage_player(now, 100, '测试阵亡')
        self.assertFalse(game.players)
        self.assertEqual(game.infinite_deaths, 2)
        def action(name, seq):
            return dict(type='action', action=name, seq=seq, match_id=room.match_id)
        await p2[0].send_json(action('pause', 1))
        await self.wait_for(lambda: room.pause_reason() == 'manual_pause')
        paused_tick = game.tick
        await p1[0].send_json(action('continue', 1))
        await self.wait_for(lambda: room.players[0].seq == 1)
        self.assertFalse(game.players)
        first, second = room.snapshot()['players']
        self.assertTrue(0 < first['continue_ms'] <= 1000)
        self.assertEqual(second['continue_ms'], 0)
        remaining = first['continue_ms']
        await p1[0].send_json(action('continue', 2))
        await self.wait_for(lambda: room.players[0].seq == 2)
        self.assertLessEqual(room.snapshot()['players'][0]['continue_ms'], remaining)
        await self.wait_for(lambda: bool(game.players))
        self.assertEqual([p.slot for p in game.players], [1])
        player = game.players[0]
        self.assertEqual(player.hp, player.max_hp)
        self.assertEqual(game.tick, paused_tick)
        await p2[0].send_json(action('unpause', 2))
        await self.wait_for(lambda: game.tick > paused_tick)
        self.assertEqual([p.slot for p in game.players], [1])

    async def test_shared_view_restores_local_ui_and_disables_level_switch(self):
        from types import SimpleNamespace
        import pygame
        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        await self.start('campaign', 9)
        room = self.host.room
        size = (1280, 720)
        window = pygame.display.set_mode(size)
        names = ('SCR', 'SCREEN_WIDTH', 'SCREEN_HEIGHT', 'VIEW_SIZE', 'VIEW_OFFSET')
        saved = {name: getattr(config, name) for name in names}
        try:
            config.update_mobile_view(size)
            local = Game(desktop_controls=True)
            sent = []
            client = LAN(SimpleNamespace(slot=2, error='', send=sent.append))
            local_rects = local._hud_controls()
            for rect in local_rects[:2]:
                px, py = rect.center
                event = pygame.event.Event(
                    pygame.MOUSEBUTTONDOWN, button=1, touch=False,
                    pos=(round(px * config.VIEW_SCALE), round(py * config.VIEW_SCALE)))
                client.battle(local, room.snapshot(), [event], False, None)
            self.assertEqual(config.SCR.get_size(), (960, 540))
            self.assertEqual(client.presentation.view._hud_controls(), local_rects)
            self.assertEqual(client.notice, '仅开局可选关')
            self.assertFalse(any(message['type'] == 'action' for message in sent))
            self.assertEqual(room.game.current_level, 9)
        finally:
            for name, value in saved.items():
                setattr(config, name, value)



class LobbyOrientationTests(unittest.TestCase):
    def test_owner_disbands_from_the_lobby_button_with_one_hold(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True, web=True)
        room = MatchRoom('a' * 32, 0)
        room.orientation = 'landscape'
        room.players = [Peer(slot=1, ws=object(), orientation='landscape')]
        transport = SimpleNamespace(slot=1, error='', invite='', ended=False, send=Mock(), state=room.snapshot())
        client = LAN(transport)
        client.page = 'room'
        client.leave = Mock()
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
        release = pygame.event.Event(pygame.KEYUP, key=pygame.K_ESCAPE)

        def frame(*events):
            self.assertTrue(client.frame(game, events, window, False, None))
            self.assertIsNone(game.exit_prompt)

        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            frame(press, release)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
            client.leave.assert_not_called()
            frame(press)
            ticks.return_value += config.EXIT_HOLD_MS - 1
            frame()
            client.leave.assert_not_called()
            ticks.return_value += 1
            frame()
        client.leave.assert_called_once_with()

    def test_guest_sees_the_current_mode_when_the_host_changes_it(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        room = MatchRoom('a' * 32, 0)
        room.orientation = 'landscape'
        room.players = [Peer(slot=1, ws=object()), Peer(slot=2, ws=object())]
        ui = LAN(SimpleNamespace(slot=2, error='', invite='', send=Mock()))
        ui.draw_room = Mock()
        for mode, title in (('campaign', '战役房间'), ('run_gun', '横版撤离房间')):
            with self.subTest(mode=mode):
                room.mode = mode
                ui.lobby(None, [], room.snapshot(), 'landscape')
                self.assertEqual(ui.draw_room.call_args.kwargs['title'], title)
                self.assertEqual([label for label, _ in ui.draw_room.call_args.args[1]], ['准备', '离开房间'])

    def test_lobby_explains_orientation_and_starts_after_rotation(self):
        for mode in ('campaign', 'infinite'):
            with self.subTest(mode=mode):
                self.check_orientation_blocks_start(mode)

    def check_orientation_blocks_start(self, mode):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        room = MatchRoom('a' * 32, 0)
        room.mode, room.orientation = mode, 'landscape'
        owner = Peer(slot=1, ws=object(), ready=True, orientation='landscape')
        guest = Peer(slot=2, ws=object(), ready=True, orientation='portrait')
        room.players = [owner, guest]
        transport = SimpleNamespace(slot=1, error='orientation_mismatch', invite='', send=Mock())
        ui = LAN(transport)
        ui.draw_room = Mock()
        ui.lobby(None, [], room.snapshot(), 'landscape')
        _, rows, _, detail, _ = ui.draw_room.call_args.args
        self.assertIn(('开始对局', None), rows)
        self.assertIn('请 P2 切换至横屏', detail)
        self.assertNotIn('orientation_mismatch', detail)
        self.assertEqual(room.handle(owner, {'type': 'start', 'settings_revision': 0}),
                         'orientation_mismatch')

        room.handle(guest, {'type': 'orientation', 'orientation': 'landscape'})
        ui.lobby(None, [], room.snapshot(), 'landscape')
        _, rows, _, detail, _ = ui.draw_room.call_args.args
        self.assertNotIn('orientation_mismatch', detail)
        self.assertIn('P2 已准备', detail)
        dict(rows)['开始对局']()
        self.assertIsNone(room.handle(owner, transport.send.call_args.args[0]))
        self.assertIsNotNone(room.game)


class IntegratedContinueTests(unittest.TestCase):
    def test_infinite_popup_auto_continues_and_long_hold_only_leaves_locally(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from game_core import config, menu_dialogs
        from game_core.game import Game, GameState
        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        original_time = config.campaign_time_ms
        self.addCleanup(setattr, config, 'campaign_time_ms', original_time)
        room = MatchRoom('a' * 32, 0)
        room.mode, room.orientation = 'infinite', 'landscape'
        room.players = [Peer(slot=slot, ws=object(), orientation='landscape') for slot in (1, 2)]
        room.start('hard')
        game = room.game
        first_player = game.all_players[0]
        first_player.x, first_player.y = position = (232, 270)
        for player in game.all_players:
            with game._for_player(player):
                game._damage_player(config.game_ticks(), 100, '测试阵亡')
        size = (960, 540)
        pygame.display.set_mode(size)
        config.update_mobile_view(size)
        local = Game(desktop_controls=True)
        first, second = [LAN(SimpleNamespace(slot=slot, error='', send=Mock())) for slot in (1, 2)]
        second.leave = Mock()
        _, end = menu_dialogs.results_actions(infinite=True)
        press = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=end.center)
        release = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=end.center)

        def draw(client, now, *events, expected=GameState.INFINITE_CONTINUE):
            with patch.object(pygame.time, 'get_ticks', return_value=now):
                client.battle(local, room.snapshot(), events, False, None)
            self.assertEqual(client.presentation.view.state, expected)

        draw(first, 1000)
        draw(second, 1000, press, release)
        draw(second, 5500, press)
        draw(first, 5999)
        first.transport.send.assert_not_called()
        draw(first, 6000)
        draw(first, 6016)
        first.transport.send.assert_called_once_with({'type': 'action', 'action': 'continue'})
        self.assertIsNone(room.handle(room.players[0], dict(first.transport.send.call_args.args[0],
                                                             match_id=room.match_id, seq=1)))
        self.assertFalse(game.players)
        view = first.presentation.view
        with patch.object(view, '_draw_reviving_player', wraps=view._draw_reviving_player) as draw_revive:
            draw(first, 6016, expected=GameState.INFINITE_REVIVING)
        draw_revive.assert_called_once()
        rendered = draw_revive.call_args.args[0]
        self.assertEqual((rendered.slot, rendered.x, rendered.y), (1, *position))
        for _ in range(59):
            room.advance()
        self.assertFalse(game.players)
        self.assertEqual((first_player.x, first_player.y), position)
        room.advance()
        self.assertEqual([p.slot for p in game.players], [1])
        spawn = config.battle_center_x(), config.GAME_AREA_BOTTOM - 14
        self.assertEqual((first_player.x, first_player.y), spawn)
        config.update_mobile_view(size)
        draw(first, 7016, expected=GameState.PLAYING)
        self.assertEqual(view.player.revive_protection_until, first_player.revive_protection_until)
        self.assertEqual((view.player.x, view.player.y), spawn)
        deadline = 5500 + config.EXIT_HOLD_MS
        draw(second, deadline - 1)
        second.leave.assert_not_called()
        draw(second, deadline)
        draw(second, deadline + 16)
        second.leave.assert_called_once_with()
        self.assertFalse(any(call.args[0]['type'] == 'action' for call in second.transport.send.call_args_list))


class IntegratedWeaponTests(unittest.TestCase):
    def test_weapon_keys_cycle_past_teammates_without_waiting_for_a_snapshot(self):
        import json
        from types import SimpleNamespace

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom
        from online.shared.protocol import decode

        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        room = MatchRoom('a' * 32, 0)
        room.mode, room.orientation = 'infinite', 'landscape'
        room.players = [Peer(slot=slot, ws=object(), orientation='landscape') for slot in (1, 2)]
        room.start('hard')
        player, teammate = room.game.all_players
        self.assertIsNone(room.game.action(teammate.slot, 'weapon', 'rifle'))
        selected = []
        sent = []

        def send(message):
            if message['type'] == 'action':
                packet = dict(message, match_id=room.match_id, seq=room.players[0].seq + 1)
                self.assertIsNone(room.handle(room.players[0], decode(json.dumps(packet), UNIFIED_VERSION)))
                sent.append(message)
                selected.append(player.current_weapon)

        size = (960, 540)
        pygame.display.set_mode(size)
        config.update_mobile_view(size)
        game = Game(desktop_controls=True)
        lan = LAN(SimpleNamespace(slot=1, error='', send=send))
        events = [pygame.event.Event(pygame.KEYDOWN, key=key, repeat=repeat)
                  for key, repeat in ((pygame.K_e, False), (pygame.K_e, True), (pygame.K_e, False),
                                      (pygame.K_e, False), (pygame.K_q, False), (pygame.K_q, False))]
        lan.battle(game, room.snapshot(), events, False, None)
        self.assertEqual(selected, ['shotgun', 'sniper', 'pistol', 'sniper', 'shotgun'])
        self.assertEqual(teammate.current_weapon, 'rifle')

        for _ in range(13):
            room.game.step()
        older_host_state = room.snapshot()
        del older_host_state['weapon_cycle']
        game.controls['p1_weapon_prev'] = pygame.K_z
        lan.battle(game, older_host_state, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z)], False, None)
        self.assertEqual(sent[-1], {'type': 'action', 'action': 'weapon', 'key': 'pistol'})
        self.assertEqual(player.current_weapon, 'pistol')


class IntegratedShopTests(unittest.TestCase):
    def test_shop_purchase_and_opener_closes_both_at_display_resolution(self):
        from types import SimpleNamespace

        import pygame

        from game_core import config
        from game_core.game import Game, GameState
        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        pygame.init()
        window = pygame.display.set_mode((780, 1688))
        room = MatchRoom('a' * 32, 0)
        room.orientation = 'portrait'
        room.players = [Peer(slot=slot, ws=object(), orientation='portrait') for slot in (1, 2)]
        room.start('medium')
        room.game.player.gold = 1000
        config.update_mobile_view(window.get_size(), (390, 844))
        game = Game(web=True, mobile_web=True)
        game.clock = SimpleNamespace(get_fps=lambda: 54.6)
        seq = {1: 0, 2: 0}
        errors = []
        def send(slot, message):
            if message['type'] in ('input', 'action'):
                seq[slot] += 1
                error = room.handle(room.players[slot - 1], dict(
                    message, match_id=room.match_id, seq=seq[slot]))
                if error:
                    errors.append(error)
        clients = [LAN(SimpleNamespace(slot=slot, error='', send=lambda message, slot=slot: send(slot, message)))
                   for slot in (1, 2)]
        clients[0].send('shop_open')

        def draw(client, action=None):
            config.update_mobile_view(window.get_size(), (390, 844))
            events = []
            if action is not None:
                rect = client.presentation.view._mobile_shop_rects()[action]
                x, y = rect.center
                pos = (round(x * config.VIEW_SCALE + config.VIEW_OFFSET[0]),
                       round(y * config.VIEW_SCALE + config.VIEW_OFFSET[1]))
                if client.transport.slot == 2:
                    width, height = window.get_size()
                    events = [pygame.event.Event(pygame.FINGERDOWN, finger_id=1,
                                                 x=pos[0] / width, y=pos[1] / height)]
                else:
                    events = [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)]
            client.battle(game, room.snapshot(), events, False, None, window)
            return client.presentation.view.state

        self.assertEqual(draw(clients[0]), GameState.SHOP)
        self.assertEqual(draw(clients[1]), GameState.SHOP)
        draw(clients[0], 'weapon:rifle')
        self.assertEqual(room.game.player.current_weapon, 'rifle')
        draw(clients[0], 'character:fire')
        draw(clients[1], 'character:water')
        draw(clients[0], 'character:fisher')
        draw(clients[1], 'character:fire')
        draw(clients[0], 'character:water')
        self.assertEqual([p.character for p in room.game.all_players], ['water', 'fire'])
        gold = room.game.player.gold
        draw(clients[0], 'damage_upgrade')
        draw(clients[1], 'damage_upgrade')
        self.assertEqual((room.game.player.gold, room.game.damage_bonus_percent), (gold - 400, 20))
        for client in clients:
            self.assertEqual(draw(client), GameState.SHOP)
            self.assertEqual(client.presentation.view.damage_bonus_percent, 20)
        room.players[0].suspended = True
        draw(clients[0], 'close')
        self.assertFalse(any(p.shop_open for p in room.game.all_players))
        self.assertEqual(room.snapshot()['pause_reason'], 'suspended')
        room.players[0].suspended = False
        self.assertFalse(room.snapshot()['paused'])
        self.assertEqual(draw(clients[0]), GameState.PLAYING)
        previous_tick = room.game.tick
        room.game.step()
        self.assertEqual(room.game.tick, previous_tick + 1)
        from unittest.mock import patch
        view = clients[1].presentation.view
        with patch.object(view, '_draw_text_fit', wraps=view._draw_text_fit) as draw_text:
            self.assertEqual(draw(clients[1]), GameState.PLAYING)
        self.assertIn('FPS 55', [call.args[0] for call in draw_text.call_args_list if call.args])
        self.assertTrue(clients[1].drawn_to_window)
        self.assertGreater(clients[1].projected.get_width(), 480)
        self.assertEqual(errors, [])


class IntegratedPauseTests(unittest.TestCase):
    def test_run_gun_pause_uses_shared_settings_and_resume_key(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from game_core import config
        from game_core.game import Game
        from game_core.modes.run_gun.room import RunGunRoom
        from online.client.integrated import LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        self.enterContext(patch('game_core.modes.run_gun.view.draw_scene'))
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(web=True)
        state = dict(RunGunRoom().snapshot(), mode='run_gun', match_id='side', paused=True, pause_reason='manual_pause')
        transport = SimpleNamespace(slot=1, error='', ended=False, send=Mock(), state=state)
        client = LAN(transport)
        client.page = 'room'

        resume, _ = game._choice_rects()
        _, (_, zoom_in) = game._pause_settings_rects()
        events = (
            pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=zoom_in.center),
            pygame.event.Event(pygame.MOUSEMOTION, pos=resume.center),
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, repeat=True),
        )
        self.assertTrue(client.frame(game, events, window, False, None))
        self.assertEqual(client.ui_state, (False, True))
        self.assertEqual(game.actor_scale_percent, 105)
        self.assertEqual(game.cursor_pos, resume.center)
        self.assertFalse(any(call.args[0].get('action') == 'unpause' for call in transport.send.call_args_list))

        for key in (pygame.K_RETURN, pygame.K_h, pygame.K_ESCAPE):
            with self.subTest(key=key):
                transport.send.reset_mock()
                event = pygame.event.Event(pygame.KEYDOWN, key=key)
                self.assertTrue(client.frame(game, (event,), window, False, None))
                transport.send.assert_any_call({'type': 'action', 'action': 'unpause'})

        client.leave = Mock()
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n)
        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            self.assertTrue(client.frame(game, (press,), window, False, None))
            self.assertEqual(client.ui_state, (False, True))
            self.assertIsNone(game.exit_prompt)
            ticks.return_value += config.EXIT_HOLD_MS - 1
            self.assertTrue(client.frame(game, (), window, False, None))
            client.leave.assert_not_called()
            ticks.return_value += 1
            self.assertTrue(client.frame(game, (), window, False, None))
        client.leave.assert_called_once_with()

    def test_midmatch_route_reconnect_checks_the_hosts_catalog_before_drawing(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import pygame
        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(web=True)
        for wire_id, should_leave in (('run_gun', True), (COOP_WIRE_IDS['run_gun'], False)):
            with self.subTest(wire_id=wire_id):
                lobby = dict(match_id='room', mode='campaign', phase='lobby', world={}, extra_modes=[wire_id])
                transport = SimpleNamespace(slot=1, error='', ended=False, send=Mock(), state=lobby)
                client = LAN(transport)
                client.page = 'room'
                client.draw_illustrated = Mock()
                client.side_view = Mock()
                client.leave = Mock()
                client.frame(game, (), window, False, None)
                # The playing packet can omit an unchanged lobby advertisement.
                transport.state = dict(match_id='match', mode='run_gun', phase='playing', world={'kind': 'run_gun'})
                for _ in range(2):
                    client.frame(game, (), window, False, None)
                self.assertEqual(client.leave.call_count, int(should_leave))
                self.assertEqual(client.side_view.frame.call_count, 0 if should_leave else 2)

    def test_defeated_player_holds_to_leave_or_restart_a_live_match(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from game_core import config
        from game_core.game import Game, GameState
        from online.adapters.core_adapter import OnlineGame
        from online.client.integrated import LAN

        original_time = config.campaign_time_ms
        self.addCleanup(setattr, config, 'campaign_time_ms', original_time)
        host = OnlineGame()
        host.lives = host.player.gold = 0
        with host._for_player(host.players[0]):
            host._damage_player(config.game_ticks(), 100, '测试')
        state = dict(host.snapshot(), match_id='active', mode='campaign')
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(web=True)
        transport = SimpleNamespace(slot=1, error='', ended=False, send=Mock(), state=state)
        client = LAN(transport)
        client.page = 'room'
        client.leave = Mock()

        def frame(*events):
            self.assertTrue(client.frame(game, events, window, False, None))
            self.assertIsNone(game.exit_prompt)

        enter = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)
        release_enter = pygame.event.Event(pygame.KEYUP, key=pygame.K_RETURN)
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n)
        release = pygame.event.Event(pygame.KEYUP, key=pygame.K_n)
        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            frame(enter, release_enter)
            self.assertEqual(client.presentation.view.state, GameState.GAME_OVER)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
            self.assertFalse(any(call.args[0].get('action') == 'restart' for call in transport.send.call_args_list))
            frame(enter)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
            transport.send.assert_any_call({'type': 'action', 'action': 'restart'})

            frame(press, release)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
            client.leave.assert_not_called()
            frame(press)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
        client.leave.assert_called_once_with()

    def test_reuses_composed_world_until_snapshot_or_layout_changes(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.adapters.core_adapter import OnlineGame
        from online.adapters.presentation import Presentation
        from online.client.integrated import LAN

        pygame.init()
        window = pygame.display.set_mode((450, 970))
        host = OnlineGame(orientation='portrait')
        state = dict(host.snapshot(), match_id='one', mode='campaign')
        config.update_mobile_view(window.get_size(), (390, 844))
        game = Game(web=True, mobile_web=True)
        client = LAN(SimpleNamespace(slot=1, error='', send=lambda message: None))

        with patch.object(Presentation, 'draw', autospec=True, side_effect=Presentation.draw) as draw:
            client.battle(game, state, [], False, None, window)
            expected = pygame.image.tobytes(window, 'RGB')
            window.fill('red')
            view = client.presentation.view
            event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
            with patch.object(view, 'handle_local_events') as handle:
                client.battle(game, state, [event], False, None, window)
                handle.assert_called_once_with([event], touch_active=None, interrupted=False)
            self.assertEqual(draw.call_count, 1)
            self.assertEqual(pygame.image.tobytes(window, 'RGB'), expected)

            host.step()
            state = dict(host.snapshot(), match_id='one', mode='campaign')
            config.update_mobile_view(window.get_size(), (390, 844))
            client.battle(game, state, [], False, None, window)
            self.assertEqual(draw.call_count, 2)

            window = pygame.display.set_mode((420, 910))
            config.update_mobile_view(window.get_size(), (390, 844))
            client.battle(game, state, [], False, None, window)
            self.assertEqual(draw.call_count, 3)

    def test_repeated_world_draw_does_not_render_local_pause_or_exit_overlay(self):
        from unittest.mock import patch

        import pygame

        from game_core.game import GameState
        from online.adapters.core_adapter import OnlineGame
        from online.adapters.presentation import Presentation

        game = OnlineGame()
        snapshot = game.snapshot()
        presentation = Presentation(pygame.Surface(game.world_size, pygame.SRCALPHA), integrated=True)
        presentation.apply(snapshot)
        view = presentation.view
        for confirming in (False, True):
            view.state = GameState.PAUSED
            if confirming:
                view.request_application_exit()
            prompt = view.exit_prompt
            with patch.object(view, '_draw_pause_overlay', wraps=view._draw_pause_overlay) as overlay, \
                    patch('game_core.menu_dialogs.draw_exit_confirmation') as exit_dialog:
                presentation.draw()
                presentation.draw()
            overlay.assert_not_called()
            exit_dialog.assert_not_called()
            self.assertEqual(view.state, GameState.PAUSED)
            self.assertIs(view.exit_prompt, prompt)
            with patch.object(view, '_draw_pause_overlay', wraps=view._draw_pause_overlay) as overlay:
                view.draw_local_overlay({})
            overlay.assert_called_once_with(shade=82)


class IllustratedHomeTests(unittest.TestCase):
    def test_evacuation_join_lobby_and_exit_dialog_use_png_art(self):
        from contextlib import ExitStack
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540), pygame.HIDDEN)
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)
        transport = SimpleNamespace(state=None, ended=False, error='', address='', invite='',
                                    slot=0, send=Mock(), begin=Mock())
        client = game.arcade_lan = LAN(transport)
        game._activate_home_action('modes')
        game.side_game.join()

        with ExitStack() as stack:
            for name in ('rect', 'line', 'lines', 'circle', 'arc', 'polygon'):
                stack.enter_context(patch.object(pygame.draw, name, side_effect=AssertionError(name)))
            self.assertTrue(client.frame(game, (), window, False, None))
            self.assertTrue(client.evacuation_ui)
            transport.slot = 1
            client.start_room('join', '5072')
            transport.state = dict(mode='run_gun', orientation='landscape', owner_slot=1,
                                   players=[dict(slot=1, connected=True, orientation='landscape', ready=False)],
                                   settings_revision=0, can_start=False)
            with patch.object(game, 'exit_hold_progress', return_value=.5):
                self.assertTrue(client.frame(game, (), window, False, None))
                game.request_application_exit('关闭游戏会离开当前房间。')
                self.assertTrue(client.frame(game, (), window, False, None))

    def test_cancel_join_returns_to_the_side_menu_on_pc_and_web(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import BrowserTransport, LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        key = lambda code: pygame.event.Event(pygame.KEYDOWN, key=code)
        for web in (False, True):
            with self.subTest(web=web):
                game = Game(desktop_controls=not web, web=web)
                raw = SimpleNamespace(address='', ended=False, state=None, send=Mock(), reset=Mock())
                if web:
                    raw.state = ''
                    raw.stateRevision = 0
                    raw.resumeCode = ''
                    raw.joinResult = ''
                    raw.promptJoin = Mock()
                client = game.arcade_lan = LAN(BrowserTransport(raw) if web else raw)
                client.draw_home(game, [key(pygame.K_4)], window)
                side_menu = game.side_game
                self.assertFalse(side_menu.frame([key(pygame.K_3)], 0, False, game.font_small, window))
                self.assertEqual(client.page, 'join')
                game.side_game = None
                if web:
                    raw.joinResult = 'cancel'
                self.assertTrue(client.frame(game, [] if web else [key(pygame.K_ESCAPE)], window, False, False))
                self.assertEqual(client.page, 'single')
                self.assertIs(game.side_game, side_menu)
                self.assertFalse(side_menu.closed)
                self.assertIsNone(client.join_side_menu)
                raw.reset.assert_not_called()

    def test_number_four_opens_the_side_scrolling_menu_on_pc_and_web(self):
        from types import SimpleNamespace

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        for web, touch in ((False, False), (True, False), (True, True)):
            with self.subTest(web=web, touch=touch):
                game = Game(desktop_controls=not web, web=web, mobile_web=touch)
                client = LAN(SimpleNamespace(address=''))
                game.arcade_lan = client
                event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4)
                client.draw_home(game, [event], window)
                self.assertEqual(client.page, 'single')
                self.assertEqual(game.side_game.active.title, '横版撤离')
                self.assertEqual([label for label, _, _ in game.side_game.active.options],
                                 ['单人出发', '创建房间', '加入房间', '返回首页'])

    def test_side_scrolling_room_shortcuts_keep_their_keys_when_creating_is_unavailable(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        for can_create in (True, False):
            with self.subTest(can_create=can_create):
                game = Game()
                transport = SimpleNamespace(address='', begin=Mock())
                client = game.arcade_lan = LAN(transport)
                client.can_create_rooms = can_create

                def press(key):
                    return [pygame.event.Event(pygame.KEYDOWN, key=key)]

                client.draw_home(game, press(pygame.K_4), window)
                finished = not game.side_game.frame(press(pygame.K_2), 0, False, game.font_small, window)
                self.assertEqual(finished, can_create)
                if can_create:
                    transport.begin.assert_called_once_with('create', '')
                    self.assertEqual(client.requested_mode, 'run_gun')
                    client.page = 'home'
                    client.draw_home(game, press(pygame.K_4), window)
                else:
                    transport.begin.assert_not_called()

                self.assertFalse(game.side_game.frame(press(pygame.K_3), 0, False, game.font_small, window))
                self.assertEqual(client.page, 'join')

                client.page = 'home'
                client.draw_home(game, press(pygame.K_4), window)
                self.assertEqual(game.side_game.active.options[0][2], pygame.K_1)
                self.assertTrue(game.side_game.frame(press(pygame.K_1), 0, False, game.font_small, window))
                self.assertIsNot(game.side_game.active, game.side_game.menu)
                self.assertEqual(game.side_game.active.state, 'select')

    def test_4k_home_art_covers_the_native_pixel_frame(self):
        from unittest.mock import patch

        import pygame
        from game_core import config, menu_ui
        from game_core.render import RenderSurface

        pygame.font.init()
        for pixels, layout in (((3840, 2160), (960, 540)), ((3840, 1728), (960, 432)),
                               ((2160, 3840), (480, 853))):
            with self.subTest(pixels=pixels):
                target = pygame.Surface(pixels)
                scene = pygame.Surface(pixels)
                scene.fill('teal')
                scene.set_at((pixels[0] - 1, pixels[1] - 1), 'gold')
                view = RenderSurface(target, layout, pixels, (0, 0))
                with patch.multiple(config, SCREEN_WIDTH=layout[0], SCREEN_HEIGHT=layout[1],
                                    VIEW_SIZE=pixels, SCR=view), patch.object(menu_ui, 'home_art', return_value=scene) as load:
                    menu_ui._draw_entrance_scene()
                if pixels[0] >= 2 * pixels[1]:
                    load.assert_called_once_with(False, wide=True)
                else:
                    load.assert_called_once_with(pixels[0] < pixels[1])
                self.assertEqual(target.get_at((pixels[0] - 1, pixels[1] - 1)), pygame.Color('gold'))
                self.assertEqual(target.get_at((1, pixels[1] - 1)), pygame.Color('teal'))
        menu_ui._entrance_backdrop.cache_clear()

    def test_landscape_home_covers_the_frame_without_stretching_the_art(self):
        from unittest.mock import patch

        import pygame
        from game_core import config, menu_ui

        pygame.font.init()
        scene = pygame.Surface((320, 180))
        scene.fill('teal')
        pygame.draw.rect(scene, 'gold', pygame.Rect(144, 74, 32, 32))
        for size in ((960, 600), (960, 720), (1120, 480), (960, 540)):
            with self.subTest(size=size):
                target = pygame.Surface(size)
                with patch.multiple(config, SCREEN_WIDTH=size[0], SCREEN_HEIGHT=size[1], SCR=target), \
                        patch.object(menu_ui, 'home_art', return_value=scene):
                    menu_ui._draw_entrance_scene()
                bounds = target.get_rect().inflate(-2, -2)
                for point in (bounds.midtop, bounds.midbottom, bounds.midleft, bounds.midright):
                    self.assertEqual(target.get_at(point), scene.get_at((0, 0)))
                square, = pygame.mask.from_threshold(target, pygame.Color('gold'), (5, 5, 5, 255)).get_bounding_rects()
                self.assertAlmostEqual(square.w, square.h, delta=2)

    def test_pc_join_dialog_submits_four_digits_and_preserves_leading_zero(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        window = pygame.display.set_mode((1280, 720))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)
        transport = SimpleNamespace(state=None, ended=False, error='', send=Mock(), begin=Mock(), reset=Mock())
        client = LAN(transport)
        client.message('原席位已释放')
        client.join_form()
        self.assertEqual(client.notice_until, 0)
        enter = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_KP_ENTER)
        for text in ('01', '23'):
            client.frame(game, [pygame.event.Event(pygame.TEXTINPUT, text=text), enter],
                         window, False, False)
            if text == '01':
                self.assertEqual(client.page, 'join')
                self.assertTrue(client.drawn_to_window)
                transport.begin.assert_not_called()
        transport.begin.assert_called_once_with('join', '0123')
        self.assertEqual(client.page, 'room')

    def test_home_button_glyphs_are_visually_centered(self):
        from unittest.mock import patch

        import pygame

        from game_core import config, menu_ui
        from game_core.game import Game
        from game_core.render import RenderSurface

        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((1, 1))
        for size, mobile in (((1536, 864), False), ((780, 1688), True)):
            config.update_mobile_view(size)
            game = Game(desktop_controls=not mobile, web=mobile, mobile_web=mobile)
            pixels = pygame.Surface(size, pygame.SRCALPHA)
            target = RenderSurface(pixels, config.SCR.get_size(), size, (0, 0), desktop_ui=True)
            with patch.object(config, 'SCR', target), patch.object(game, '_draw_panel'), \
                    patch.object(menu_ui, '_draw_entrance_icon'):
                layout = menu_ui.entrance_rects()
                for key in ('single', 'create', 'join', 'modes'):
                    rect = layout[key]
                    pixels.fill((0, 0, 0, 0))
                    menu_ui._draw_entrance_button(game, key, rect)
                    label = pygame.Rect(target.rect(rect))
                    if mobile:
                        areas = (label,)
                    else:
                        shortcut = label.copy()
                        shortcut.w = target.length(32)
                        shortcut.right = label.right
                        label.w -= shortcut.w
                        areas = (label, shortcut)
                    for index, area in enumerate(areas):
                        with self.subTest(size=size, key=key, text=index):
                            ink = pixels.subsurface(area).get_bounding_rect()
                            self.assertGreater(ink.h, 0)
                            self.assertLessEqual(abs(ink.top - (area.h - ink.bottom)), 2)
                            if index == 1:
                                self.assertAlmostEqual(ink.w, ink.h, delta=2)

    def test_home_buttons_match_layout_and_dispatch_actions(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from game_core import config, menu_ui
        from game_core.game import Game, GameState
        from online.client.integrated import LAN

        pygame.init()
        for size in ((1280, 720), (390, 844)):
            with self.subTest(size=size):
                web = size[0] < size[1]
                window = pygame.display.set_mode(size)
                config.update_mobile_view(size)
                entry_url = 'http://192.168.1.2:8123/'
                transport = SimpleNamespace(address='', begin=Mock(), reset=Mock(),
                                            entry_url=entry_url, entry_qr=entry_qr(entry_url), open_home_link=Mock(),
                                            state=None, ended=False, send=Mock())
                layout = menu_ui.entrance_rects(show_web=True, entry_qr=transport.entry_qr)
                self.assertEqual(len({layout[key].width for key in ('single', 'create', 'join')}), 1)
                if web:
                    self.assertGreaterEqual(min(rect.h for rect in layout.values()), 44)
                    self.assertGreater(layout['keys'].top, layout['modes'].bottom)
                else:
                    self.assertEqual(layout['single'].left, layout['modes'].left)
                    self.assertGreater(layout['keys'].top, layout['modes'].bottom)
                    self.assertEqual(layout['keys'].left, layout['single'].left)
                    self.assertEqual(layout['quit'].right, layout['single'].right)
                self.assertEqual(layout['keys'].top, layout['quit'].top)
                self.assertEqual(layout['keys'].size, layout['quit'].size)
                controls = list(layout.values())
                for i, rect in enumerate(controls):
                    self.assertTrue(config.SCR.get_rect().contains(rect))
                    self.assertEqual(rect.collidelist(controls[i + 1:]), -1)

                def click(rect):
                    x, y = rect.center
                    if web:
                        return pygame.event.Event(pygame.FINGERDOWN, finger_id=1,
                                                  x=x / config.SCREEN_WIDTH, y=y / config.SCREEN_HEIGHT)
                    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                              pos=(round(x * config.VIEW_SCALE), round(y * config.VIEW_SCALE)))

                for action, rect in layout.items():
                    game = Game(desktop_controls=not web, web=web, mobile_web=web)
                    client = LAN(transport)
                    game.on_return_home = client.home
                    client.draw_home(game, [] if action == 'quit' else [click(rect)], window)
                    self.assertTrue(client.drawn_to_window)
                    if action == 'single':
                        self.assertEqual(client.page, 'single')
                        self.assertEqual(game.state, GameState.DIFFICULTY_SELECT)
                        self.assertEqual((game.selected_level, game.selected_difficulty), (1, 'easy'))
                        picker = game._campaign_rects()
                        actionable = [rect for key, rect in picker.items() if key != 'detail']
                        for index, button in enumerate(actionable):
                            self.assertTrue(config.SCR.get_rect().contains(button))
                            self.assertEqual(button.collidelist(actionable[index + 1:]), -1)
                        game.handle_events([click(picker['level:7']), click(picker['hard'])])
                        self.assertEqual((game.selected_level, game.selected_difficulty), (7, 'hard'))
                        game.handle_events([click(picker['home'])])
                        self.assertEqual(game.state, GameState.MENU)
                    elif action == 'modes':
                        self.assertEqual(client.page, 'single')
                        self.assertIsNotNone(game.side_game)
                    elif action == 'create':
                        self.assertEqual(client.page, 'room')
                        transport.begin.assert_called_once_with('create', '')
                    elif action == 'join':
                        self.assertEqual(client.page, 'join')
                    elif action == 'keys':
                        self.assertEqual(client.page, 'single')
                        self.assertEqual(game.state, GameState.KEY_SETTINGS)
                    elif action == 'quit':
                        self.assertEqual(client.page, 'home')
                        press = click(rect)
                        release = pygame.event.Event(pygame.FINGERUP if web else pygame.MOUSEBUTTONUP, press.dict)
                        with patch.object(pygame.key, 'get_focused', return_value=True), \
                                patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks, \
                                patch.object(game, '_draw_text_fit', wraps=game._draw_text_fit) as text_draw:
                            self.assertTrue(client.frame(game, [press, release], window, False, None))
                            hint_label = f'长按 {config.EXIT_HOLD_MS / 1000:g} 秒'
                            hint, = [call.args[3] for call in text_draw.call_args_list if call.args[0] == hint_label]
                            self.assertEqual(hint.centerx, rect.centerx)
                            self.assertGreaterEqual(hint.top, rect.bottom)
                            self.assertTrue(config.SCR.get_rect().contains(hint))
                            self.assertFalse(hint.colliderect(layout['web']))
                            ticks.return_value += config.EXIT_HOLD_MS
                            self.assertTrue(client.frame(game, [], window, False, None))
                            self.assertTrue(client.frame(game, [press], window, False, None))
                            self.assertIsNone(game.exit_prompt)
                            ticks.return_value += config.EXIT_HOLD_MS - 1
                            self.assertTrue(client.frame(game, [], window, False, None))
                            ticks.return_value += 1
                            self.assertFalse(client.frame(game, [], window, False, None))
                    elif action == 'web':
                        self.assertEqual(client.page, 'home')
                        transport.open_home_link.assert_called_once_with(entry_url)

    def test_pc_lobby_shortcuts_dispatch_only_enabled_buttons(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from online.client.integrated import LAN

        client = LAN(SimpleNamespace())
        game = SimpleNamespace(desktop_controls=True)
        actions = [Mock() for _ in range(7)]
        rows = [(str(index), action) for index, action in enumerate(actions)]
        keys = (*range(pygame.K_1, pygame.K_7), pygame.K_ESCAPE)
        with patch('game_core.menu_ui.draw_room'):
            for key in keys:
                client.draw_room(game, rows, [pygame.event.Event(pygame.KEYDOWN, key=key)], '', '')
            rows[5] = ('开始对局', None)
            client.draw_room(game, rows, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_6)], '', '')
        for action in actions:
            action.assert_called_once_with()


class SnapshotCadenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_room_sends_thirty_snapshots_per_sixty_simulation_steps(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from online.server.app import Room

        room = Room(code='0123')
        room.game = Mock()
        room.pause_reason = Mock(return_value=None)
        steps_at_broadcast = []
        room.broadcast = Mock(side_effect=lambda: steps_at_broadcast.append(room.game.step.call_count))
        now = 0

        async def advance(delay):
            nonlocal now
            now += delay
            if room.game.step.call_count == 60:
                raise asyncio.CancelledError

        with patch('online.server.app.time', SimpleNamespace(monotonic=lambda: now)), \
                patch('online.server.app.asyncio', SimpleNamespace(sleep=advance)), \
                self.assertRaises(asyncio.CancelledError):
            await room.run()

        self.assertAlmostEqual(now, 1)
        self.assertEqual(steps_at_broadcast, list(range(2, 61, 2)))
